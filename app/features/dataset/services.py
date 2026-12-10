import hashlib
import logging
import os
import posixpath
import shutil
import stat
import uuid
import zipfile
import zlib
from collections import Counter
from datetime import datetime
from io import BytesIO
from typing import Optional

from flask import abort, request
from splent_framework.services.BaseService import BaseService
from sqlalchemy.exc import IntegrityError

from app.features.auth.services import AuthenticationService
from app.features.dataset import storage
from app.features.dataset.csv_validator import validate_results_csv, validate_results_files
from app.features.dataset.github_import import GitHubImportError, fetch_repository_zip, parse_source
from app.features.dataset.models import (
    Author,
    BaseDataset,
    DataSet,
    DatasetType,
    DSMetaData,
    DSMetrics,
    DSViewRecord,
    FootballDataSet,
    MetadataChange,
    PublicationType,
)
from app.features.dataset.repositories import (
    AuthorRepository,
    DataSetRepository,
    DOIMappingRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.dataset.standings import StandingsService, TeamStats
from app.features.featuremodel.repositories import FeatureModelRepository, FMMetaDataRepository
from app.features.hubfile.models import Hubfile
from app.features.hubfile.repositories import (
    HubfileDownloadRecordRepository,
    HubfileRepository,
    HubfileViewRecordRepository,
)
from app.features.resultsfile.models import ResultsFile

logger = logging.getLogger(__name__)

# Messages of a "partial" upload (#61): the dataset is saved in the hub but not published in Zenodo/Fakenodo.
# They never carry the text of the exception, which can include the URL with the access token (#38).
PARTIAL_CONCEPT_MESSAGE = (
    "The dataset was saved, but its Zenodo concept is invalid or already in use, so it was not published"
)
PARTIAL_PUBLISH_MESSAGE = "The dataset was saved, but it could not be published in Zenodo"


def _discard_draft(zenodo, deposition_id, dataset_id) -> None:
    """Delete a deposition that will not be published, so no orphan draft stays in Zenodo/Fakenodo (#61).

    Best effort: the upload already failed, so a failure here is only logged (by type, see #38).
    """
    try:
        zenodo.delete_deposition(deposition_id)
    except Exception as exc:
        logger.error(
            "The draft deposition %s of dataset %s could not be deleted (%s)",
            deposition_id,
            dataset_id,
            type(exc).__name__,
        )


# What an owner can edit (#37). The football fields only apply to football datasets.
EDITABLE_METADATA_FIELDS = ("title", "description", "publication_type", "publication_doi", "tags")
EDITABLE_FOOTBALL_FIELDS = ("competition", "country", "data_source")


def _plain(value):
    """A value as it is stored in a change record: enums by name, empty text as None."""
    if hasattr(value, "name") and hasattr(value, "value"):
        return value.name
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


# Hubfile.name is a String(120) column.
MAX_CSV_FILENAME_LENGTH = 120

# Limits for the ZIP upload (#30). They bound what the server reads and decompresses, whatever the
# archive declares about itself: a ZIP bomb is a small file that expands into gigabytes.
MAX_ZIP_SIZE = 20 * 1024 * 1024  # the uploaded archive
MAX_ZIP_ENTRIES = 100  # entries of any kind, directories included
MAX_ZIP_CSV_SIZE = 10 * 1024 * 1024  # one decompressed CSV (the same limit as a direct upload)
MAX_ZIP_UNCOMPRESSED_SIZE = 50 * 1024 * 1024  # all the CSV files together, decompressed
MAX_GITHUB_ENTRIES = 10000  # a repository has many more files than a ZIP of CSV files; only the CSV are read


class ZenodoUpdateError(Exception):
    """The deposition of a published dataset could not be updated (#38)."""


class ZipUploadError(Exception):
    """The ZIP cannot be accepted.

    ``errors`` carries the details of the invalid CSV files and ``report`` (#32) what happened to each file.
    """

    def __init__(self, message: str, errors: list | None = None, report: list | None = None):
        super().__init__(message)
        self.message = message
        self.errors = errors
        self.report = report


def _report_entry(file: str, status: str, reason: str = "", details: list | None = None) -> dict:
    """One line of the import report (#32): ``status`` is imported, skipped, rejected or not_imported."""
    entry = {"file": file, "status": status, "reason": reason}
    if details:
        entry["details"] = details
    return entry


def _rejected_report(report: list, reasons: dict) -> list:
    """The report when saving fails: the files in ``reasons`` (path: reason) are rejected, the rest not imported."""
    for item in report:
        if item["file"] in reasons:
            item["status"], item["reason"] = "rejected", reasons[item["file"]]
        elif item["status"] == "imported":
            item["status"], item["reason"] = "not_imported", "Not imported: the ZIP is rejected as a whole"
    return report


def _problems_message(problems: dict) -> str:
    """The message of a rejected ZIP: the first kind of problem found, with its first file."""
    if "unsafe" in problems:
        return f"The ZIP contains an unsafe path: {problems['unsafe']!r}"
    if "link" in problems:
        return f"The ZIP contains a symbolic link: {problems['link']!r}"
    if "corrupt" in problems:
        return f"The ZIP is corrupt or uses an unsupported format: {problems['corrupt']!r}"
    return "The ZIP contains CSV files that are not valid"


def _is_unsafe_zip_path(name: str) -> bool:
    """Zip slip: an entry name that would leave the destination folder when extracted.

    Absolute paths, drive letters, backslashes (Windows separators), NUL bytes and any ``..`` component.
    """
    if not name or "\\" in name or "\x00" in name or name.startswith("/"):
        return True
    if len(name) > 1 and name[1] == ":":
        return True
    return ".." in name.split("/")


def _free_name(folder: str, filename: str, taken: set | None = None) -> str:
    """``filename``, or ``"name (n).csv"`` while the folder (or ``taken``) already has that name."""
    taken = taken or set()
    base, ext = os.path.splitext(filename)
    candidate, i = filename, 0
    while candidate in taken or os.path.exists(os.path.join(folder, candidate)):
        i += 1
        candidate = f"{base} ({i}){ext}"
    return candidate


def calculate_checksum_and_size(file_path):
    file_size = os.path.getsize(file_path)
    with open(file_path, "rb") as file:
        content = file.read()
        hash_md5 = hashlib.md5(content).hexdigest()
        return hash_md5, file_size


class DataSetService(BaseService):
    def __init__(self):
        super().__init__(DataSetRepository())
        self.feature_model_repository = FeatureModelRepository()
        self.author_repository = AuthorRepository()
        self.dsmetadata_repository = DSMetaDataRepository()
        self.fmmetadata_repository = FMMetaDataRepository()
        self.dsdownloadrecord_repository = DSDownloadRecordRepository()
        self.hubfiledownloadrecord_repository = HubfileDownloadRecordRepository()
        self.hubfilerepository = HubfileRepository()
        self.dsviewrecord_repostory = DSViewRecordRepository()
        self.hubfileviewrecord_repository = HubfileViewRecordRepository()

    def move_feature_models(self, dataset: DataSet):
        current_user = AuthenticationService().get_authenticated_user()
        source_dir = current_user.temp_folder()

        dest_dir = storage.version_folder(dataset, current_user.id)

        os.makedirs(dest_dir, exist_ok=True)

        for feature_model in dataset.feature_models:
            uvl_filename = feature_model.fm_meta_data.uvl_filename
            shutil.move(os.path.join(source_dir, uvl_filename), dest_dir)

    def get_or_404(self, id):
        """A dataset of any type by id, or a 404. The model of this service only sees UVL datasets."""
        dataset = BaseDataset.query.get(id)
        if dataset is None:
            abort(404)
        return dataset

    def get_synchronized(self, current_user_id: int) -> DataSet:
        return self.repository.get_synchronized(current_user_id)

    def get_unsynchronized(self, current_user_id: int) -> DataSet:
        return self.repository.get_unsynchronized(current_user_id)

    @staticmethod
    def football_view(dataset) -> dict:
        """What the football block of the dataset page shows (#20): the standings and the matches by round.

        The matches are read from the CSV files of the dataset. If they
        cannot be read, the page still opens and says so instead of the standings.
        """
        from app.features.dataset.standings import calculate_standings, extract_matches_from_sources

        try:
            matches = extract_matches_from_sources(dataset)
        except (ValueError, TypeError, OSError) as exc:
            logger.error("The results of dataset %s could not be read (%s)", dataset.id, type(exc).__name__)
            return {"standings": [], "rounds": [], "matches": 0, "error": "The results files could not be read"}

        rounds: dict[int, list] = {}
        for match in matches:
            rounds.setdefault(match.jornada, []).append(match)
        return {
            "standings": calculate_standings(matches),
            "rounds": [
                (jornada, sorted(rounds[jornada], key=lambda m: (m.fecha, m.local.casefold())))
                for jornada in sorted(rounds)
            ],
            "matches": len(matches),
            "error": None,
        }

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> DataSet:
        return self.repository.get_unsynchronized_dataset(current_user_id, dataset_id)

    def latest_synchronized(self):
        return self.repository.latest_synchronized()

    def count_synchronized_datasets(self):
        return self.repository.count_synchronized_datasets()

    def count_authors(self) -> int:
        return self.author_repository.count()

    def count_dsmetadata(self) -> int:
        return self.dsmetadata_repository.count()

    def total_dataset_downloads(self) -> int:
        return self.dsdownloadrecord_repository.total_dataset_downloads()

    def total_dataset_views(self) -> int:
        return self.dsviewrecord_repostory.total_dataset_views()

    def create_from_form(self, form, current_user) -> DataSet:
        main_author = {
            "name": f"{current_user.profile.surname}, {current_user.profile.name}",
            "affiliation": current_user.profile.affiliation,
            "orcid": current_user.profile.orcid,
        }
        try:
            logger.info(f"Creating dsmetadata...: {form.get_dsmetadata()}")
            dsmetadata = self.dsmetadata_repository.create(**form.get_dsmetadata())
            for author_data in [main_author] + form.get_authors():
                author = self.author_repository.create(commit=False, ds_meta_data_id=dsmetadata.id, **author_data)
                dsmetadata.authors.append(author)

            dataset = self.create(commit=False, user_id=current_user.id, ds_meta_data_id=dsmetadata.id)

            for feature_model in form.feature_models:
                uvl_filename = feature_model.uvl_filename.data
                fmmetadata = self.fmmetadata_repository.create(commit=False, **feature_model.get_fmmetadata())
                for author_data in feature_model.get_authors():
                    author = self.author_repository.create(commit=False, fm_meta_data_id=fmmetadata.id, **author_data)
                    fmmetadata.authors.append(author)

                fm = self.feature_model_repository.create(
                    commit=False, data_set_id=dataset.id, fm_meta_data_id=fmmetadata.id
                )

                # associated files in feature model
                file_path = os.path.join(current_user.temp_folder(), uvl_filename)
                checksum, size = calculate_checksum_and_size(file_path)

                file = self.hubfilerepository.create(
                    commit=False, name=uvl_filename, checksum=checksum, size=size, feature_model_id=fm.id
                )
                fm.files.append(file)
            self.repository.session.commit()
        except Exception as exc:
            logger.info(f"Exception creating dataset from form...: {exc}")
            self.repository.session.rollback()
            raise exc
        return dataset

    def update_dsmetadata(self, id, **kwargs):
        return self.dsmetadata_repository.update(id, **kwargs)

    def get_any_dataset(self, dataset_id: int) -> Optional[BaseDataset]:
        """A dataset of any type by id. ``self.repository`` only sees UVL datasets."""
        return self.repository.session.get(BaseDataset, dataset_id)

    def update_metadata(self, dataset: BaseDataset, new_values: dict, current_user) -> dict:
        """Apply the metadata an owner edited and return what changed (#37).

        Only the owner can edit. ``new_values`` maps the editable fields to their new value; fields
        that are not in it, and football fields on a non-football dataset, are left alone. The result
        has ``changes``: ``{field: {"old": ..., "new": ...}}``, empty when nothing changed, so that a
        later feature (minor version, change log) can use it. The DOI, authors and files do not change.
        """
        if dataset.user_id != current_user.id:
            return {"status": "error", "code": 403, "message": "Only the owner can edit this dataset"}

        football = dataset.dataset_type == DatasetType.FOOTBALL.value
        targets = [(dataset.ds_meta_data, name) for name in EDITABLE_METADATA_FIELDS]
        if football:
            targets += [(dataset, name) for name in EDITABLE_FOOTBALL_FIELDS]

        changes = {}
        try:
            for owner, name in targets:
                if name not in new_values:
                    continue
                old, new = _plain(getattr(owner, name)), _plain(new_values[name])
                if old == new:
                    continue
                setattr(owner, name, new_values[name] if hasattr(new_values[name], "value") else new)
                changes[name] = {"old": old, "new": new}
            if changes and self._is_published(dataset):
                self._update_deposition(dataset)
            if changes:
                self._record_changes(dataset, current_user, changes)
                self.repository.session.commit()
        except ZenodoUpdateError:
            self.repository.session.rollback()
            message = "The deposition could not be updated; nothing was changed"
            return {"status": "error", "code": 502, "message": message}
        except ValueError as exc:
            self.repository.session.rollback()
            return {"status": "error", "code": 400, "message": str(exc)}
        except Exception as exc:
            self.repository.session.rollback()
            logger.exception("Exception while editing the metadata of dataset %s: %s", dataset.id, exc)
            return {"status": "error", "code": 500, "message": "The metadata could not be saved"}

        return {"status": "ok", "code": 200, "message": "Metadata updated", "changes": changes}

    def _record_changes(self, dataset: BaseDataset, current_user, changes: dict) -> None:
        """Add the change log of one edit (#39): who, when, and each field with its old and new value.

        The records join the session of the edit, so they are saved with it or not at all.
        """
        changed_at = datetime.utcnow()
        for name, change in changes.items():
            self.repository.session.add(
                MetadataChange(
                    data_set_id=dataset.id,
                    user_id=current_user.id,
                    changed_at=changed_at,
                    field=name,
                    old_value=None if change["old"] is None else str(change["old"]),
                    new_value=None if change["new"] is None else str(change["new"]),
                )
            )

    @staticmethod
    def _is_published(dataset: BaseDataset) -> bool:
        """A dataset has a version to bump once it has a deposition with a DOI (Zenodo or Fakenodo)."""
        meta = dataset.ds_meta_data
        return bool(meta.deposition_id and meta.dataset_doi)

    @staticmethod
    def _update_deposition(dataset: BaseDataset) -> None:
        """Send the edited metadata to the deposition and move to the next minor version (#38).

        The DOI does not change. If the deposition cannot be updated nothing is kept, so the hub
        never shows a version that the deposition does not have.
        """
        from app.features.zenodo.services import ZenodoService

        try:
            ZenodoService().update_deposition_metadata(dataset.ds_meta_data.deposition_id, dataset)
        except Exception as exc:
            # Only the type of the error: a transport error can carry the request URL, and the client
            # sends the access token as a URL parameter, so neither its text nor its traceback is logged.
            logger.error("The deposition of dataset %s could not be updated (%s)", dataset.id, type(exc).__name__)
            raise ZenodoUpdateError() from None
        dataset.ds_meta_data.bump_minor_version()

    def save_temp_uvl(self, file, current_user) -> dict:
        """Persist an uploaded UVL file under the current user's temp folder.

        Disambiguates collisions by appending ``" (n)"`` until the name is
        free. Returns a result dict the route turns into JSON.
        """
        if not file or not file.filename.endswith(".uvl"):
            return {"status": "error", "code": 400, "message": "No valid file"}

        temp_folder = current_user.temp_folder()
        os.makedirs(temp_folder, exist_ok=True)

        filename = file.filename
        target = os.path.join(temp_folder, filename)
        if os.path.exists(target):
            base, ext = os.path.splitext(filename)
            i = 1
            while os.path.exists(os.path.join(temp_folder, f"{base} ({i}){ext}")):
                i += 1
            filename = f"{base} ({i}){ext}"
            target = os.path.join(temp_folder, filename)

        try:
            file.save(target)
        except Exception as exc:
            return {"status": "error", "code": 500, "message": str(exc)}

        return {
            "status": "ok",
            "code": 200,
            "message": "UVL uploaded and validated successfully",
            "filename": filename,
        }

    def save_temp_csv(self, file, current_user) -> dict:
        """Validate an uploaded results CSV and keep it under the current user's temp folder (#18).

        The file is validated on its own, without a season, because the season is only known when the
        metadata form is sent; the dates and the files as a whole are checked again in
        ``upload_football_dataset``. An invalid file is not kept: the result carries ``errors``, one
        entry per problem with its row (and column when it applies), for the Dropzone to show.
        """
        filename = os.path.basename(file.filename or "") if file else ""
        if not filename.lower().endswith(".csv"):
            return {"status": "error", "code": 400, "message": "No valid file"}
        if len(filename) > MAX_CSV_FILENAME_LENGTH:
            return {
                "status": "error",
                "code": 400,
                "message": f"The file name is too long: at most {MAX_CSV_FILENAME_LENGTH} characters",
            }

        content = file.read()
        validation = validate_results_csv(content)
        if not validation.is_valid:
            return {
                "status": "error",
                "code": 400,
                "message": "The CSV file is not valid",
                "errors": [
                    {"row": error.row, "column": error.column, "message": error.message}
                    for error in validation.detailed_errors
                ],
            }

        temp_folder = current_user.temp_folder()
        os.makedirs(temp_folder, exist_ok=True)

        candidate = _free_name(temp_folder, filename)
        if len(candidate) > MAX_CSV_FILENAME_LENGTH:
            return {
                "status": "error",
                "code": 400,
                "message": f"The file name is too long: at most {MAX_CSV_FILENAME_LENGTH} characters",
            }

        try:
            with open(os.path.join(temp_folder, candidate), "wb") as target:
                target.write(content)
        except OSError as exc:
            logger.exception("Exception while saving the temporary CSV file: %s", exc)
            return {"status": "error", "code": 500, "message": "The file could not be saved"}

        return {
            "status": "ok",
            "code": 200,
            "message": "CSV uploaded and validated successfully",
            "filename": candidate,
        }

    def save_temp_zip(self, file, current_user) -> dict:
        """Unpack an uploaded ZIP of results CSV files into the user's temp folder (#30).

        Only the CSV files are kept; any other entry is skipped and reported. The archive is rejected as a
        whole, and nothing is saved, when it is not a ZIP, when an entry name tries to leave the folder (zip
        slip), when it exceeds the limits (zip bomb) or when any CSV is not valid. Entries are never
        extracted by their path: each CSV is read in memory, limited while it is read, and written under
        its own base name.

        The result carries a ``report`` (#32): one entry per file of the archive, with what happened to it.
        """
        content = file.read(MAX_ZIP_SIZE + 1) if file else b""
        if len(content) > MAX_ZIP_SIZE:
            return self._zip_error(f"The ZIP file is too large: at most {MAX_ZIP_SIZE // (1024 * 1024)} MB")
        try:
            csv_files, report = self._read_zip_csv_files(content)
        except ZipUploadError as exc:
            return self._zip_error(exc.message, exc.errors, exc.report)
        return self._store_csv_files(csv_files, report, current_user)

    def import_github_repository(self, url, branch, folder, current_user) -> dict:
        """Import the CSV files of a public GitHub repository into the user's temp folder (#31).

        The repository is downloaded as a ZIP and goes through the same treatment as an uploaded one (the
        limits against zip slip and zip bomb, the validation of every CSV and the all-or-nothing rule).
        ``branch`` and ``folder`` are optional; only the CSV files under ``folder`` are taken. The result carries
        the same ``report`` (#32) as an uploaded ZIP, with the paths inside the repository.
        """
        try:
            source = parse_source(url, branch, folder)
            content = fetch_repository_zip(source)
        except GitHubImportError as exc:
            return {"status": "error", "code": exc.code, "message": exc.message}
        try:
            csv_files, report = self._read_zip_csv_files(content, scope=source.folder)
        except ZipUploadError as exc:
            return self._zip_error(exc.message, exc.errors, exc.report)
        return self._store_csv_files(csv_files, report, current_user)

    def _store_csv_files(self, csv_files, report, current_user) -> dict:
        """Save the validated ``(base name, bytes, path)`` CSV files under their own names, all or none."""
        temp_folder = current_user.temp_folder()
        names: list[str] = []
        for base_name, _data, path in csv_files:
            candidate = _free_name(temp_folder, base_name, set(names))
            if len(candidate) > MAX_CSV_FILENAME_LENGTH:
                message = f"The file name is too long: {base_name} (at most {MAX_CSV_FILENAME_LENGTH} characters)"
                reasons = {path: "The file name is too long"}
                return self._zip_error(message, None, _rejected_report(report, reasons))
            names.append(candidate)

        os.makedirs(temp_folder, exist_ok=True)
        written: list[str] = []
        try:
            for name, (_base, data, _path) in zip(names, csv_files):
                written.append(name)
                with open(os.path.join(temp_folder, name), "wb") as target:
                    target.write(data)
        except OSError as exc:
            logger.exception("Exception while saving the CSV files of a ZIP: %s", exc)
            for name in written:
                try:
                    os.remove(os.path.join(temp_folder, name))
                except OSError:
                    pass
            return {"status": "error", "code": 500, "message": "The files could not be saved"}

        for name, item in zip(names, [item for item in report if item["status"] == "imported"]):
            item["stored_as"] = name
        return {
            "status": "ok",
            "code": 200,
            "message": f"{len(names)} CSV file(s) uploaded and validated successfully",
            "filenames": names,
            "skipped": [item["file"] for item in report if item["status"] == "skipped"],
            "report": report,
        }

    @staticmethod
    def _zip_error(message: str, errors: list | None = None, report: list | None = None) -> dict:
        result = {"status": "error", "code": 400, "message": message}
        if errors:
            result["errors"] = errors
        if report:
            result["report"] = report
        return result

    @staticmethod
    def _read_zip_csv_files(
        content: bytes, scope: str | None = None
    ) -> tuple[list[tuple[str, bytes, str]], list[dict]]:
        """The ``(base name, bytes, path)`` of every valid CSV in the archive, and the report of all its files.

        The report (#32) has one entry per file, in the order of the archive: ``imported``, ``skipped`` (it
        is not a CSV and is ignored) or ``rejected`` with the reason. A rejected file rejects the whole ZIP:
        the error then carries the report, where the valid files show as ``not_imported``. Problems of the
        archive itself (not a ZIP, too many entries, zip bomb) have no file to blame and carry no report.

        ``scope`` is for the ZIP of a GitHub repository (#31): its only root directory (``<repo>-<branch>/``)
        is dropped from the paths and just the entries under ``scope`` (a folder of the repository, ``""`` for
        all of it) are read and reported. The files that are not CSV are not listed, since a repository has
        many. An unsafe path rejects the repository wherever it is.
        """
        in_repository = scope is not None
        max_entries = MAX_GITHUB_ENTRIES if in_repository else MAX_ZIP_ENTRIES
        prefix = f"{scope}/" if scope else ""
        try:
            archive = zipfile.ZipFile(BytesIO(content))
        except zipfile.BadZipFile:
            raise ZipUploadError("The file is not a valid ZIP archive")

        with archive:
            entries = archive.infolist()
            if len(entries) > max_entries:
                raise ZipUploadError(f"The ZIP has too many files: at most {max_entries}")
            if any(entry.flag_bits & 0x1 for entry in entries):
                raise ZipUploadError("Encrypted ZIP files are not supported")

            csv_files: list[tuple[str, bytes, str]] = []
            report: list[dict] = []
            errors: list[dict] = []
            problems: dict[str, str] = {}  # the first file of each kind of problem, for the message
            csv_count = 0  # every CSV found, valid or not, to limit how many are taken
            total = 0
            for entry in entries:
                path = entry.filename
                if in_repository:
                    path = path.split("/", 1)[1] if "/" in path else path
                if _is_unsafe_zip_path(entry.filename.rstrip("/")):
                    report.append(_report_entry(path, "rejected", "Unsafe path: it would leave the folder (zip slip)"))
                    problems.setdefault("unsafe", path)
                    continue
                if entry.is_dir() or (in_repository and not path.startswith(prefix)):
                    continue
                if stat.S_ISLNK(entry.external_attr >> 16):
                    report.append(_report_entry(path, "rejected", "Symbolic links are not accepted"))
                    problems.setdefault("link", path)
                    continue

                base_name = posixpath.basename(path)
                if path.split("/", 1)[0] == "__MACOSX" or base_name.startswith("."):
                    continue  # metadata that Finder and other tools add, not part of the data
                if not base_name.lower().endswith(".csv"):
                    if not in_repository:
                        report.append(_report_entry(path, "skipped", "Not a CSV file: ignored"))
                    continue
                csv_count += 1
                if csv_count > MAX_ZIP_ENTRIES:
                    raise ZipUploadError(f"There are too many CSV files: at most {MAX_ZIP_ENTRIES}")

                # The size in the header is only what the archive claims: the limits apply to what is read.
                if entry.file_size > MAX_ZIP_CSV_SIZE or total + entry.file_size > MAX_ZIP_UNCOMPRESSED_SIZE:
                    raise ZipUploadError("The ZIP is too large once decompressed")
                try:
                    with archive.open(entry) as source:
                        data = source.read(MAX_ZIP_CSV_SIZE + 1)
                except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError):
                    # Corrupt data, a wrong CRC or size in the header, or a compression that is not supported.
                    report.append(_report_entry(path, "rejected", "Corrupt data or unsupported compression"))
                    problems.setdefault("corrupt", path)
                    continue
                total += len(data)
                if len(data) > MAX_ZIP_CSV_SIZE or total > MAX_ZIP_UNCOMPRESSED_SIZE:
                    raise ZipUploadError("The ZIP is too large once decompressed")

                validation = validate_results_csv(data)
                if not validation.is_valid:
                    details = [
                        {"row": e.row, "column": e.column, "message": e.message} for e in validation.detailed_errors
                    ]
                    errors.extend({"file": path, **detail} for detail in details)
                    reason = f"Not a valid results CSV: {len(details)} error(s)"
                    report.append(_report_entry(path, "rejected", reason, details))
                    problems.setdefault("invalid", path)
                    continue
                report.append(_report_entry(path, "imported"))
                csv_files.append((base_name, data, path))

            if problems:
                for item in report:
                    if item["status"] == "imported":
                        item["status"] = "not_imported"
                        item["reason"] = "Not imported: the ZIP is rejected as a whole"
                raise ZipUploadError(_problems_message(problems), errors or None, report)
            if not csv_files:
                message = "The ZIP does not contain any CSV file"
                if in_repository:
                    message = f"No CSV file found in {'the folder ' + scope if scope else 'the repository'}"
                raise ZipUploadError(message, report=report)
            return csv_files, report

    def upload_football_dataset(self, form, current_user) -> dict:
        """Create a football dataset from the CSV files in the user's temp folder (#18).

        The files are validated together with the season of the form. Every error carries its file and
        row, so the user can fix it. The metrics (matches and teams) are computed from the files, and the
        number of teams of the form must agree with them. Returns the same kind of result dict as
        ``upload_dataset``. Then it is published in Zenodo/Fakenodo with its CSV files (#24).
        """
        temp_folder = current_user.temp_folder()
        filenames = [entry.filename.data for entry in form.results_files]
        if any(
            os.path.basename(name) != name or not os.path.isfile(os.path.join(temp_folder, name)) for name in filenames
        ):
            return {"status": "error", "code": 400, "message": "Some of the uploaded files no longer exist"}

        validation = validate_results_files(
            [(name, os.path.join(temp_folder, name)) for name in filenames], season=form.season.data
        )
        if not validation.is_valid:
            return {
                "status": "error",
                "code": 400,
                "message": "The CSV files are not valid",
                "errors": [error.to_dict() for error in validation.errors],
            }

        teams = len(validation.teams)
        if str(form.number_of_teams.data).strip() != str(teams):
            return {
                "status": "error",
                "code": 400,
                "message": f"You declared {form.number_of_teams.data} teams, but the files contain {teams}",
            }

        main_author = {
            "name": f"{current_user.profile.surname}, {current_user.profile.name}",
            "affiliation": current_user.profile.affiliation,
            "orcid": current_user.profile.orcid,
        }
        try:
            results_files = []
            for name in filenames:
                checksum, size = calculate_checksum_and_size(os.path.join(temp_folder, name))
                results_files.append(
                    ResultsFile(
                        number_of_matches=len(validation.files[name].matches),
                        files=[Hubfile(name=name, checksum=checksum, size=size)],
                    )
                )
            dsmetadata = DSMetaData(
                publication_type=PublicationType.OTHER,
                ds_metrics=DSMetrics(number_of_matches=len(validation.matches), number_of_teams=teams),
                authors=[Author(**data) for data in [main_author] + form.get_authors()],
                **form.get_dsmetadata(),
            )
            dataset = FootballDataSet(
                user_id=current_user.id,
                ds_meta_data=dsmetadata,
                competition=form.competition.data,
                country=form.country.data,
                season=form.season.data,
                number_of_teams=teams,
                data_source=form.data_source.data,
                results_files=results_files,
            )
            self.repository.session.add(dataset)
            self.repository.session.commit()
        except ValueError as exc:
            self.repository.session.rollback()
            return {"status": "error", "code": 400, "message": str(exc)}
        except Exception as exc:
            self.repository.session.rollback()
            logger.exception("Exception while creating the football dataset: %s", exc)
            return {"status": "error", "code": 500, "message": "The dataset could not be created"}

        dest_dir = storage.version_folder(dataset, current_user.id)
        os.makedirs(dest_dir, exist_ok=True)
        for name in filenames:
            shutil.move(os.path.join(temp_folder, name), dest_dir)
        shutil.rmtree(temp_folder, ignore_errors=True)

        return self._publish_football_dataset(dataset, filenames, dest_dir)

    def _publish_football_dataset(self, dataset: FootballDataSet, filenames: list, folder: str) -> dict:
        """Publish a new football dataset in Zenodo/Fakenodo with its CSV files and keep its DOI (#24).

        Same steps as the UVL upload: create the deposition, store its id and concept, upload the files,
        publish and store the DOI. Also best effort: if the deposition cannot be created, the dataset stays
        local (unsynchronized) and the upload still succeeds; a failure once the deposition exists is
        reported as ``partial``. Errors are logged by type only, because their text can carry the URL with
        the access token (#38).
        """
        from app.features.zenodo.services import ZenodoService

        ok = {"status": "ok", "code": 200, "message": "Everything works!", "dataset_id": dataset.id}
        zenodo = ZenodoService()
        try:
            deposition = zenodo.create_new_deposition(dataset) or {}
        except Exception as exc:
            logger.error("The deposition of dataset %s could not be created (%s)", dataset.id, type(exc).__name__)
            return ok
        if not deposition.get("conceptrecid"):
            return ok

        deposition_id = deposition.get("id")
        try:
            self.update_dsmetadata(
                dataset.ds_meta_data_id, deposition_id=deposition_id, concept_rec_id=int(deposition["conceptrecid"])
            )
        except (ValueError, IntegrityError) as exc:
            self.dsmetadata_repository.session.rollback()
            logger.error("The concept of dataset %s could not be stored (%s)", dataset.id, type(exc).__name__)
            _discard_draft(zenodo, deposition_id, dataset.id)
            return {"status": "partial", "code": 200, "message": PARTIAL_CONCEPT_MESSAGE, "dataset_id": dataset.id}

        try:
            for name in filenames:
                zenodo.upload_dataset_file(deposition_id, os.path.join(folder, name), name)
            zenodo.publish_deposition(deposition_id)
            published = zenodo.get_deposition(deposition_id)
            self.update_dsmetadata(
                dataset.ds_meta_data_id,
                dataset_doi=published.get("doi"),
                dataset_concept_doi=published.get("conceptdoi"),
            )
        except Exception as exc:
            logger.error("Dataset %s could not be published (%s)", dataset.id, type(exc).__name__)
            return {"status": "partial", "code": 200, "message": PARTIAL_PUBLISH_MESSAGE, "dataset_id": dataset.id}
        return ok

    def delete_temp_file(self, filename: str, current_user) -> dict:
        """Remove a previously-uploaded UVL from the user's temp folder."""
        if not filename:
            return {"status": "error", "code": 400, "error": "Error: filename missing"}
        target = os.path.join(current_user.temp_folder(), filename)
        if not os.path.exists(target):
            return {"status": "error", "code": 404, "error": "Error: File not found"}
        os.remove(target)
        return {"status": "ok", "code": 200, "message": "File deleted successfully"}

    def upload_dataset(self, form, current_user) -> dict:
        """End-to-end dataset upload: persist locally, push to Zenodo, clean up.

        Returns a result dict with ``status`` ("ok" | "partial" | "error") and a
        ``message`` summarising what happened. The route layer only needs to
        translate that into a JSON response — none of this orchestration
        belongs in a request handler.
        """
        # ── Persist locally ─────────────────────────────────────────────
        try:
            dataset = self.create_from_form(form=form, current_user=current_user)
            logger.info("Created dataset: %s", dataset)
            self.move_feature_models(dataset)
        except Exception as exc:
            logger.exception("Exception while creating dataset locally: %s", exc)
            return {"status": "error", "code": 400, "message": str(exc)}

        # ── Push to Zenodo (best-effort: failure here is "partial") ─────
        # Imported inside the method to avoid a circular import at module load.
        from app.features.zenodo.services import ZenodoService

        zenodo = ZenodoService()
        zenodo_data = {}
        try:
            zenodo_data = zenodo.create_new_deposition(dataset) or {}
        except Exception as exc:
            # Only the type: the text (and the traceback) can carry the URL with the token (#61).
            logger.error("The deposition of dataset %s could not be created (%s)", dataset.id, type(exc).__name__)

        if zenodo_data.get("conceptrecid"):
            deposition_id = zenodo_data.get("id")
            try:
                # Zenodo sends conceptrecid as a string; it groups every version of the dataset (#33).
                self.update_dsmetadata(
                    dataset.ds_meta_data_id,
                    deposition_id=deposition_id,
                    concept_rec_id=int(zenodo_data["conceptrecid"]),
                )
            except (ValueError, IntegrityError) as exc:
                # Not a number, or already stored (Fakenodo restarts its ids when its store is cleared).
                # Keep the dataset local and do not publish a deposition that cannot be tracked.
                self.dsmetadata_repository.session.rollback()
                logger.error("The concept of dataset %s could not be stored (%s)", dataset.id, type(exc).__name__)
                _discard_draft(zenodo, deposition_id, dataset.id)
                return {"status": "partial", "code": 200, "message": PARTIAL_CONCEPT_MESSAGE}
            try:
                for feature_model in dataset.feature_models:
                    zenodo.upload_file(dataset, deposition_id, feature_model)
                zenodo.publish_deposition(deposition_id)
                deposition = zenodo.get_deposition(deposition_id)
                self.update_dsmetadata(
                    dataset.ds_meta_data_id,
                    dataset_doi=deposition.get("doi"),
                    dataset_concept_doi=deposition.get("conceptdoi"),
                )
            except Exception as exc:
                # The local dataset already exists and keeps its deposition, so it can be published later.
                # Only the type of the error is logged: its text can carry the URL with the token (#38).
                logger.error("Dataset %s could not be published (%s)", dataset.id, type(exc).__name__)
                return {"status": "partial", "code": 200, "message": PARTIAL_PUBLISH_MESSAGE}

        # ── Clean up the user's temp folder ─────────────────────────────
        temp_path = current_user.temp_folder()
        if os.path.isdir(temp_path):
            shutil.rmtree(temp_path)

        return {"status": "ok", "code": 200, "message": "Everything works!"}

    def build_download_archive(self, dataset: DataSet) -> tuple[str, str]:
        """Zip the dataset's uploaded files and return ``(tmp_dir, filename)``.

        A football dataset (#22) is zipped with its original CSV files only; any other file in its
        folder is left out. A UVL dataset keeps every uploaded file.

        ``tmp_dir`` is a fresh tempdir holding the zip; the caller is responsible for
        sending it (usually via ``send_from_directory``) — Linux keeps the
        inode alive until the response stream drains, so the tempdir can be
        left to OS cleanup.
        """
        import tempfile
        from zipfile import ZipFile

        source_dir = storage.files_folder(dataset)
        tmp_dir = tempfile.mkdtemp()
        zip_name = f"dataset_{dataset.id}.zip"
        zip_path = os.path.join(tmp_dir, zip_name)

        only_csv = isinstance(dataset, FootballDataSet)
        with ZipFile(zip_path, "w") as zipf:
            for subdir, _dirs, files in os.walk(source_dir):
                for filename in files:
                    if only_csv and not filename.lower().endswith(".csv"):
                        continue
                    full_path = os.path.join(subdir, filename)
                    relative_path = os.path.relpath(full_path, source_dir)
                    zipf.write(full_path, arcname=os.path.join(zip_name[:-4], relative_path))

        return tmp_dir, zip_name

    def get_uvlhub_doi(self, dataset: DataSet) -> str:
        domain = os.getenv("DOMAIN", "localhost")
        return f"http://{domain}/doi/{dataset.ds_meta_data.dataset_doi}"

    def get_standings(self, dataset_or_sources) -> list[TeamStats]:
        """Calcula la clasificación y estadísticas por equipo para un dataset o lista de CSVs."""
        return StandingsService().calculate(dataset_or_sources)


