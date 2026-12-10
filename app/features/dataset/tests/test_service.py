"""Service-level tests for dataset — orchestration on top of a real database."""

import logging
import os
import shutil
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from werkzeug.datastructures import FileStorage

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset import services as dataset_services
from app.features.dataset.github_import import GitHubImportError
from app.features.dataset.models import (
    DatasetType,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
    FootballDataSet,
    MetadataChange,
    PublicationType,
)
from app.features.dataset.repositories import (
    AuthorRepository,
    DataSetRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.dataset.seeders import ACTIVITY_PROFILES, VIEWS_PER_DOWNLOAD, DatasetActivitySeeder
from app.features.dataset.services import (
    MAX_GITHUB_ENTRIES,
    MAX_ZIP_ENTRIES,
    MAX_ZIP_SIZE,
    MAX_ZIP_UNCOMPRESSED_SIZE,
    DataSetService,
    DOIMappingService,
    DSDownloadRecordService,
    DSMetaDataService,
    DSStatsService,
    DSViewRecordService,
)

pytestmark = pytest.mark.service


def _make_user(email):
    return UserRepository().create(email=email, password="secret")


def _make_dataset(user, title="Sample dataset", doi=None, deposition_id=None):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
        deposition_id=deposition_id,
        tags="tag1,tag2",
    )
    return DataSetRepository().create(
        user_id=user.id,
        ds_meta_data_id=meta.id,
        created_at=datetime.now(timezone.utc),
    )


def _uvl_upload(filename, content=b"features\n\tRoot\n"):
    return FileStorage(stream=BytesIO(content), filename=filename, content_type="text/plain")


