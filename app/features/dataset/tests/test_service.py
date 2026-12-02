"""Service-level tests for dataset — orchestration on top of a real database."""

import os
import shutil
from datetime import datetime, timezone
from io import BytesIO
from zipfile import ZipFile

import pytest
from werkzeug.datastructures import FileStorage

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import (
    DatasetType,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
    FootballDataSet,
    PublicationType,
)
from app.features.dataset.repositories import AuthorRepository, DataSetRepository, DSMetaDataRepository
from app.features.dataset.seeders import ACTIVITY_PROFILES, VIEWS_PER_DOWNLOAD, DatasetActivitySeeder
from app.features.dataset.services import (
    DataSetService,
    DOIMappingService,
    DSDownloadRecordService,
    DSMetaDataService,
    DSViewRecordService,
)

pytestmark = pytest.mark.service


def _make_user(email):
    return UserRepository().create(email=email, password="secret")


def _make_dataset(user, title="Sample dataset", doi=None):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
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