class AuthorService(BaseService):
    def __init__(self):
        super().__init__(AuthorRepository())


class DSDownloadRecordService(BaseService):
    def __init__(self):
        super().__init__(DSDownloadRecordRepository())

    def record_download(self, user, dataset_id: int, cookie: str) -> None:
        """Record a download once per (user/anonymous, dataset, cookie) tuple."""
        from datetime import datetime, timezone

        user_id = user.id if user.is_authenticated else None
        if self.repository.find_by_user_dataset_cookie(user_id, dataset_id, cookie):
            return
        self.create(
            user_id=user_id,
            dataset_id=dataset_id,
            download_date=datetime.now(timezone.utc),
            download_cookie=cookie,
        )


class DSMetaDataService(BaseService):
    def __init__(self):
        super().__init__(DSMetaDataRepository())

    def update(self, id, **kwargs):
        return self.repository.update(id, **kwargs)

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.repository.filter_by_doi(doi)

    def latest_by_concept_doi(self, concept_doi: str) -> Optional[DSMetaData]:
        return self.repository.latest_by_concept_doi(concept_doi)


class DSViewRecordService(BaseService):
    def __init__(self):
        super().__init__(DSViewRecordRepository())

    def the_record_exists(self, dataset: DataSet, user_cookie: str):
        return self.repository.the_record_exists(dataset, user_cookie)

    def create_new_record(self, dataset: DataSet, user_cookie: str) -> DSViewRecord:
        return self.repository.create_new_record(dataset, user_cookie)

    def create_cookie(self, dataset: DataSet) -> str:

        user_cookie = request.cookies.get("view_cookie")
        if not user_cookie:
            user_cookie = str(uuid.uuid4())

        existing_record = self.the_record_exists(dataset=dataset, user_cookie=user_cookie)

        if not existing_record:
            self.create_new_record(dataset=dataset, user_cookie=user_cookie)

        return user_cookie


