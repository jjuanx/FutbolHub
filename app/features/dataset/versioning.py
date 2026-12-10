"""Publish a new major version of a football dataset: add, replace or remove CSV files (#35).

A season in progress grows every round, so its owner publishes a new version with the new results. As in
Zenodo, every major version is its own dataset (#33): a new row with ``version_major + 1``, the same
concept, its own deposition and DOI and its own folder of files (#34). The previous version is not
touched, so its DOI keeps opening it and its files stay as they were.

Order of the steps, so that a failure leaves nothing half done:

1. Check the request: only the owner, only the latest version, only a published dataset.
2. Build the new set of files (the current ones, minus the removed ones, with the uploaded ones added or
   replacing the ones with the same name) and validate it as a whole, as an upload does (#18).
3. Publish it in Zenodo/Fakenodo: ``newversion``, then remove and upload the files that differ, then
   publish. If anything fails, the draft is discarded and nothing is stored in the hub.
4. Store the new dataset and write its files into ``dataset_<id>/v<N>/``, in one step: the rows are only
   committed once every file is in its folder. If a file cannot be written, the rows are rolled back and
   the partial folder removed, so the hub never has a version without its files and the previous one
   stays the latest. The deposition is already published by then: the error names its DOI.
"""

import hashlib
import logging
import os
import shutil
import tempfile

from app import db
from app.features.dataset import storage
from app.features.dataset.csv_validator import validate_results_files
from app.features.dataset.models import Author, DatasetType, DSMetaData, DSMetrics, FootballDataSet
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

logger = logging.getLogger(__name__)

MAX_VERSION_CSV_SIZE = 10 * 1024 * 1024  # one CSV file, the same limit as an upload
MAX_VERSION_FILENAME_LENGTH = 120  # the length of ``Hubfile.name``