def test_synchronized_lookups_are_delegated_and_scoped_to_the_user(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        synced = _make_dataset(owner, title="Synced", doi="10.1234/synced")
        local = _make_dataset(owner, title="Local")
        theirs = _make_dataset(other, title="Theirs", doi="10.1234/theirs")

        service = DataSetService()
        assert [d.id for d in service.get_synchronized(owner.id)] == [synced.id]
        assert [d.id for d in service.get_unsynchronized(owner.id)] == [local.id]
        assert service.get_unsynchronized_dataset(owner.id, local.id).id == local.id
        assert service.count_synchronized_datasets() == 2
        assert {d.id for d in service.latest_synchronized()} == {synced.id, theirs.id}


def test_counts_reflect_the_rows_actually_persisted(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Counted")
        AuthorRepository().create(name="Ada Lovelace", ds_meta_data_id=dataset.ds_meta_data_id)
        AuthorRepository().create(name="Alan Turing", ds_meta_data_id=dataset.ds_meta_data_id)

        service = DataSetService()
        assert service.count_authors() == 2
        assert service.count_dsmetadata() == 1
        assert service.count() == 1


def test_get_uvlhub_doi_builds_a_url_from_the_configured_domain(test_app, clean_database, monkeypatch):
    monkeypatch.setenv("DOMAIN", "uvlhub.test")
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published")

        assert DataSetService().get_uvlhub_doi(dataset) == "http://uvlhub.test/doi/10.1234/published"


def test_dsmetadata_service_updates_and_finds_by_doi(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft")

        service = DSMetaDataService()
        assert service.filter_by_doi("10.1234/minted") is None

        service.update(dataset.ds_meta_data_id, dataset_doi="10.1234/minted", deposition_id=99)

        found = service.filter_by_doi("10.1234/minted")
        assert found is not None
        assert found.id == dataset.ds_meta_data_id
        assert found.deposition_id == 99


def test_doi_mapping_service_unwraps_the_new_doi(test_app, clean_database):
    with test_app.app_context():
        service = DOIMappingService()
        service.create(dataset_doi_old="10.1234/old", dataset_doi_new="10.5678/new")

        assert service.get_new_doi("10.1234/old") == "10.5678/new"
        assert service.get_new_doi("10.1234/unknown") is None


def test_record_download_is_recorded_once_per_cookie(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Downloadable")

        service = DSDownloadRecordService()
        service.record_download(owner, dataset.id, "cookie-a")
        service.record_download(owner, dataset.id, "cookie-a")
        assert service.count() == 1

        service.record_download(owner, dataset.id, "cookie-b")
        assert service.count() == 2


def test_stats_service_breaks_unique_downloads_and_visits_down_by_month(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Monthly")

        for when, cookie in (
            (datetime(2026, 9, 2, tzinfo=timezone.utc), "cookie-a"),
            (datetime(2026, 10, 5, tzinfo=timezone.utc), "cookie-b"),
            (datetime(2026, 10, 20, tzinfo=timezone.utc), "cookie-c"),
        ):
            DSDownloadRecordRepository().create(
                user_id=None, dataset_id=dataset.id, download_date=when, download_cookie=cookie
            )
        DSViewRecordRepository().create(
            user_id=None,
            dataset_id=dataset.id,
            view_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
            view_cookie="cookie-v",
        )

        assert DSStatsService().get_stats(dataset.id) == {
            "downloads": {"total": 3, "by_month": {"2026-09": 1, "2026-10": 2}},
            "views": {"total": 1, "by_month": {"2026-11": 1}},
        }


def test_dataset_counters_rise_with_unique_downloads_and_views(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Counted")
        assert dataset.get_downloads_count() == 0
        assert dataset.get_views_count() == 0

        DSDownloadRecordService().record_download(owner, dataset.id, "cookie-a")
        assert dataset.get_downloads_count() == 1

        # The same browser downloading again is not a new unique download.
        DSDownloadRecordService().record_download(owner, dataset.id, "cookie-a")
        assert dataset.get_downloads_count() == 1

        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=view-a"}):
            DSViewRecordService().create_cookie(dataset)
        assert dataset.get_views_count() == 1


def test_create_cookie_registers_a_single_view_per_cookie(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Viewable")

        service = DSViewRecordService()
        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=abc-123"}):
            assert service.create_cookie(dataset) == "abc-123"
            assert service.count() == 1

            # Same visitor, same cookie: no duplicate row.
            assert service.create_cookie(dataset) == "abc-123"
            assert service.count() == 1

        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=def-456"}):
            service.create_cookie(dataset)
            assert service.count() == 2


def test_save_temp_uvl_rejects_files_that_are_not_uvl(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        result = DataSetService().save_temp_uvl(_uvl_upload("notes.txt"), owner)

        assert result["status"] == "error"
        assert result["code"] == 400
        assert result["message"] == "No valid file"
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_uvl_disambiguates_repeated_filenames(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()

        first = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)
        second = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)
        third = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)

        assert first["filename"] == "model.uvl"
        assert second["filename"] == "model (1).uvl"
        assert third["filename"] == "model (2).uvl"
        assert sorted(os.listdir(owner.temp_folder())) == ["model (1).uvl", "model (2).uvl", "model.uvl"]


def test_delete_temp_file_removes_an_uploaded_file(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()

        saved = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)
        assert os.path.exists(os.path.join(owner.temp_folder(), saved["filename"]))

        deleted = service.delete_temp_file(saved["filename"], owner)
        assert deleted["code"] == 200
        assert not os.path.exists(os.path.join(owner.temp_folder(), saved["filename"]))

        # Deleting the same file twice, or passing no filename at all, is an error.
        assert service.delete_temp_file(saved["filename"], owner)["code"] == 404
        assert service.delete_temp_file("", owner)["code"] == 400


def test_build_download_archive_zips_the_dataset_upload_folder(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Zippable")
        source_dir = tmp_path / "uploads" / f"user_{owner.id}" / f"dataset_{dataset.id}"
        source_dir.mkdir(parents=True)
        (source_dir / "file1.uvl").write_text("features\n\tRoot\n")

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)

        assert zip_name == f"dataset_{dataset.id}.zip"
        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert archive.namelist() == [f"dataset_{dataset.id}/file1.uvl"]
            assert archive.read(f"dataset_{dataset.id}/file1.uvl") == b"features\n\tRoot\n"
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_build_download_archive_yields_an_empty_zip_when_nothing_was_uploaded(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Empty")

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)
        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert archive.namelist() == []
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_activity_seeder_records_downloads_and_views_for_every_dataset(test_app, clean_database):
    with test_app.app_context():
        user = _make_user("activity@example.com")
        datasets = [_make_dataset(user, title=f"Dataset {n}") for n in range(2)]

        DatasetActivitySeeder().run()

        for dataset, profile in zip(datasets, ACTIVITY_PROFILES):
            downloads = DSDownloadRecord.query.filter_by(dataset_id=dataset.id).count()
            views = DSViewRecord.query.filter_by(dataset_id=dataset.id).count()
            assert downloads == sum(profile)
            assert views == sum(profile) * VIEWS_PER_DOWNLOAD


# --------------------------------------------------------------------------
# Football upload (#18): temporary CSV files and creation of the dataset
# --------------------------------------------------------------------------

CSV_HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante"
CSV_IDA = f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n1,2024-08-15,Betis,Girona,2,0\n"
CSV_VUELTA = f"{CSV_HEADER}\n20,2025-01-17,Getafe,Athletic,0,2\n20,2025-01-18,Girona,Betis,1,1\n"


def _csv_upload(filename, content=CSV_IDA):
    return FileStorage(stream=BytesIO(content.encode("utf-8")), filename=filename, content_type="text/csv")


def _uploader(user, temp_folder):
    """The logged-in user as the service sees it: a real row plus a profile and a temp folder."""
    profile = SimpleNamespace(name="Olivia", surname="Owner", affiliation="US", orcid=None)
    return SimpleNamespace(id=user.id, profile=profile, temp_folder=lambda: str(temp_folder))


def _football_form(filenames, teams="4", season="2024-25"):
    def field(value):
        return SimpleNamespace(data=value)

    return SimpleNamespace(
        results_files=[SimpleNamespace(filename=field(name)) for name in filenames],
        season=field(season),
        number_of_teams=field(teams),
        competition=field("LaLiga"),
        country=field("España"),
        data_source=field("https://github.com/openfootball/football.json"),
        get_dsmetadata=lambda: {"title": "LaLiga 2024-25", "description": "Resultados", "tags": "futbol"},
        get_authors=lambda: [],
    )


def _stage_csv_files(folder, **files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")


def test_save_temp_csv_rejects_files_that_are_not_csv(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        result = DataSetService().save_temp_csv(_uvl_upload("model.uvl"), owner)

        assert result["status"] == "error"
        assert result["code"] == 400
        assert result["message"] == "No valid file"
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_csv_keeps_a_valid_file_and_disambiguates_repeated_names(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()

        first = service.save_temp_csv(_csv_upload("ida.csv"), owner)
        second = service.save_temp_csv(_csv_upload("ida.csv"), owner)

        assert (first["code"], first["filename"]) == (200, "ida.csv")
        assert second["filename"] == "ida (1).csv"
        assert sorted(os.listdir(owner.temp_folder())) == ["ida (1).csv", "ida.csv"]


def test_save_temp_csv_rejects_an_invalid_file_and_reports_its_rows(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        broken = f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"

        result = DataSetService().save_temp_csv(_csv_upload("roto.csv", broken), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert result["errors"][0]["row"] == 2
        assert not os.path.isdir(owner.temp_folder())


def test_upload_football_dataset_creates_the_dataset_with_its_metrics(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user = _make_user("owner@example.com")
        temp = tmp_path / "temp"
        _stage_csv_files(temp, **{"ida.csv": CSV_IDA, "vuelta.csv": CSV_VUELTA})

        result = DataSetService().upload_football_dataset(
            _football_form(["ida.csv", "vuelta.csv"]), _uploader(user, temp)
        )

        assert (result["status"], result["code"]) == ("ok", 200)
        dataset = FootballDataSet.query.one()
        assert (dataset.competition, dataset.season, dataset.number_of_teams) == ("LaLiga", "2024-25", 4)
        metrics = dataset.ds_meta_data.ds_metrics
        assert (metrics.number_of_matches, metrics.number_of_teams) == (4, 4)
        assert sorted(rf.number_of_matches for rf in dataset.results_files) == [2, 2]
        assert sorted(hubfile.name for hubfile in dataset.files()) == ["ida.csv", "vuelta.csv"]
        dest = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}" / "v1"
        assert sorted(os.listdir(dest)) == ["ida.csv", "vuelta.csv"]
        assert not temp.exists()


def test_upload_football_dataset_rejects_a_wrong_number_of_teams(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user = _make_user("owner@example.com")
        temp = tmp_path / "temp"
        _stage_csv_files(temp, **{"ida.csv": CSV_IDA})

        result = DataSetService().upload_football_dataset(
            _football_form(["ida.csv"], teams="20"), _uploader(user, temp)
        )

        assert (result["status"], result["code"]) == ("error", 400)
        assert "20" in result["message"]
        assert FootballDataSet.query.count() == 0
        assert (temp / "ida.csv").exists()


def test_upload_football_dataset_reports_the_file_and_row_of_a_repeated_match(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user = _make_user("owner@example.com")
        temp = tmp_path / "temp"
        repeated = f"{CSV_HEADER}\n20,2025-01-17,Athletic,Getafe,3,3\n"
        _stage_csv_files(temp, **{"ida.csv": CSV_IDA, "repetido.csv": repeated})

        result = DataSetService().upload_football_dataset(
            _football_form(["ida.csv", "repetido.csv"], teams="2"), _uploader(user, temp)
        )

        assert (result["status"], result["code"]) == ("error", 400)
        assert [(e["file"], e["row"]) for e in result["errors"]] == [("repetido.csv", 2)]
        assert FootballDataSet.query.count() == 0


def test_upload_football_dataset_rejects_files_that_are_not_in_the_temp_folder(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user = _make_user("owner@example.com")

        result = DataSetService().upload_football_dataset(
            _football_form(["../secreto.csv"]), _uploader(user, tmp_path / "temp")
        )

        assert (result["status"], result["code"]) == ("error", 400)
        assert FootballDataSet.query.count() == 0


# ── upload_dataset: concept and version from Zenodo (#33) ───────────────────


class _FakeZenodo:
    """Zenodo/fakenodo double: ``conceptrecid`` comes as a string, like the real API."""

    def create_new_deposition(self, dataset):
        return {"id": 101, "conceptrecid": "100"}

    def upload_file(self, dataset, deposition_id, feature_model):
        pass

    def publish_deposition(self, deposition_id):
        return {}

    def get_deposition(self, deposition_id):
        return {"id": deposition_id, "doi": "10.5281/zenodo.101", "conceptdoi": "10.5281/zenodo.100"}

    def delete_deposition(self, deposition_id):
        pass


def test_upload_dataset_stores_the_concept_returned_by_zenodo(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)
        service = DataSetService()
        monkeypatch.setattr(service, "create_from_form", lambda form, current_user: dataset)
        monkeypatch.setattr(service, "move_feature_models", lambda dataset: None)
        monkeypatch.setattr("app.features.zenodo.services.ZenodoService", _FakeZenodo)

        result = service.upload_dataset(form=None, current_user=owner)

        assert result["status"] == "ok"
        meta = DSMetaDataRepository().get_by_id(dataset.ds_meta_data_id)
        assert meta.deposition_id == 101
        assert meta.concept_rec_id == 100
        assert meta.dataset_doi == "10.5281/zenodo.101"
        assert meta.dataset_concept_doi == "10.5281/zenodo.100"
        assert meta.version_label() == "v1.0"


# --------------------------------------------------------------------------
# Edit metadata (#37)
# --------------------------------------------------------------------------


def _make_football_dataset(user, competition="LaLiga", country="España", data_source="openfootball"):
    meta = DSMetaDataRepository().create(
        title="LaLiga 2024-25",
        description="Resultados",
        publication_type=PublicationType.OTHER,
        tags="futbol",
    )
    dataset = FootballDataSet(
        user_id=user.id,
        ds_meta_data_id=meta.id,
        competition=competition,
        country=country,
        season="2024-25",
        number_of_teams=20,
        data_source=data_source,
    )
    db.session.add(dataset)
    db.session.commit()
    return dataset


def test_update_metadata_changes_the_fields_and_reports_old_and_new_values(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft", doi="10.1234/draft")

        result = DataSetService().update_metadata(
            dataset,
            {
                "title": "Final title",
                "description": dataset.ds_meta_data.description,
                "publication_type": PublicationType.THESIS,
                "publication_doi": "https://doi.org/10.5555/paper",
                "tags": "one,two",
            },
            owner,
        )

        assert (result["status"], result["code"]) == ("ok", 200)
        assert result["changes"] == {
            "title": {"old": "Draft", "new": "Final title"},
            "publication_type": {"old": "DATA_MANAGEMENT_PLAN", "new": "THESIS"},
            "publication_doi": {"old": None, "new": "https://doi.org/10.5555/paper"},
            "tags": {"old": "tag1,tag2", "new": "one,two"},
        }
        stored = DSMetaData.query.one()
        assert (stored.title, stored.publication_type, stored.tags) == (
            "Final title",
            PublicationType.THESIS,
            "one,two",
        )


def test_update_metadata_keeps_the_doi_and_the_deposition(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published")

        DataSetService().update_metadata(dataset, {"title": "Renamed"}, owner)

        stored = DSMetaData.query.one()
        assert stored.dataset_doi == "10.1234/published"
        assert (stored.version_major, stored.version_minor) == (1, 0)


def test_update_metadata_without_changes_reports_none(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Same")

        result = DataSetService().update_metadata(
            dataset, {"title": "  Same ", "description": "Description for Same", "tags": "tag1,tag2"}, owner
        )

        assert (result["status"], result["code"], result["changes"]) == ("ok", 200, {})


def test_update_metadata_does_not_leak_database_errors(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft")
        service = DataSetService()

        with patch.object(service.repository.session, "commit", side_effect=Exception("SELECT secret FROM users")):
            result = service.update_metadata(dataset, {"title": "Changed"}, owner)

        assert (result["status"], result["code"]) == ("error", 500)
        assert result["message"] == "The metadata could not be saved"
        assert "secret" not in result["message"]
        assert DSMetaData.query.one().title == "Draft"


UPDATE_DEPOSITION = "app.features.zenodo.services.ZenodoService.update_deposition_metadata"


def test_update_metadata_of_a_published_dataset_updates_the_deposition_and_bumps_the_minor_version(
    test_app, clean_database
):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published", deposition_id=7)

        with patch(UPDATE_DEPOSITION) as update_deposition:
            result = DataSetService().update_metadata(dataset, {"title": "Renamed"}, owner)

        assert (result["status"], result["code"]) == ("ok", 200)
        update_deposition.assert_called_once_with(7, dataset)
        stored = DSMetaData.query.one()
        assert stored.title == "Renamed"
        assert stored.dataset_doi == "10.1234/published"
        assert (stored.version_major, stored.version_minor) == (1, 1)
        assert dataset.get_version() == "v1.1"


def test_each_edit_of_a_published_dataset_moves_to_the_next_minor_version(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published", deposition_id=7)
        service = DataSetService()

        with patch(UPDATE_DEPOSITION):
            service.update_metadata(dataset, {"title": "Second title"}, owner)
            service.update_metadata(dataset, {"title": "Third title"}, owner)

        assert dataset.get_version() == "v1.2"
        assert DSMetaData.query.one().dataset_doi == "10.1234/published"


def test_update_metadata_without_changes_does_not_touch_the_deposition_or_the_version(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Same", doi="10.1234/same", deposition_id=7)

        with patch(UPDATE_DEPOSITION) as update_deposition:
            result = DataSetService().update_metadata(dataset, {"title": "Same"}, owner)

        assert result["changes"] == {}
        update_deposition.assert_not_called()
        assert dataset.get_version() == "v1.0"


def test_update_metadata_of_a_dataset_without_deposition_keeps_the_version(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Not synchronized")

        with patch(UPDATE_DEPOSITION) as update_deposition:
            result = DataSetService().update_metadata(dataset, {"title": "Renamed"}, owner)

        assert (result["status"], result["code"]) == ("ok", 200)
        update_deposition.assert_not_called()
        assert DSMetaData.query.one().title == "Renamed"
        assert dataset.get_version() == "v1.0"


def test_update_metadata_changes_nothing_when_the_deposition_cannot_be_updated(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published", deposition_id=7)

        with patch(UPDATE_DEPOSITION, side_effect=Exception("connection refused to zenodo.example")):
            result = DataSetService().update_metadata(dataset, {"title": "Renamed"}, owner)

        assert (result["status"], result["code"]) == ("error", 502)
        assert result["message"] == "The deposition could not be updated; nothing was changed"
        assert "zenodo.example" not in result["message"]
        stored = DSMetaData.query.one()
        assert stored.title == "Published"
        assert (stored.version_major, stored.version_minor) == (1, 0)


def test_update_metadata_rejects_anyone_but_the_owner(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        dataset = _make_dataset(owner, title="Mine")

        result = DataSetService().update_metadata(dataset, {"title": "Stolen"}, other)

        assert (result["status"], result["code"]) == ("error", 403)
        assert DSMetaData.query.one().title == "Mine"


def test_update_metadata_turns_empty_optional_text_into_none(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Tagged")

        result = DataSetService().update_metadata(dataset, {"tags": ""}, owner)

        assert result["changes"] == {"tags": {"old": "tag1,tag2", "new": None}}
        assert DSMetaData.query.one().tags is None


def test_update_metadata_edits_the_football_fields_of_a_football_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_football_dataset(owner)

        result = DataSetService().update_metadata(
            dataset,
            {"competition": "Segunda", "country": "Portugal", "data_source": "https://example.test/data"},
            owner,
        )

        assert result["code"] == 200
        assert set(result["changes"]) == {"competition", "country", "data_source"}
        stored = FootballDataSet.query.one()
        assert (stored.competition, stored.country, stored.season, stored.number_of_teams) == (
            "Segunda",
            "Portugal",
            "2024-25",
            20,
        )


def test_update_metadata_rejects_an_empty_football_field_and_changes_nothing(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_football_dataset(owner)

        result = DataSetService().update_metadata(dataset, {"title": "New title", "competition": ""}, owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "competition" in result["message"]
        assert DSMetaData.query.one().title == "LaLiga 2024-25"
        assert FootballDataSet.query.one().competition == "LaLiga"


def test_update_metadata_ignores_football_fields_on_a_uvl_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Uvl")

        result = DataSetService().update_metadata(dataset, {"competition": "LaLiga"}, owner)

        assert result["changes"] == {}
        assert dataset.dataset_type == DatasetType.UVL.value


def test_get_any_dataset_finds_datasets_of_every_type(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        uvl = _make_dataset(owner, title="Uvl")
        football = _make_football_dataset(owner)

        service = DataSetService()
        assert service.get_any_dataset(uvl.id).id == uvl.id
        assert service.get_any_dataset(football.id).id == football.id
        assert service.get_any_dataset(9999) is None


def test_get_or_404_finds_football_datasets_and_404s_for_unknown_ids(test_app, clean_database):
    from werkzeug.exceptions import NotFound

    with test_app.app_context():
        owner = _make_user("owner@example.com")
        uvl = _make_dataset(owner, title="Uvl")
        meta = DSMetaDataRepository().create(title="Football", description="d", publication_type=PublicationType.OTHER)
        football = FootballDataSet(
            user_id=owner.id,
            ds_meta_data_id=meta.id,
            competition="LaLiga",
            country="España",
            season="2024-25",
            number_of_teams=20,
            data_source="openfootball",
        )
        db.session.add(football)
        db.session.commit()

        service = DataSetService()
        assert service.get_or_404(uvl.id).id == uvl.id
        assert isinstance(service.get_or_404(football.id), FootballDataSet)
        with pytest.raises(NotFound):
            service.get_or_404(9999)


def _upload_with(zenodo, dataset, owner, monkeypatch):
    service = DataSetService()
    monkeypatch.setattr(service, "create_from_form", lambda form, current_user: dataset)
    monkeypatch.setattr(service, "move_feature_models", lambda dataset: None)
    monkeypatch.setattr("app.features.zenodo.services.ZenodoService", zenodo)
    return service.upload_dataset(form=None, current_user=owner)


def test_upload_dataset_is_partial_when_the_concept_is_already_stored(test_app, clean_database, monkeypatch, tmp_path):
    """Fakenodo restarts its ids when its store is cleared, so a concept can come back repeated."""
    published = []

    class RepeatedConcept(_FakeZenodo):
        def publish_deposition(self, deposition_id):
            published.append(deposition_id)

    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        DSMetaDataRepository().update(first.ds_meta_data_id, concept_rec_id=100, dataset_doi="10.5281/zenodo.101")
        second = _make_dataset(owner, title="Second")

        result = _upload_with(RepeatedConcept, second, owner, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert "SQL" not in result["message"] and "UPDATE" not in result["message"]
        assert published == []
        # The session is usable again, the new dataset stays local and the first one is untouched.
        second_meta = DSMetaDataRepository().get_by_id(second.ds_meta_data_id)
        assert (second_meta.deposition_id, second_meta.concept_rec_id, second_meta.dataset_doi) == (None, None, None)
        assert DSMetaDataRepository().get_by_id(first.ds_meta_data_id).dataset_doi == "10.5281/zenodo.101"


def test_upload_dataset_is_partial_when_the_concept_is_not_a_number(test_app, clean_database, monkeypatch, tmp_path):
    class InvalidConcept(_FakeZenodo):
        def create_new_deposition(self, dataset):
            return {"id": 101, "conceptrecid": "abc"}

    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)

        result = _upload_with(InvalidConcept, dataset, owner, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert DSMetaDataRepository().get_by_id(dataset.ds_meta_data_id).concept_rec_id is None


# --------------------------------------------------------------------------
# ZIP upload (#30): unpacking, zip slip and zip bomb
# --------------------------------------------------------------------------


def _zip_bytes(entries, compression=ZIP_DEFLATED):
    """A ZIP in memory from ``{entry name: bytes or str}``; the names are written as given (no sanitising)."""
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression) as archive:
        for name, content in entries.items():
            info = ZipInfo("entry")
            info.filename = name  # ZipInfo(name) would turn "\\" into "/" on Windows
            archive.writestr(info, content, compress_type=compression)
    return buffer.getvalue()


def _zip_upload(content, filename="temporada.zip"):
    if not isinstance(content, bytes):
        content = _zip_bytes(content)
    return FileStorage(stream=BytesIO(content), filename=filename, content_type="application/zip")


def test_save_temp_zip_keeps_every_valid_csv_and_skips_the_rest(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        archive = {
            "ida.csv": CSV_IDA,
            "datos/vuelta.CSV": CSV_VUELTA,
            "leeme.txt": "notas",
            "__MACOSX/._ida.csv": b"\x00\x05",
            ".DS_Store": b"\x00",
        }

        result = DataSetService().save_temp_zip(_zip_upload(archive), owner)

        assert (result["status"], result["code"]) == ("ok", 200)
        assert result["filenames"] == ["ida.csv", "vuelta.CSV"]
        assert result["skipped"] == ["leeme.txt"]
        assert sorted(os.listdir(owner.temp_folder())) == ["ida.csv", "vuelta.CSV"]


def test_save_temp_zip_disambiguates_names_repeated_in_the_zip_and_in_the_temp_folder(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()
        assert service.save_temp_csv(_csv_upload("ida.csv"), owner)["filename"] == "ida.csv"

        result = service.save_temp_zip(_zip_upload({"a/ida.csv": CSV_IDA, "b/ida.csv": CSV_VUELTA}), owner)

        assert result["filenames"] == ["ida (1).csv", "ida (2).csv"]
        assert sorted(os.listdir(owner.temp_folder())) == ["ida (1).csv", "ida (2).csv", "ida.csv"]


def test_save_temp_zip_rejects_the_whole_zip_when_a_csv_is_invalid_and_names_the_file(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        broken = f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"

        result = DataSetService().save_temp_zip(_zip_upload({"ida.csv": CSV_IDA, "jornada/rota.csv": broken}), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert result["errors"][0]["file"] == "jornada/rota.csv"
        assert result["errors"][0]["row"] == 2
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_zip_rejects_a_zip_without_csv_files(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = DataSetService().save_temp_zip(_zip_upload({"leeme.txt": "notas", "datos/": ""}), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert result["message"] == "The ZIP does not contain any CSV file"
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_zip_rejects_a_file_that_is_not_a_zip(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = DataSetService().save_temp_zip(_zip_upload(b"esto no es un zip"), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert result["message"] == "The file is not a valid ZIP archive"


@pytest.mark.parametrize(
    "evil_name",
    [
        "../evil.csv",
        "datos/../../evil.csv",
        "/etc/evil.csv",
        "C:/evil.csv",
        "..\\evil.csv",
        "datos\\evil.csv",
    ],
)
def test_save_temp_zip_rejects_zip_slip_paths_and_writes_nothing(
    test_app, clean_database, monkeypatch, tmp_path, evil_name
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = DataSetService().save_temp_zip(_zip_upload({"ida.csv": CSV_IDA, evil_name: CSV_VUELTA}), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "unsafe path" in result["message"]
        assert not os.path.isdir(owner.temp_folder())
        assert not (tmp_path / "evil.csv").exists()
        assert not (tmp_path.parent / "evil.csv").exists()


def test_save_temp_zip_rejects_symbolic_links(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            link = ZipInfo("enlace.csv")
            link.external_attr = 0o120777 << 16  # S_IFLNK
            archive.writestr(link, "/etc/passwd")

        result = DataSetService().save_temp_zip(_zip_upload(buffer.getvalue()), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "symbolic link" in result["message"]


def test_save_temp_zip_rejects_a_zip_with_too_many_entries(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        entries = {f"jornada_{n}.csv": CSV_IDA for n in range(MAX_ZIP_ENTRIES + 1)}

        result = DataSetService().save_temp_zip(_zip_upload(entries), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "too many files" in result["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_zip_rejects_a_zip_bomb(test_app, clean_database, monkeypatch, tmp_path):
    """A few KB of zeros that decompress to more than the per-file limit: nothing is saved."""
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        bomb = f"{CSV_HEADER}\n" + "0" * (11 * 1024 * 1024)
        content = _zip_bytes({"enorme.csv": bomb})
        assert len(content) < 100 * 1024  # it really is small compressed

        result = DataSetService().save_temp_zip(_zip_upload(content), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "too large once decompressed" in result["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_zip_limits_what_is_read_and_not_the_size_in_the_header(
    test_app, clean_database, monkeypatch, tmp_path
):
    """The size an entry declares can be forged: the limit also applies to the bytes really decompressed."""
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        content = bytearray(_zip_bytes({"enorme.csv": f"{CSV_HEADER}\n" + "0" * (11 * 1024 * 1024)}))
        # Overwrite the uncompressed size (central directory and local header) with a small number.
        for signature, offset in ((b"PK\x01\x02", 24), (b"PK\x03\x04", 22)):
            start = bytes(content).index(signature) + offset
            content[start : start + 4] = (100).to_bytes(4, "little")

        result = DataSetService().save_temp_zip(_zip_upload(bytes(content)), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "corrupt" in result["message"] or "too large" in result["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_zip_rejects_csv_files_that_together_exceed_the_decompressed_limit(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        # Each file is under the per-file limit; together they are over the total one.
        filler = f"{CSV_HEADER}\n" + "0" * (9 * 1024 * 1024)
        count = MAX_ZIP_UNCOMPRESSED_SIZE // (9 * 1024 * 1024) + 1
        assert count <= MAX_ZIP_ENTRIES
        content = _zip_bytes({f"parte_{n}.csv": filler for n in range(count)})

        result = DataSetService().save_temp_zip(_zip_upload(content), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "too large once decompressed" in result["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_zip_rejects_an_uploaded_archive_over_the_size_limit(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = DataSetService().save_temp_zip(_zip_upload(b"0" * (MAX_ZIP_SIZE + 1)), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "too large" in result["message"]


# --------------------------------------------------------------------------
# Import report (#32): what happened to each file of a ZIP, and why
# --------------------------------------------------------------------------


def _by_file(result):
    return {item["file"]: item for item in result["report"]}


def test_zip_report_lists_every_file_with_its_outcome(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()
        assert service.save_temp_csv(_csv_upload("ida.csv"), owner)["filename"] == "ida.csv"

        result = service.save_temp_zip(
            _zip_upload({"datos/ida.csv": CSV_IDA, "vuelta.csv": CSV_VUELTA, "leeme.txt": "notas", ".DS_Store": b"x"}),
            owner,
        )

        report = _by_file(result)
        assert list(report) == ["datos/ida.csv", "vuelta.csv", "leeme.txt"]  # the hidden file is not listed
        assert (report["datos/ida.csv"]["status"], report["datos/ida.csv"]["stored_as"]) == ("imported", "ida (1).csv")
        assert (report["vuelta.csv"]["status"], report["vuelta.csv"]["stored_as"]) == ("imported", "vuelta.csv")
        assert report["leeme.txt"]["status"] == "skipped"
        assert report["leeme.txt"]["reason"] == "Not a CSV file: ignored"


def test_zip_report_gives_the_row_and_reason_of_an_invalid_csv_and_marks_the_valid_ones_as_not_imported(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        broken = f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"

        result = DataSetService().save_temp_zip(
            _zip_upload({"ida.csv": CSV_IDA, "jornada/rota.csv": broken, "leeme.txt": "notas"}), owner
        )

        assert (result["status"], result["code"]) == ("error", 400)
        report = _by_file(result)
        assert report["ida.csv"]["status"] == "not_imported"
        assert "rejected as a whole" in report["ida.csv"]["reason"]
        assert report["leeme.txt"]["status"] == "skipped"
        rejected = report["jornada/rota.csv"]
        assert rejected["status"] == "rejected"
        assert rejected["reason"].startswith("Not a valid results CSV")
        assert rejected["details"][0]["row"] == 2
        assert rejected["details"][0]["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_zip_report_lists_every_dangerous_file_not_only_the_first(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            for name, content in {"ida.csv": CSV_IDA, "../evil.csv": CSV_VUELTA, "/etc/otro.csv": CSV_VUELTA}.items():
                info = ZipInfo("entry")
                info.filename = name
                archive.writestr(info, content)
            link = ZipInfo("enlace.csv")
            link.external_attr = 0o120777 << 16  # S_IFLNK
            archive.writestr(link, "/etc/passwd")

        result = DataSetService().save_temp_zip(_zip_upload(buffer.getvalue()), owner)

        assert "unsafe path" in result["message"]
        report = _by_file(result)
        assert report["../evil.csv"]["status"] == report["/etc/otro.csv"]["status"] == "rejected"
        assert "zip slip" in report["../evil.csv"]["reason"]
        assert report["enlace.csv"]["status"] == "rejected"
        assert "Symbolic links" in report["enlace.csv"]["reason"]
        assert report["ida.csv"]["status"] == "not_imported"
        assert not os.path.isdir(owner.temp_folder())


def test_zip_report_blames_the_file_whose_name_is_too_long(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        long_name = "x" * 117 + ".csv"
        assert len(long_name) == 121

        result = DataSetService().save_temp_zip(_zip_upload({"ida.csv": CSV_IDA, long_name: CSV_VUELTA}), owner)

        assert (result["status"], result["code"]) == ("error", 400)
        report = _by_file(result)
        assert (report[long_name]["status"], report[long_name]["reason"]) == ("rejected", "The file name is too long")
        assert report["ida.csv"]["status"] == "not_imported"
        assert not os.path.isdir(owner.temp_folder())


def test_zip_report_of_a_zip_without_csv_lists_what_was_skipped(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = DataSetService().save_temp_zip(_zip_upload({"leeme.txt": "notas", "datos/mapa.png": b"x"}), owner)

        assert result["message"] == "The ZIP does not contain any CSV file"
        assert [(item["file"], item["status"]) for item in result["report"]] == [
            ("leeme.txt", "skipped"),
            ("datos/mapa.png", "skipped"),
        ]


def test_zip_problems_of_the_archive_itself_have_no_report(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()

        not_a_zip = service.save_temp_zip(_zip_upload(b"esto no es un zip"), owner)
        too_many = service.save_temp_zip(_zip_upload({f"j{n}.csv": CSV_IDA for n in range(MAX_ZIP_ENTRIES + 1)}), owner)

        assert "report" not in not_a_zip
        assert "report" not in too_many


def test_an_edit_logs_each_changed_field_with_who_when_and_the_old_and_new_values(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft")

        DataSetService().update_metadata(
            dataset, {"title": "Final", "tags": "one,two", "description": dataset.ds_meta_data.description}, owner
        )

        log = {change.field: change for change in MetadataChange.query.all()}
        assert set(log) == {"title", "tags"}
        assert (log["title"].old_value, log["title"].new_value) == ("Draft", "Final")
        assert (log["tags"].old_value, log["tags"].new_value) == ("tag1,tag2", "one,two")
        assert {change.user_id for change in log.values()} == {owner.id}
        assert {change.data_set_id for change in log.values()} == {dataset.id}
        assert log["title"].changed_at == log["tags"].changed_at


def test_a_field_that_was_empty_is_logged_with_no_old_value_and_one_that_is_cleared_with_no_new_value(
    test_app, clean_database
):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)

        DataSetService().update_metadata(dataset, {"publication_doi": "https://doi.org/10.5555/paper"}, owner)
        DataSetService().update_metadata(dataset, {"publication_doi": "", "tags": ""}, owner)

        doi_log = MetadataChange.query.filter_by(field="publication_doi").order_by(MetadataChange.id).all()
        assert [(c.old_value, c.new_value) for c in doi_log] == [
            (None, "https://doi.org/10.5555/paper"),
            ("https://doi.org/10.5555/paper", None),
        ]
        assert MetadataChange.query.filter_by(field="tags").one().new_value is None


def test_two_edits_leave_two_separate_entries_in_order(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="One")

        DataSetService().update_metadata(dataset, {"title": "Two"}, owner)
        DataSetService().update_metadata(dataset, {"title": "Three"}, owner)

        log = MetadataChange.query.order_by(MetadataChange.id).all()
        assert [(c.old_value, c.new_value) for c in log] == [("One", "Two"), ("Two", "Three")]
        assert [c.field for c in dataset.metadata_changes] == ["title", "title"]


def test_an_edit_that_changes_nothing_logs_nothing(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Same")

        result = DataSetService().update_metadata(dataset, {"title": "Same", "tags": " tag1,tag2 "}, owner)

        assert result["changes"] == {}
        assert MetadataChange.query.count() == 0


def test_an_edit_that_is_rejected_or_fails_logs_nothing(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        dataset = _make_dataset(owner, title="Draft")
        service = DataSetService()

        assert service.update_metadata(dataset, {"title": "Stolen"}, other)["code"] == 403
        with patch.object(service.repository.session, "commit", side_effect=Exception("boom")):
            assert service.update_metadata(dataset, {"title": "Changed"}, owner)["code"] == 500

        assert MetadataChange.query.count() == 0
        assert DSMetaData.query.one().title == "Draft"


def test_the_football_fields_are_logged_too(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_football_dataset(owner)

        DataSetService().update_metadata(dataset, {"competition": "Segunda", "country": "Portugal"}, owner)

        log = {c.field: (c.old_value, c.new_value) for c in MetadataChange.query.all()}
        assert set(log) == {"competition", "country"}
        assert log["country"][1] == "Portugal"


def test_the_change_log_names_the_profile_of_the_author_and_never_their_email(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft")
        DataSetService().update_metadata(dataset, {"title": "Final"}, owner)

        change = MetadataChange.query.one()

        assert change.author_name() == "Owner"
        assert "owner@example.com" not in change.author_name()


def test_deleting_a_dataset_deletes_its_change_log(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft")
        DataSetService().update_metadata(dataset, {"title": "Final"}, owner)

        db.session.delete(dataset)
        db.session.commit()

        assert MetadataChange.query.count() == 0


def test_a_transport_error_never_writes_the_access_token_in_the_logs(test_app, clean_database, monkeypatch, caplog):
    sentinel = "sentinel-token-38-do-not-log"
    monkeypatch.setenv("ZENODO_ACCESS_TOKEN", sentinel)
    # Port 9 on loopback is closed: requests fails with an error whose text includes the URL and its token.
    monkeypatch.setenv("ZENODO_API_URL", "http://127.0.0.1:9/api/deposit/depositions")
    caplog.set_level(logging.DEBUG)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft", doi="10.1234/draft", deposition_id=7)

        result = DataSetService().update_metadata(dataset, {"title": "Changed"}, owner)

        assert result["code"] == 502
        assert DSMetaData.query.one().title == "Draft"
    assert "could not be updated" in caplog.text
    assert sentinel not in caplog.text


ZENODO = "app.features.zenodo.services.ZenodoService"


def _upload_two_files(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    user = _make_user("owner@example.com")
    temp = tmp_path / "temp"
    _stage_csv_files(temp, **{"ida.csv": CSV_IDA, "vuelta.csv": CSV_VUELTA})
    return DataSetService().upload_football_dataset(_football_form(["ida.csv", "vuelta.csv"]), _uploader(user, temp))


def test_a_new_football_dataset_is_published_with_its_files_and_keeps_the_doi(
    test_app, clean_database, monkeypatch, tmp_path
):
    with test_app.app_context():
        with (
            patch(f"{ZENODO}.create_new_deposition", return_value={"id": 7, "conceptrecid": "6"}),
            patch(f"{ZENODO}.upload_dataset_file") as upload,
            patch(f"{ZENODO}.publish_deposition") as publish,
            patch(f"{ZENODO}.get_deposition", return_value={"doi": "10.5072/f.7", "conceptdoi": "10.5072/f.6"}),
        ):
            result = _upload_two_files(tmp_path, monkeypatch)

        assert (result["status"], result["code"]) == ("ok", 200)
        assert sorted(call.args[2] for call in upload.call_args_list) == ["ida.csv", "vuelta.csv"]
        assert all(os.path.isfile(call.args[1]) for call in upload.call_args_list)
        publish.assert_called_once_with(7)
        meta = FootballDataSet.query.one().ds_meta_data
        assert (meta.deposition_id, meta.concept_rec_id) == (7, 6)
        assert (meta.dataset_doi, meta.dataset_concept_doi) == ("10.5072/f.7", "10.5072/f.6")


def test_a_football_dataset_stays_local_when_the_deposition_cannot_be_created(
    test_app, clean_database, monkeypatch, tmp_path
):
    with test_app.app_context():
        with patch(f"{ZENODO}.create_new_deposition", side_effect=ConnectionError("down")):
            result = _upload_two_files(tmp_path, monkeypatch)

        assert (result["status"], result["code"]) == ("ok", 200)
        meta = FootballDataSet.query.one().ds_meta_data
        assert (meta.deposition_id, meta.dataset_doi) == (None, None)


def test_a_failed_file_upload_leaves_the_football_dataset_saved_without_a_doi(
    test_app, clean_database, monkeypatch, tmp_path, caplog
):
    sentinel = "sentinel-token-24-do-not-log"
    with test_app.app_context():
        with (
            patch(f"{ZENODO}.create_new_deposition", return_value={"id": 7, "conceptrecid": "6"}),
            patch(f"{ZENODO}.upload_dataset_file", side_effect=Exception(f"url?access_token={sentinel}")),
            patch(f"{ZENODO}.publish_deposition") as publish,
        ):
            result = _upload_two_files(tmp_path, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert "could not be published" in result["message"]
        assert sentinel not in result["message"]
        publish.assert_not_called()
        meta = FootballDataSet.query.one().ds_meta_data
        assert (meta.deposition_id, meta.dataset_doi) == (7, None)
    assert sentinel not in caplog.text


# --------------------------------------------------------------------------
# Import from GitHub (#31): the repository ZIP goes through the treatment of #30
# --------------------------------------------------------------------------


def _repository_zip(files, root="espana-main"):
    """The ZIP that GitHub serves: everything under one ``<repository>-<branch>/`` directory."""
    return _zip_bytes({f"{root}/{name}": content for name, content in files.items()})


@pytest.fixture
def github(monkeypatch):
    """GitHub without network: ``github.zip`` is what the download returns; ``github.requested`` the sources asked."""

    class FakeGithub:
        zip = None
        error = None
        requested = []

        def fetch(self, source):
            self.requested.append(source)
            if self.error:
                raise self.error
            return self.zip

    fake = FakeGithub()
    fake.requested = []
    monkeypatch.setattr(dataset_services, "fetch_repository_zip", fake.fetch)
    return fake


def _import(owner, url="https://github.com/openfootball/espana", branch=None, folder=None):
    return DataSetService().import_github_repository(url, branch, folder, owner)


def test_import_github_keeps_the_csv_files_of_the_whole_repository(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _repository_zip(
            {"2024-25/ida.csv": CSV_IDA, "2024-25/vuelta.csv": CSV_VUELTA, "README.md": "datos", "src/app.py": "x"}
        )

        result = _import(owner)

        assert (result["status"], result["code"]) == ("ok", 200)
        assert result["filenames"] == ["ida.csv", "vuelta.csv"]
        assert sorted(os.listdir(owner.temp_folder())) == ["ida.csv", "vuelta.csv"]
        assert (github.requested[0].owner, github.requested[0].repo) == ("openfootball", "espana")


def test_import_github_passes_the_branch_and_the_folder_and_takes_only_that_folder(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        broken = f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"
        github.zip = _repository_zip(
            {"2024-25/ida.csv": CSV_IDA, "2023-24/rota.csv": broken, "ida-2024.csv": CSV_VUELTA}
        )

        result = _import(owner, branch="temporada", folder="/2024-25/")

        assert result["filenames"] == ["ida.csv"]  # the broken file and the root one are outside the folder
        assert (github.requested[0].branch, github.requested[0].folder) == ("temporada", "2024-25")


def test_import_github_accepts_a_tree_url_with_branch_and_folder(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _repository_zip({"2024-25/ida.csv": CSV_IDA, "otra/vuelta.csv": CSV_VUELTA})

        result = _import(owner, url="https://github.com/openfootball/espana/tree/main/2024-25")

        assert result["filenames"] == ["ida.csv"]
        assert (github.requested[0].branch, github.requested[0].folder) == ("main", "2024-25")


def test_import_github_does_not_count_the_files_it_does_not_read_against_the_zip_limit(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    """A repository has far more files than the 100 of an uploaded ZIP; only the CSV files are limited."""
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        files = {f"src/modulo_{n}.py": "x" for n in range(MAX_ZIP_ENTRIES * 3)}
        github.zip = _repository_zip({**files, "datos/ida.csv": CSV_IDA})

        result = _import(owner)

        assert result["filenames"] == ["ida.csv"]


def test_import_github_rejects_a_repository_with_too_many_files(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dataset_services, "MAX_GITHUB_ENTRIES", 20)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _repository_zip({f"f{n}.txt": "x" for n in range(21)})

        result = _import(owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "too many files" in result["message"]
    assert MAX_GITHUB_ENTRIES > MAX_ZIP_ENTRIES


def test_import_github_rejects_more_csv_files_than_an_uploaded_zip_may_have(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _repository_zip({f"datos/jornada_{n}.csv": CSV_IDA for n in range(MAX_ZIP_ENTRIES + 1)})

        result = _import(owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "too many CSV files" in result["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_import_github_rejects_it_all_when_a_csv_is_invalid_and_names_the_file_inside_the_repository(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        broken = f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"
        github.zip = _repository_zip({"2024-25/ida.csv": CSV_IDA, "2024-25/rota.csv": broken})

        result = _import(owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert (result["errors"][0]["file"], result["errors"][0]["row"]) == ("2024-25/rota.csv", 2)
        assert not os.path.isdir(owner.temp_folder())


def test_import_github_says_so_when_there_are_no_csv_files(test_app, clean_database, monkeypatch, tmp_path, github):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _repository_zip({"README.md": "datos", "datos/ida.csv": CSV_IDA})

        whole = _import(owner, folder="vacia")
        github.zip = _repository_zip({"README.md": "datos"})
        nothing = _import(owner)

        assert whole["message"] == "No CSV file found in the folder vacia"
        assert nothing["message"] == "No CSV file found in the repository"
        assert not os.path.isdir(owner.temp_folder())


def test_import_github_ignores_a_symbolic_link_outside_the_folder_but_not_inside_it(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        def with_link(where):
            buffer = BytesIO()
            with ZipFile(buffer, "w") as archive:
                archive.writestr(ZipInfo("espana-main/datos/ida.csv"), CSV_IDA)
                link = ZipInfo(f"espana-main/{where}/enlace.csv")
                link.external_attr = 0o120777 << 16  # S_IFLNK
                archive.writestr(link, "/etc/passwd")
            return buffer.getvalue()

        github.zip = with_link("docs")
        outside = _import(owner, folder="datos")
        github.zip = with_link("datos")
        inside = _import(owner, folder="datos")

        assert outside["filenames"] == ["ida.csv"]
        assert (inside["status"], inside["code"]) == ("error", 400)
        assert "symbolic link" in inside["message"]


def test_import_github_still_rejects_zip_slip_paths(test_app, clean_database, monkeypatch, tmp_path, github):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _zip_bytes({"espana-main/datos/ida.csv": CSV_IDA, "espana-main/../../evil.csv": CSV_VUELTA})

        result = _import(owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "unsafe path" in result["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_import_github_rejects_a_zip_bomb_inside_the_repository(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _repository_zip({"datos/enorme.csv": f"{CSV_HEADER}\n" + "0" * (11 * 1024 * 1024)})

        result = _import(owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "too large once decompressed" in result["message"]


def test_import_github_reports_what_github_says_with_its_status(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.error = GitHubImportError("The repository openfootball/espana does not exist or is private", 404)

        result = _import(owner)

        assert (result["status"], result["code"]) == ("error", 404)
        assert "does not exist or is private" in result["message"]
        assert not os.path.isdir(owner.temp_folder())


def test_import_github_does_not_ask_github_for_an_invalid_url(test_app, clean_database, monkeypatch, tmp_path, github):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = _import(owner, url="https://evil.com/openfootball/espana")

        assert (result["status"], result["code"]) == ("error", 400)
        assert github.requested == []


def test_import_github_rejects_a_download_that_is_not_a_zip(test_app, clean_database, monkeypatch, tmp_path, github):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = b"<html>not a zip</html>"

        result = _import(owner)

        assert (result["status"], result["code"]) == ("error", 400)
        assert result["message"] == "The file is not a valid ZIP archive"


def test_import_github_report_lists_the_csv_files_of_the_folder_with_their_path_in_the_repository(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _repository_zip(
            {"datos/ida.csv": CSV_IDA, "datos/leeme.txt": "notas", "README.md": "datos", "otra/vuelta.csv": CSV_VUELTA}
        )

        result = _import(owner, folder="datos")

        assert result["report"] == [
            {"file": "datos/ida.csv", "status": "imported", "reason": "", "stored_as": "ida.csv"}
        ]
        assert result["skipped"] == []  # the files of a repository that are not CSV are not listed


def test_import_github_report_gives_every_problem_of_the_folder_and_what_was_not_imported(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        broken = f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"
        github.zip = _repository_zip({"datos/ida.csv": CSV_IDA, "datos/rota.csv": broken, "otra/rota.csv": broken})

        result = _import(owner, folder="datos")

        assert (result["status"], result["code"]) == ("error", 400)
        report = _by_file(result)
        assert list(report) == ["datos/ida.csv", "datos/rota.csv"]
        assert report["datos/ida.csv"]["status"] == "not_imported"
        assert report["datos/rota.csv"]["status"] == "rejected"
        assert report["datos/rota.csv"]["details"][0]["row"] == 2
        assert not os.path.isdir(owner.temp_folder())


def test_import_github_report_blames_an_unsafe_path_without_the_root_directory(
    test_app, clean_database, monkeypatch, tmp_path, github
):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        github.zip = _zip_bytes({"espana-main/datos/ida.csv": CSV_IDA, "espana-main/../../evil.csv": CSV_VUELTA})

        report = _by_file(_import(owner))

        assert report["../../evil.csv"]["status"] == "rejected"
        assert "zip slip" in report["../../evil.csv"]["reason"]
        assert report["datos/ida.csv"]["status"] == "not_imported"


# --------------------------------------------------------------------------
# Partial upload (#61): no orphan draft and no exception text in the message
# --------------------------------------------------------------------------


def test_upload_dataset_deletes_the_draft_when_the_concept_cannot_be_stored(
    test_app, clean_database, monkeypatch, tmp_path
):
    deleted = []

    class InvalidConcept(_FakeZenodo):
        def create_new_deposition(self, dataset):
            return {"id": 101, "conceptrecid": "abc"}

        def delete_deposition(self, deposition_id):
            deleted.append(deposition_id)

    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)

        result = _upload_with(InvalidConcept, dataset, owner, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert result["message"] == dataset_services.PARTIAL_CONCEPT_MESSAGE
        assert deleted == [101]


def test_upload_dataset_stays_partial_when_the_draft_cannot_be_deleted(
    test_app, clean_database, monkeypatch, tmp_path, caplog
):
    sentinel = "sentinel-token-61-do-not-log"

    class UndeletableDraft(_FakeZenodo):
        def create_new_deposition(self, dataset):
            return {"id": 101, "conceptrecid": "abc"}

        def delete_deposition(self, deposition_id):
            raise Exception(f"url?access_token={sentinel}")

    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)

        result = _upload_with(UndeletableDraft, dataset, owner, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert DSMetaDataRepository().get_by_id(dataset.ds_meta_data_id).deposition_id is None
    assert "could not be deleted" in caplog.text
    assert sentinel not in caplog.text


def test_upload_dataset_does_not_show_nor_log_the_error_text_when_publishing_fails(
    test_app, clean_database, monkeypatch, tmp_path, caplog
):
    """The text of the error can carry the URL with the token (#38); the deposition is kept, not deleted."""
    sentinel = "sentinel-token-61-do-not-log"
    deleted = []

    class FailingPublish(_FakeZenodo):
        def publish_deposition(self, deposition_id):
            raise Exception(f"url?access_token={sentinel}")

        def delete_deposition(self, deposition_id):
            deleted.append(deposition_id)

    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)

        result = _upload_with(FailingPublish, dataset, owner, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert result["message"] == dataset_services.PARTIAL_PUBLISH_MESSAGE
        assert deleted == []
        meta = DSMetaDataRepository().get_by_id(dataset.ds_meta_data_id)
        assert (meta.deposition_id, meta.dataset_doi) == (101, None)
    assert sentinel not in caplog.text


def test_upload_dataset_does_not_log_the_error_text_when_the_deposition_cannot_be_created(
    test_app, clean_database, monkeypatch, tmp_path, caplog
):
    """Zenodo down: the error of the request carries the URL with the token; only its type is logged."""
    sentinel = "sentinel-token-61-create-do-not-log"

    class FailingCreate(_FakeZenodo):
        def create_new_deposition(self, dataset):
            raise Exception(f"https://zenodo.org/api/deposit/depositions?access_token={sentinel}")

    monkeypatch.chdir(tmp_path)
    caplog.set_level(logging.DEBUG)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)

        result = _upload_with(FailingCreate, dataset, owner, monkeypatch)

        assert result["code"] == 200
        assert sentinel not in result["message"]
        assert DSMetaDataRepository().get_by_id(dataset.ds_meta_data_id).deposition_id is None
    assert "could not be created (Exception)" in caplog.text
    assert sentinel not in caplog.text


def test_a_football_dataset_deletes_the_draft_when_the_concept_cannot_be_stored(
    test_app, clean_database, monkeypatch, tmp_path
):
    with test_app.app_context():
        with (
            patch(f"{ZENODO}.create_new_deposition", return_value={"id": 7, "conceptrecid": "seis"}),
            patch(f"{ZENODO}.delete_deposition") as delete,
            patch(f"{ZENODO}.upload_dataset_file") as upload,
        ):
            result = _upload_two_files(tmp_path, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert result["message"] == dataset_services.PARTIAL_CONCEPT_MESSAGE
        delete.assert_called_once_with(7)
        upload.assert_not_called()
        meta = FootballDataSet.query.one().ds_meta_data
        assert (meta.deposition_id, meta.concept_rec_id) == (None, None)


def test_a_football_dataset_keeps_its_deposition_when_publishing_fails(test_app, clean_database, monkeypatch, tmp_path):
    with test_app.app_context():
        with (
            patch(f"{ZENODO}.create_new_deposition", return_value={"id": 7, "conceptrecid": "6"}),
            patch(f"{ZENODO}.upload_dataset_file"),
            patch(f"{ZENODO}.publish_deposition", side_effect=ConnectionError("down")),
            patch(f"{ZENODO}.delete_deposition") as delete,
        ):
            result = _upload_two_files(tmp_path, monkeypatch)

        assert result["message"] == dataset_services.PARTIAL_PUBLISH_MESSAGE
        delete.assert_not_called()
        assert FootballDataSet.query.one().ds_meta_data.deposition_id == 7


# --------------------------------------------------------------------------
# Gaps of the upload found in the audit of #57: seeder, write errors and publication
# --------------------------------------------------------------------------

UVL_EXAMPLES = os.path.join(os.path.dirname(dataset_services.__file__), "uvl_examples")


def _seed_users():
    from app.features.auth.seeders import AuthSeeder

    AuthSeeder().run()


def test_dataset_seeder_loads_four_uvl_datasets_with_their_files_in_version_folders(
    test_app, clean_database, monkeypatch, tmp_path
):
    from app.features.dataset.models import DataSet
    from app.features.dataset.seeders import DataSetSeeder

    shutil.copytree(UVL_EXAMPLES, tmp_path / "app" / "features" / "dataset" / "uvl_examples")
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        _seed_users()
        DataSetSeeder().run()

        datasets = DataSet.query.order_by(DataSet.id).all()
        assert [d.ds_meta_data.title for d in datasets] == [f"Sample dataset {i}" for i in range(1, 5)]
        assert [len(d.feature_models) for d in datasets] == [3, 3, 3, 3]
        assert len({d.user_id for d in datasets}) == 2  # alternated between user1 and user2
        for dataset in datasets:
            assert dataset.ds_meta_data.dataset_doi.startswith("10.1234/dataset")
            for feature_model in dataset.feature_models:
                hubfile = feature_model.files[0]
                path = hubfile.get_path()
                assert f"{os.sep}v1{os.sep}" in path  # the storage of #34: uploads/user_<id>/dataset_<id>/v1/
                assert os.path.getsize(path) == hubfile.size


def test_dataset_seeder_needs_the_users_first(test_app, clean_database):
    from app.features.dataset.seeders import DataSetSeeder

    with test_app.app_context():
        with pytest.raises(Exception, match="seed users first"):
            DataSetSeeder().run()


def test_save_temp_csv_rejects_a_name_that_becomes_too_long_when_it_is_numbered(
    test_app, clean_database, monkeypatch, tmp_path
):
    """At the limit the name is accepted; numbering a repeated one adds " (1)" and goes over it."""
    monkeypatch.chdir(tmp_path)
    name = "j" * (dataset_services.MAX_CSV_FILENAME_LENGTH - len(".csv")) + ".csv"
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()

        first = service.save_temp_csv(_csv_upload(name), owner)
        second = service.save_temp_csv(_csv_upload(name), owner)

        assert (first["code"], first["filename"]) == (200, name)
        assert (second["status"], second["code"]) == ("error", 400)
        assert "too long" in second["message"]
        assert os.listdir(owner.temp_folder()) == [name]


def _failing_open(fail_on_call):
    """``open`` that fails on its n-th call to write, as a full disk would; the other calls work."""
    real_open = open
    calls = {"n": 0}

    def fake_open(path, mode="r", *args, **kwargs):
        if "w" in mode:
            calls["n"] += 1
            if calls["n"] == fail_on_call:
                raise OSError("No space left on device")
        return real_open(path, mode, *args, **kwargs)

    return fake_open


def test_save_temp_csv_reports_a_write_error_without_its_details(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dataset_services, "open", _failing_open(1), raising=False)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = DataSetService().save_temp_csv(_csv_upload("ida.csv"), owner)

        assert (result["status"], result["code"]) == ("error", 500)
        assert result["message"] == "The file could not be saved"
        assert os.listdir(owner.temp_folder()) == []


def test_save_temp_zip_removes_what_it_wrote_when_a_later_file_cannot_be_saved(
    test_app, clean_database, monkeypatch, tmp_path
):
    """All or none: the CSV already written is removed when the next one fails."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dataset_services, "open", _failing_open(2), raising=False)
    with test_app.app_context():
        owner = _make_user("owner@example.com")

        result = DataSetService().save_temp_zip(_zip_upload({"ida.csv": CSV_IDA, "vuelta.csv": CSV_VUELTA}), owner)

        assert (result["status"], result["code"]) == ("error", 500)
        assert result["message"] == "The files could not be saved"
        assert os.listdir(owner.temp_folder()) == []


def test_upload_football_dataset_turns_an_invalid_value_into_a_400_and_saves_nothing(
    test_app, clean_database, monkeypatch, tmp_path
):
    def rejecting_dataset(**_kwargs):
        raise ValueError("data_source must be at most 255 characters, got 300")

    monkeypatch.setattr(dataset_services, "FootballDataSet", rejecting_dataset)
    with test_app.app_context():
        result = _upload_two_files(tmp_path, monkeypatch)

        assert (result["status"], result["code"]) == ("error", 400)
        assert "at most 255 characters" in result["message"]
        assert FootballDataSet.query.count() == 0
        assert sorted(os.listdir(tmp_path / "temp")) == ["ida.csv", "vuelta.csv"]  # still there to fix and retry


def test_a_deposition_without_concept_leaves_the_football_dataset_local(
    test_app, clean_database, monkeypatch, tmp_path
):
    with test_app.app_context():
        with (
            patch(f"{ZENODO}.create_new_deposition", return_value={"id": 7}),
            patch(f"{ZENODO}.upload_dataset_file") as upload,
        ):
            result = _upload_two_files(tmp_path, monkeypatch)

        assert (result["status"], result["code"]) == ("ok", 200)
        upload.assert_not_called()
        meta = FootballDataSet.query.one().ds_meta_data
        assert (meta.deposition_id, meta.concept_rec_id, meta.dataset_doi) == (None, None, None)


def test_a_concept_that_is_not_a_number_leaves_the_football_dataset_saved_and_partial(
    test_app, clean_database, monkeypatch, tmp_path
):
    with test_app.app_context():
        with (
            patch(f"{ZENODO}.create_new_deposition", return_value={"id": 7, "conceptrecid": "seis"}),
            patch(f"{ZENODO}.upload_dataset_file") as upload,
        ):
            result = _upload_two_files(tmp_path, monkeypatch)

        assert (result["status"], result["code"]) == ("partial", 200)
        assert "concept is invalid or already in use" in result["message"]
        upload.assert_not_called()
        meta = FootballDataSet.query.one().ds_meta_data
        assert (meta.concept_rec_id, meta.dataset_doi) == (None, None)