def summarise_by_month(dates: list[datetime]) -> dict:
    """Total and per-month counts of record dates, as ``{"total": n, "by_month": {"YYYY-MM": n}}``."""
    by_month = Counter(date.strftime("%Y-%m") for date in dates)
    return {"total": len(dates), "by_month": dict(sorted(by_month.items()))}


class DSStatsService:
    """Totals and monthly breakdown of the unique downloads and visits of one dataset (#44)."""

    def __init__(self):
        self.download_repository = DSDownloadRecordRepository()
        self.view_repository = DSViewRecordRepository()

    def get_stats(self, dataset_id: int) -> dict:
        return {
            "downloads": summarise_by_month(self.download_repository.download_dates_by_dataset(dataset_id)),
            "views": summarise_by_month(self.view_repository.view_dates_by_dataset(dataset_id)),
        }


class DOIMappingService(BaseService):
    def __init__(self):
        super().__init__(DOIMappingRepository())

    def get_new_doi(self, old_doi: str) -> str:
        doi_mapping = self.repository.get_new_doi(old_doi)
        if doi_mapping:
            return doi_mapping.dataset_doi_new
        else:
            return None


class SizeService:

    def __init__(self):
        pass

    def get_human_readable_size(self, size: int) -> str:
        if size < 1024:
            return f"{size} bytes"
        elif size < 1024**2:
            return f"{round(size / 1024, 2)} KB"
        elif size < 1024**3:
            return f"{round(size / (1024 ** 2), 2)} MB"
        else:
            return f"{round(size / (1024 ** 3), 2)} GB"