class NewVersionError(Exception):
    """The new version cannot be published. ``code`` is the HTTP status; ``errors`` the invalid rows."""

    def __init__(self, message: str, code: int = 400, errors: list | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.errors = errors or []


def check_can_publish_new_version(dataset, user) -> None:
    """Raise ``NewVersionError`` unless ``user`` can publish a new version of ``dataset``."""
    if dataset.dataset_type != DatasetType.FOOTBALL.value:
        raise NewVersionError("Only football datasets can publish a new version with other files", 400)
    if user is None or getattr(user, "id", None) != dataset.user_id:
        raise NewVersionError("Only the owner of the dataset can publish a new version", 403)
    meta = dataset.ds_meta_data
    if not (meta.deposition_id and meta.dataset_doi and meta.concept_rec_id):
        raise NewVersionError("The dataset has to be published (with a DOI) before it can have versions", 409)
    if not dataset.is_latest_version():
        raise NewVersionError("A new version can only be made from the latest version of the dataset", 409)


def current_files(dataset) -> dict[str, bytes]:
    """The CSV files of ``dataset`` by name, read from the folder of its version."""
    folder = storage.files_folder(dataset)
    files = {}
    for hubfile in dataset.files():
        path = os.path.join(folder, hubfile.name)
        if not os.path.isfile(path):
            raise NewVersionError(f"The file {hubfile.name} of the current version is missing", 500)
        with open(path, "rb") as source:
            files[hubfile.name] = source.read()
    return files


def next_files(current: dict[str, bytes], uploads: list[tuple[str, bytes]], remove) -> dict[str, bytes]:
    """The files of the new version: ``current`` without ``remove``, plus ``uploads`` (same name replaces)."""
    remove = set(remove or [])
    unknown = sorted(remove - set(current))
    if unknown:
        raise NewVersionError(f"The file {unknown[0]} is not part of the dataset")
    files = {name: data for name, data in current.items() if name not in remove}

    seen = set()
    for raw_name, data in uploads:
        name = os.path.basename((raw_name or "").replace("\\", "/"))
        if not name.lower().endswith(".csv") or name.startswith("."):
            raise NewVersionError(f"Only CSV files can be added: {name or '(no name)'}")
        if len(name) > MAX_VERSION_FILENAME_LENGTH:
            raise NewVersionError(f"The file name is too long: {name} (at most {MAX_VERSION_FILENAME_LENGTH})")
        if name in seen:
            raise NewVersionError(f"The file {name} was uploaded twice")
        if len(data) > MAX_VERSION_CSV_SIZE:
            raise NewVersionError(f"The file {name} is too large (at most {MAX_VERSION_CSV_SIZE // (1024 * 1024)} MB)")
        seen.add(name)
        files[name] = data

    if not files:
        raise NewVersionError("The new version needs at least one CSV file")
    if files == current:
        raise NewVersionError("Nothing changes: add, replace or remove at least one file")
    return files


def publish_new_version(dataset, uploads: list[tuple[str, bytes]], remove, user, zenodo=None) -> FootballDataSet:
    """Publish the new version of ``dataset`` and return the new dataset. Raises ``NewVersionError``."""
    check_can_publish_new_version(dataset, user)
    current = current_files(dataset)
    files = next_files(current, uploads, remove)

    validation = validate_results_files(list(files.items()), season=dataset.season)
    if not validation.is_valid:
        raise NewVersionError(
            "The CSV files of the new version are not valid", 400, [error.to_dict() for error in validation.errors]
        )

    if zenodo is None:
        from app.features.zenodo.services import ZenodoService

        zenodo = ZenodoService()

    staging = tempfile.mkdtemp(prefix="futbolhub-version-")
    try:
        for name, data in files.items():
            with open(os.path.join(staging, name), "wb") as target:
                target.write(data)
        deposition_id, doi = _publish_deposition(zenodo, dataset.ds_meta_data.deposition_id, files, staging)
        return _store_version(dataset, files, validation, deposition_id, doi, staging)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _publish_deposition(zenodo, deposition_id: int, files: dict[str, bytes], staging: str) -> tuple[int, str]:
    """Open the new version in Zenodo/Fakenodo, leave in its draft exactly ``files`` and publish it.

    The draft starts with the files of the previous version: a file that is gone or has other bytes is
    removed, and every file that is new or changed is uploaded. If something fails the draft is deleted,
    so the concept can open another one later. Errors are logged by type only (#38).
    """
    try:
        draft = zenodo.new_version(deposition_id)
    except Exception as exc:
        logger.error("A new version of deposition %s could not be opened (%s)", deposition_id, type(exc).__name__)
        raise NewVersionError("The new version could not be created in Zenodo; nothing was changed", 502) from None

    draft_id = draft["id"]
    try:
        kept = set()
        for file in draft.get("files") or []:
            name = file.get("filename")
            if name in files and file.get("checksum") == "md5:" + hashlib.md5(files[name]).hexdigest():
                kept.add(name)
            else:
                zenodo.delete_deposition_file(draft_id, file["id"])
        for name in files:
            if name not in kept:
                zenodo.upload_dataset_file(draft_id, os.path.join(staging, name), name)
        zenodo.publish_deposition(draft_id)
        doi = zenodo.get_deposition(draft_id).get("doi")
        if not doi:
            raise Exception("The published version has no DOI")
    except Exception as exc:
        logger.error("The new version %s could not be published (%s)", draft_id, type(exc).__name__)
        try:
            zenodo.delete_deposition(draft_id)
        except Exception as cleanup:
            logger.error("The draft %s could not be deleted (%s)", draft_id, type(cleanup).__name__)
        raise NewVersionError("The new version could not be published in Zenodo; nothing was changed", 502) from None
    return draft_id, doi


def _store_version(
    dataset, files: dict[str, bytes], validation, deposition_id: int, doi: str, staging: str
) -> FootballDataSet:
    """The new dataset: the metadata of ``dataset``, the next major version, the new deposition and files.

    The rows are flushed (for the id of the folder), the files moved from ``staging`` into the folder of
    the version, and only then committed. Any failure rolls back the rows and removes the folder.
    """
    meta = dataset.ds_meta_data
    created, moved = None, []
    try:
        new_meta = DSMetaData(
            title=meta.title,
            description=meta.description,
            publication_type=meta.publication_type,
            publication_doi=meta.publication_doi,
            tags=meta.tags,
            deposition_id=deposition_id,
            dataset_doi=doi,
            concept_rec_id=meta.concept_rec_id,
            dataset_concept_doi=meta.dataset_concept_doi,
            version_major=meta.next_major_version(),
            version_minor=0,
            ds_metrics=DSMetrics(number_of_matches=len(validation.matches), number_of_teams=len(validation.teams)),
            authors=[Author(name=a.name, affiliation=a.affiliation, orcid=a.orcid) for a in meta.authors],
        )
        new_dataset = FootballDataSet(
            user_id=dataset.user_id,
            ds_meta_data=new_meta,
            competition=dataset.competition,
            country=dataset.country,
            season=dataset.season,
            number_of_teams=len(validation.teams),
            data_source=dataset.data_source,
            results_files=[
                ResultsFile(
                    number_of_matches=len(validation.files[name].matches),
                    files=[Hubfile(name=name, checksum=hashlib.md5(data).hexdigest(), size=len(data))],
                )
                for name, data in files.items()
            ],
        )
        db.session.add(new_dataset)
        db.session.flush()
        folder = storage.version_folder(new_dataset)
        # The topmost folder this step makes (usually ``dataset_<id>``, new like the dataset): the one to undo.
        created = folder
        while not os.path.exists(os.path.dirname(created)):
            created = os.path.dirname(created)
        created = None if os.path.exists(created) else created
        os.makedirs(folder, exist_ok=True)
        for name in files:
            shutil.move(os.path.join(staging, name), os.path.join(folder, name))
            moved.append(os.path.join(folder, name))
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        # Undo the files: the whole folder if this step made it, otherwise only the files moved into it.
        if created:
            shutil.rmtree(created, ignore_errors=True)
        else:
            for path in moved:
                if os.path.exists(path):
                    os.remove(path)
        # The deposition is already published: say which one, so it can be linked by hand.
        logger.error(
            "Version %s of deposition %s was published but not stored (%s)", doi, deposition_id, type(exc).__name__
        )
        raise NewVersionError(
            f"The new version was published in Zenodo with DOI {doi}, but it could not be stored in the hub. "
            "The previous version is unchanged here. Contact an administrator to link that DOI.",
            500,
        ) from None
    return new_dataset
