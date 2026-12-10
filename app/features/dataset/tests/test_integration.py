"""HTTP integration tests for dataset via the Flask test client.

Covers the HTML routes (list / DOI landing page / unsynchronized view / temp
file endpoints) as well as the ``/api/v1/datasets`` REST resource.
"""

import io
import zipfile
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import (
    DataSetRepository,
    DOIMappingRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.featuremodel.repositories import FeatureModelRepository, FMMetaDataRepository
from app.features.hubfile.repositories import HubfileRepository

pytestmark = pytest.mark.integration


def _signup(test_client, email="owner@example.com", password="ownerpass"):
    """Register a user through the auth blueprint; the response leaves them logged in."""
    response = test_client.post(
        "/signup/",
        data={"email": email, "password": password, "name": "Olivia", "surname": "Owner"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return UserRepository().get_by_email(email).id


UPDATE_DEPOSITION = "app.features.zenodo.services.ZenodoService.update_deposition_metadata"


def _make_dataset(user_id, title="Sample dataset", doi=None, tags="tag1,tag2"):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
        deposition_id=7,
        tags=tags,
    )
    return DataSetRepository().create(
        user_id=user_id,
        ds_meta_data_id=meta.id,
        created_at=datetime.now(timezone.utc),
    )


def _attach_file(dataset, name="file1.uvl", size=2048):
    fm_meta = FMMetaDataRepository().create(
        uvl_filename=name,
        title="Feature model",
        description="A feature model",
        publication_type=PublicationType.SOFTWARE_DOCUMENTATION,
    )
    feature_model = FeatureModelRepository().create(data_set_id=dataset.id, fm_meta_data_id=fm_meta.id)
    return HubfileRepository().create(name=name, checksum="deadbeef", size=size, feature_model_id=feature_model.id)


def test_upload_page_redirects_anonymous_visitors_to_login(test_client):
    response = test_client.get("/dataset/upload", follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_list_dataset_shows_only_the_logged_in_users_datasets(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        stranger = UserRepository().create(email="stranger@example.com", password="pass")
        _make_dataset(user_id, title="My published dataset", doi="10.1234/mine")
        _make_dataset(user_id, title="My local dataset")
        _make_dataset(stranger.id, title="Somebody elses dataset", doi="10.1234/theirs")

    response = test_client.get("/dataset/list")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "My published dataset" in body
    assert "My local dataset" in body
    assert "Somebody elses dataset" not in body


def test_unsynchronized_dataset_page_renders_for_its_owner(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Work in progress").id

    response = test_client.get(f"/dataset/unsynchronized/{dataset_id}/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Work in progress" in body
    assert "Data Management Plan" in body


def test_unsynchronized_dataset_page_404s_once_the_dataset_has_a_doi(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Published", doi="10.1234/published").id

    assert test_client.get(f"/dataset/unsynchronized/{dataset_id}/").status_code == 404


def test_stats_endpoint_breaks_downloads_and_visits_down_by_month(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Stats", doi="10.1234/stats").id
        for when, cookie in (
            (datetime(2026, 9, 2, tzinfo=timezone.utc), "cookie-a"),
            (datetime(2026, 10, 5, tzinfo=timezone.utc), "cookie-b"),
        ):
            DSDownloadRecordRepository().create(
                user_id=None, dataset_id=dataset_id, download_date=when, download_cookie=cookie
            )
        DSViewRecordRepository().create(
            user_id=None,
            dataset_id=dataset_id,
            view_date=datetime(2026, 10, 9, tzinfo=timezone.utc),
            view_cookie="cookie-v",
        )

    response = test_client.get(f"/api/v1/datasets/{dataset_id}/stats")
    assert response.status_code == 200
    assert response.get_json() == {
        "downloads": {"total": 2, "by_month": {"2026-09": 1, "2026-10": 1}},
        "views": {"total": 1, "by_month": {"2026-10": 1}},
    }

    missing = test_client.get(f"/api/v1/datasets/{dataset_id + 999}/stats")
    assert missing.status_code == 404
    assert missing.get_json() == {"message": "DataSet not found"}


def test_downloads_and_views_show_on_the_api_and_count_each_browser_once(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Counted", doi="10.1234/counted").id

    # The download and the visit set cookies, so the test client keeps the same browser for every request.
    before = test_client.get(f"/api/v1/datasets/{dataset_id}").get_json()
    assert (before["downloads"], before["views"]) == (0, 0)

    assert test_client.get(f"/dataset/download/{dataset_id}").status_code == 200
    assert test_client.get("/doi/10.1234/counted/").status_code == 200
    after = test_client.get(f"/api/v1/datasets/{dataset_id}").get_json()
    assert (after["downloads"], after["views"]) == (1, 1)

    # Same browser again: the counters stay at one unique download and one unique visit.
    test_client.get(f"/dataset/download/{dataset_id}")
    test_client.get("/doi/10.1234/counted/")
    again = test_client.get(f"/api/v1/datasets/{dataset_id}").get_json()
    assert (again["downloads"], again["views"]) == (1, 1)


def test_doi_landing_page_renders_the_dataset_and_sets_a_view_cookie(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Findable dataset", doi="10.1234/findable")

    response = test_client.get("/doi/10.1234/findable/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Findable dataset" in body
    assert "view_cookie" in response.headers.get("Set-Cookie", "")


def test_doi_landing_page_renders_a_dataset_without_tags(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Untagged dataset", doi="10.1234/untagged", tags=None)

    response = test_client.get("/doi/10.1234/untagged/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Untagged dataset" in body


def test_doi_landing_page_redirects_a_superseded_doi(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Findable dataset", doi="10.5678/new")
        DOIMappingRepository().create(dataset_doi_old="10.1234/old", dataset_doi_new="10.5678/new")

    response = test_client.get("/doi/10.1234/old/", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/doi/10.5678/new/")


def test_doi_landing_page_404s_for_an_unknown_doi(test_client):
    assert test_client.get("/doi/10.1234/does-not-exist/").status_code == 404


def test_upload_dataset_rejects_a_form_that_fails_validation(test_client):
    _signup(test_client)

    response = test_client.post("/dataset/upload", data={"title": "", "desc": ""})

    assert response.status_code == 400
    errors = response.get_json()["message"]
    assert "title" in errors
    assert "desc" in errors


def test_temp_file_upload_rejects_anything_that_is_not_uvl(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    response = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(b"not a model"), "notes.txt")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json()["message"] == "No valid file"


def test_temp_uvl_file_can_be_uploaded_and_then_deleted(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    upload = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 200
    filename = upload.get_json()["filename"]
    assert filename == "model.uvl"

    deleted = test_client.post("/dataset/file/delete", json={"file": filename})
    assert deleted.status_code == 200
    assert deleted.get_json()["message"] == "File deleted successfully"

    # The file is gone, so a second delete reports it as missing.
    missing = test_client.post("/dataset/file/delete", json={"file": filename})
    assert missing.status_code == 404
    assert missing.get_json()["error"] == "Error: File not found"


def test_temp_file_delete_redirects_anonymous_visitors_to_login(test_client):
    response = test_client.post("/dataset/file/delete", json={"file": "model.uvl"}, follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_api_lists_every_dataset_with_its_files(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        first = _make_dataset(user_id, title="First dataset", doi="10.1234/first")
        file_id = _attach_file(first, name="file1.uvl", size=2048).id
        _make_dataset(user_id, title="Second dataset")

    response = test_client.get("/api/v1/datasets/")
    payload = response.get_json()

    assert response.status_code == 200
    assert {item["name"] for item in payload["items"]} == {"First dataset", "Second dataset"}

    published = next(item for item in payload["items"] if item["name"] == "First dataset")
    assert published["doi"].endswith("/doi/10.1234/first")
    assert published["files"] == [{"file_id": file_id, "file_name": "file1.uvl", "size": "2.0 KB"}]
    assert "created" in published


def test_api_returns_a_single_dataset_or_404(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Only dataset", doi="10.1234/only").id

    found = test_client.get(f"/api/v1/datasets/{dataset_id}")
    assert found.status_code == 200
    assert found.get_json()["dataset_id"] == dataset_id
    assert found.get_json()["name"] == "Only dataset"
    assert found.get_json()["files"] == []

    missing = test_client.get(f"/api/v1/datasets/{dataset_id + 999}")
    assert missing.status_code == 404
    assert missing.get_json()["message"] == "DataSet not found"


def test_api_serves_football_datasets_too(test_client, monkeypatch, tmp_path):
    dataset_id = _make_football_dataset(test_client, monkeypatch, tmp_path, _LEAGUE_CSV)
    with test_client.application.app_context():
        DSDownloadRecordRepository().create(
            user_id=None,
            dataset_id=dataset_id,
            download_date=datetime(2026, 10, 5, tzinfo=timezone.utc),
            download_cookie="cookie-a",
        )

    found = test_client.get(f"/api/v1/datasets/{dataset_id}")
    assert found.status_code == 200
    assert found.get_json()["name"] == "Liga de prueba 2024-25"
    assert [file["file_name"] for file in found.get_json()["files"]] == ["liga.csv"]

    listed = test_client.get("/api/v1/datasets/").get_json()["items"]
    assert [item["dataset_id"] for item in listed] == [dataset_id]

    stats = test_client.get(f"/api/v1/datasets/{dataset_id}/stats")
    assert stats.status_code == 200
    assert stats.get_json() == {
        "downloads": {"total": 1, "by_month": {"2026-10": 1}},
        "views": {"total": 0, "by_month": {}},
    }


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_api_does_not_let_anyone_write_datasets(test_client, method):
    with test_client.application.app_context():
        owner = UserRepository().create(email="api-owner@example.com", password="pass")
        dataset_id = _make_dataset(owner.id, title="Untouchable", doi="10.1234/untouchable").id
    url = "/api/v1/datasets/" if method == "post" else f"/api/v1/datasets/{dataset_id}"

    response = getattr(test_client, method)(url, json={"user_id": 999})

    assert response.status_code == 405
    with test_client.application.app_context():
        assert DataSetRepository().get_by_id(dataset_id).user_id != 999


# --------------------------------------------------------------------------
# Edit metadata (#37)
# --------------------------------------------------------------------------

EDIT_FORM = {
    "title": "Edited title",
    "desc": "Edited description",
    "publication_type": "thesis",
    "publication_doi": "",
    "tags": "edited",
}


def test_edit_page_redirects_anonymous_visitors_to_login(test_client):
    response = test_client.get("/dataset/1/edit", follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_edit_page_shows_the_current_metadata_to_the_owner(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Editable dataset", doi="10.1234/editable").id

    response = test_client.get(f"/dataset/{dataset_id}/edit")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Editable dataset" in body
    assert "Description for Editable dataset" in body


def test_edit_page_404s_for_an_unknown_dataset(test_client):
    _signup(test_client)

    assert test_client.get("/dataset/9999/edit").status_code == 404


def test_owner_can_edit_the_metadata_and_keeps_the_doi(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Before", doi="10.1234/before").id

    # The dataset is published, so the edit updates its deposition: the remote provider is simulated.
    with patch(UPDATE_DEPOSITION) as update_deposition:
        response = test_client.post(f"/dataset/{dataset_id}/edit", data=EDIT_FORM, follow_redirects=False)

    assert response.status_code == 302
    update_deposition.assert_called_once()
    assert "/dataset/list" in response.headers["Location"]
    with test_client.application.app_context():
        meta = DSMetaDataRepository().get_by_id(DataSetRepository().get_by_id(dataset_id).ds_meta_data_id)
        assert (meta.title, meta.description, meta.tags) == ("Edited title", "Edited description", "edited")
        assert meta.publication_type == PublicationType.THESIS
        assert meta.dataset_doi == "10.1234/before"


def test_edit_rejects_a_form_that_fails_validation_and_changes_nothing(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Untouched").id

    response = test_client.post(f"/dataset/{dataset_id}/edit", data={**EDIT_FORM, "title": ""})

    assert response.status_code == 400
    with test_client.application.app_context():
        meta = DSMetaDataRepository().get_by_id(DataSetRepository().get_by_id(dataset_id).ds_meta_data_id)
        assert meta.title == "Untouched"


def test_a_user_cannot_edit_the_dataset_of_somebody_else(test_client):
    _signup(test_client)
    with test_client.application.app_context():
        other = UserRepository().create(email="other@example.com", password="secret")
        dataset_id = _make_dataset(other.id, title="Not yours").id

    assert test_client.get(f"/dataset/{dataset_id}/edit").status_code == 403
    assert test_client.post(f"/dataset/{dataset_id}/edit", data=EDIT_FORM).status_code == 403
    with test_client.application.app_context():
        meta = DSMetaDataRepository().get_by_id(DataSetRepository().get_by_id(dataset_id).ds_meta_data_id)
        assert meta.title == "Not yours"


def test_the_dataset_page_offers_the_edit_link_only_to_the_owner(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Linked", doi="10.1234/linked").id

    assert f"/dataset/{dataset_id}/edit" in test_client.get("/doi/10.1234/linked/").get_data(as_text=True)

    test_client.get("/logout")
    assert f"/dataset/{dataset_id}/edit" not in test_client.get("/doi/10.1234/linked/").get_data(as_text=True)


@pytest.mark.parametrize(
    "field, value, accepted",
    [
        ("title", "t" * 120, True),
        ("title", "t" * 121, False),
        ("publication_doi", "https://doi.org/" + "a" * 104, True),
        ("publication_doi", "https://doi.org/" + "a" * 105, False),
        ("tags", "g" * 120, True),
        ("tags", "g" * 121, False),
    ],
)
def test_edit_accepts_120_characters_and_rejects_121_in_title_doi_and_tags(test_client, field, value, accepted):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Untouched").id

    response = test_client.post(f"/dataset/{dataset_id}/edit", data={**EDIT_FORM, field: value})

    with test_client.application.app_context():
        meta = DSMetaDataRepository().get_by_id(DataSetRepository().get_by_id(dataset_id).ds_meta_data_id)
        if accepted:
            assert response.status_code == 302
            assert getattr(meta, field) == value
        else:
            assert response.status_code == 400
            assert meta.title == "Untouched"
            assert getattr(meta, field) != value


def test_editing_a_published_dataset_keeps_the_doi_and_shows_the_next_minor_version(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Before", doi="10.1234/before").id
    assert "v1.0" in test_client.get("/doi/10.1234/before/").get_data(as_text=True)

    with patch(UPDATE_DEPOSITION) as update_deposition:
        response = test_client.post(f"/dataset/{dataset_id}/edit", data=EDIT_FORM)

    assert response.status_code == 302
    update_deposition.assert_called_once()
    page = test_client.get("/doi/10.1234/before/").get_data(as_text=True)
    assert "v1.1" in page
    assert "Edited title" in page


def test_editing_a_published_dataset_answers_502_when_the_deposition_cannot_be_updated(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Before", doi="10.1234/remote-down").id

    with patch(UPDATE_DEPOSITION, side_effect=RuntimeError("provider down")):
        response = test_client.post(f"/dataset/{dataset_id}/edit", data=EDIT_FORM, follow_redirects=False)

    assert response.status_code == 502
    body = response.get_data(as_text=True)
    assert "The deposition could not be updated; nothing was changed" in body
    assert "provider down" not in body
    with test_client.application.app_context():
        meta = DSMetaDataRepository().get_by_id(DataSetRepository().get_by_id(dataset_id).ds_meta_data_id)
        assert (meta.title, meta.version_minor) == ("Before", 0)


def test_saving_the_edit_confirms_it_on_the_list_of_datasets(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Before").id

    response = test_client.post(f"/dataset/{dataset_id}/edit", data=EDIT_FORM, follow_redirects=True)

    assert response.status_code == 200
    assert "Dataset metadata updated." in response.get_data(as_text=True)


# --------------------------------------------------------------------------
# Football upload (#18)
# --------------------------------------------------------------------------

CSV_HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante"


def _post_csv(test_client, content, filename="ida.csv"):
    return test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(content.encode("utf-8")), filename)},
        content_type="multipart/form-data",
    )


def test_temp_csv_file_can_be_uploaded_and_then_deleted(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    upload = _post_csv(test_client, f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n")
    assert upload.status_code == 200
    assert upload.get_json()["filename"] == "ida.csv"

    deleted = test_client.post("/dataset/file/delete", json={"file": "ida.csv"})
    assert deleted.status_code == 200


def test_temp_csv_file_with_errors_is_rejected_and_lists_them(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    response = _post_csv(test_client, f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n", filename="roto.csv")

    assert response.status_code == 400
    errors = response.get_json()["errors"]
    assert errors[0]["row"] == 2
    assert "message" in errors[0]


def test_upload_football_dataset_rejects_a_form_that_fails_validation(test_client):
    _signup(test_client)

    response = test_client.post("/dataset/upload", data={"dataset_type": "football", "title": ""})

    assert response.status_code == 400
    errors = response.get_json()["message"]
    for field in ("title", "competition", "country", "season", "number_of_teams", "data_source"):
        assert field in errors


def test_upload_football_dataset_rejects_a_missing_csv_file(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    response = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "football",
            "title": "LaLiga 2024-25",
            "desc": "Resultados",
            "competition": "LaLiga",
            "country": "España",
            "season": "2024-25",
            "number_of_teams": "20",
            "data_source": "openfootball",
            "results_files-0-filename": "no-existe.csv",
        },
    )

    assert response.status_code == 400
    assert "no longer exist" in response.get_json()["message"]


def _football_form(**overrides):
    data = {
        "dataset_type": "football",
        "title": "LaLiga 2024-25",
        "desc": "Resultados",
        "competition": "LaLiga",
        "country": "España",
        "season": "2024-25",
        "number_of_teams": "2",
        "data_source": "openfootball",
        "results_files-0-filename": "ida.csv",
    }
    data.update(overrides)
    return data


@pytest.mark.parametrize("field", ["title", "tags"])
def test_upload_football_dataset_rejects_a_text_longer_than_its_column(test_client, field):
    _signup(test_client)

    response = test_client.post("/dataset/upload", data=_football_form(**{field: "x" * 121}))

    assert response.status_code == 400
    assert field in response.get_json()["message"]


def test_temp_csv_file_with_a_name_longer_than_its_column_is_rejected(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    response = _post_csv(test_client, f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n", filename="a" * 117 + ".csv")

    assert response.status_code == 400
    assert "too long" in response.get_json()["message"]
    assert not (tmp_path / "uploads").exists()


def test_a_database_error_creating_a_football_dataset_does_not_reach_the_user(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    upload = _post_csv(test_client, f"{CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n")
    assert upload.status_code == 200

    def broken(*args, **kwargs):
        raise RuntimeError("(1406, \"Data too long for column 'title'\") [SQL: INSERT INTO ds_meta_data ...]")

    monkeypatch.setattr("app.features.dataset.services.FootballDataSet", broken)

    response = test_client.post("/dataset/upload", data=_football_form())

    assert response.status_code == 500
    message = response.get_json()["message"]
    assert "SQL" not in message and "INSERT" not in message and "column" not in message


def test_upload_page_offers_both_dataset_types_and_a_csv_dropzone(test_client):
    _signup(test_client)

    response = test_client.get("/dataset/upload")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'value="football"' in html
    assert 'name="dataset_type"' in html
    assert "csvDropzone" in html
    assert "acceptedFiles: '.csv,.zip'" in html
    # The publication type and DOI belong to the UVL form: a football dataset hides them.
    assert html.count("publication-field") >= 3


def test_a_new_football_dataset_shows_up_in_my_datasets_and_can_be_downloaded(test_client, monkeypatch, tmp_path):
    from app import db
    from app.features.dataset.models import FootballDataSet

    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    user_id = _signup(test_client)
    with test_client.application.app_context():
        meta = DSMetaDataRepository().create(
            title="LaLiga 2024-25 results", description="Resultados", publication_type=PublicationType.OTHER
        )
        football = FootballDataSet(
            user_id=user_id,
            ds_meta_data_id=meta.id,
            competition="LaLiga",
            country="España",
            season="2024-25",
            number_of_teams=20,
            data_source="openfootball",
        )
        db.session.add(football)
        db.session.commit()
        dataset_id = football.id
    folder = tmp_path / "uploads" / f"user_{user_id}" / f"dataset_{dataset_id}"
    folder.mkdir(parents=True)
    (folder / "ida.csv").write_text("jornada,fecha,local,visitante,goles_local,goles_visitante\n", encoding="utf-8")

    listing = test_client.get("/dataset/list")
    assert listing.status_code == 200
    assert "LaLiga 2024-25 results" in listing.get_data(as_text=True)

    download = test_client.get(f"/dataset/download/{dataset_id}")
    assert download.status_code == 200
    assert download.mimetype == "application/zip"


# ── ZIP upload (#30) ────────────────────────────────────────────────────────


def _zip_with(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in entries.items():
            archive.writestr(zipfile.ZipInfo(name), content)
    return buffer.getvalue()


_CSV_HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante"


def test_temp_zip_upload_unpacks_its_csv_files_and_each_can_be_deleted(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    archive = _zip_with(
        {
            "ida.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n",
            "vuelta.csv": f"{_CSV_HEADER}\n20,2025-01-17,Getafe,Athletic,0,2\n",
            "leeme.txt": "notas",
        }
    )

    upload = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(archive), "temporada.zip")},
        content_type="multipart/form-data",
    )

    assert upload.status_code == 200
    payload = upload.get_json()
    assert payload["filenames"] == ["ida.csv", "vuelta.csv"]
    assert payload["skipped"] == ["leeme.txt"]
    for name in payload["filenames"]:
        assert test_client.post("/dataset/file/delete", json={"file": name}).status_code == 200


def test_temp_zip_upload_reports_the_file_and_row_of_an_invalid_csv(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    archive = _zip_with({"rota.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"})

    response = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(archive), "temporada.zip")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    error = response.get_json()["errors"][0]
    assert (error["file"], error["row"]) == ("rota.csv", 2)


def test_temp_zip_upload_rejects_a_zip_slip_archive(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    archive = _zip_with({"../evil.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n"})

    response = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(archive), "temporada.zip")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert "unsafe path" in response.get_json()["message"]
    assert not (tmp_path.parent / "evil.csv").exists()


# ── Import report (#32) ─────────────────────────────────────────────────────


def test_temp_zip_upload_answers_with_a_report_of_every_file(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    archive = _zip_with({"ida.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n", "leeme.txt": "notas"})

    response = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(archive), "temporada.zip")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    assert response.get_json()["report"] == [
        {"file": "ida.csv", "status": "imported", "reason": "", "stored_as": "ida.csv"},
        {"file": "leeme.txt", "status": "skipped", "reason": "Not a CSV file: ignored"},
    ]


def test_temp_zip_upload_rejected_answers_with_the_report_and_the_reasons(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    archive = _zip_with(
        {
            "ida.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n",
            "rota.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n",
        }
    )

    response = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(archive), "temporada.zip")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    report = {item["file"]: item for item in response.get_json()["report"]}
    assert report["ida.csv"]["status"] == "not_imported"
    assert report["rota.csv"]["status"] == "rejected"
    assert report["rota.csv"]["details"][0]["row"] == 2


def test_temp_csv_upload_has_no_report(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    response = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n".encode()), "ida.csv")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    assert "report" not in response.get_json()


def test_the_dataset_page_shows_the_history_of_edits_with_old_and_new_values(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Before", doi="10.1234/history").id

    with patch(UPDATE_DEPOSITION):  # the dataset is published: the provider is simulated (#38)
        test_client.post(f"/dataset/{dataset_id}/edit", data=EDIT_FORM, follow_redirects=False)
    body = test_client.get("/doi/10.1234/history/").get_data(as_text=True)

    assert 'id="metadata-history"' in body
    assert "Olivia Owner" in body
    assert "owner@example.com" not in body
    assert "<td>title</td>" in body
    assert "<td>Before</td>" in body
    assert "<td>Edited title</td>" in body
    assert "v1.1" in body


def test_the_dataset_page_has_no_history_when_nothing_was_edited(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Untouched", doi="10.1234/untouched")

    body = test_client.get("/doi/10.1234/untouched/").get_data(as_text=True)

    assert "Untouched" in body
    assert "metadata-history" not in body


def test_the_history_escapes_what_the_owner_wrote(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Before", doi="10.1234/escape").id

    form = {**EDIT_FORM, "title": "<script>alert(1)</script>"}
    with patch(UPDATE_DEPOSITION):  # the dataset is published: the provider is simulated (#38)
        test_client.post(f"/dataset/{dataset_id}/edit", data=form, follow_redirects=False)
    body = test_client.get("/doi/10.1234/escape/").get_data(as_text=True)

    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;" in body


# ── Import from GitHub (#31) ────────────────────────────────────────────────


@pytest.fixture
def github_repository(monkeypatch):
    """GitHub without network: ``github_repository["zip"]`` is the repository the download returns."""
    from app.features.dataset import services as dataset_services

    state = {"zip": None, "error": None}

    def fake_fetch(source):
        if state["error"]:
            raise state["error"]
        return state["zip"]

    monkeypatch.setattr(dataset_services, "fetch_repository_zip", fake_fetch)
    return state


def test_github_import_unpacks_the_csv_files_of_the_repository_and_each_can_be_deleted(
    test_client, monkeypatch, tmp_path, github_repository
):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    github_repository["zip"] = _zip_with(
        {
            "espana-main/2024-25/ida.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n",
            "espana-main/README.md": "datos",
        }
    )

    response = test_client.post(
        "/dataset/file/github", json={"url": "https://github.com/openfootball/espana", "folder": "2024-25"}
    )

    assert response.status_code == 200
    assert response.get_json()["filenames"] == ["ida.csv"]
    assert response.get_json()["report"] == [
        {"file": "2024-25/ida.csv", "status": "imported", "reason": "", "stored_as": "ida.csv"}
    ]
    assert test_client.post("/dataset/file/delete", json={"file": "ida.csv"}).status_code == 200


def test_github_import_answers_with_the_status_and_message_of_a_missing_repository(
    test_client, monkeypatch, tmp_path, github_repository
):
    from app.features.dataset.github_import import GitHubImportError

    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    github_repository["error"] = GitHubImportError("The repository o/r does not exist or is private", 404)

    response = test_client.post("/dataset/file/github", json={"url": "https://github.com/o/r"})

    assert response.status_code == 404
    assert response.get_json()["message"] == "The repository o/r does not exist or is private"


def test_github_import_reports_the_file_and_row_of_an_invalid_csv(
    test_client, monkeypatch, tmp_path, github_repository
):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)
    github_repository["zip"] = _zip_with(
        {"espana-main/datos/rota.csv": f"{_CSV_HEADER}\n1,2024-08-15,Athletic,Getafe,x,1\n"}
    )

    response = test_client.post("/dataset/file/github", json={"url": "https://github.com/o/r"})

    assert response.status_code == 400
    error = response.get_json()["errors"][0]
    assert (error["file"], error["row"]) == ("datos/rota.csv", 2)
    rejected = response.get_json()["report"][0]
    assert (rejected["file"], rejected["status"]) == ("datos/rota.csv", "rejected")


@pytest.mark.parametrize("body", [None, {}, {"url": ""}, {"url": "https://evil.com/o/r"}, {"url": "no es una url"}])
def test_github_import_rejects_a_missing_or_foreign_url(test_client, monkeypatch, tmp_path, github_repository, body):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    response = test_client.post("/dataset/file/github", json=body)

    assert response.status_code == 400


def test_github_import_redirects_anonymous_visitors_to_login(test_client):
    response = test_client.post("/dataset/file/github", json={"url": "https://github.com/o/r"}, follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


# ── Dataset page: common blocks and football block (#20) ────────────────────

_LEAGUE_CSV = (
    "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
    "1,2024-08-18,Alfa,Beta,2,0\n"
    "1,2024-08-18,Gamma,Delta,1,1\n"
    "2,2024-08-25,Beta,Gamma,0,3\n"
    "2,2024-08-25,Delta,Alfa,1,2\n"
)


def _make_football_dataset(test_client, monkeypatch, tmp_path, csv_text, doi="10.1234/liga-test"):
    """A published football dataset of the signed-up user, with one results file on disk."""
    from app import db
    from app.features.dataset.models import FootballDataSet
    from app.features.hubfile.models import Hubfile
    from app.features.resultsfile.models import ResultsFile

    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    user_id = _signup(test_client)
    with test_client.application.app_context():
        meta = DSMetaDataRepository().create(
            title="Liga de prueba 2024-25",
            description="Resultados",
            publication_type=PublicationType.OTHER,
            dataset_doi=doi,
        )
        football = FootballDataSet(
            user_id=user_id,
            ds_meta_data_id=meta.id,
            competition="Liga de prueba",
            country="España",
            season="2024-25",
            number_of_teams=4,
            data_source="https://github.com/openfootball/football.json",
            results_files=[
                ResultsFile(number_of_matches=4, files=[Hubfile(name="liga.csv", checksum="c", size=len(csv_text))])
            ],
        )
        db.session.add(football)
        db.session.commit()
        dataset_id = football.id
    folder = tmp_path / "uploads" / f"user_{user_id}" / f"dataset_{dataset_id}"
    folder.mkdir(parents=True)
    (folder / "liga.csv").write_text(csv_text, encoding="utf-8")
    return dataset_id


def test_the_page_of_a_football_dataset_shows_its_standings_and_matches_by_round(test_client, monkeypatch, tmp_path):
    _make_football_dataset(test_client, monkeypatch, tmp_path, _LEAGUE_CSV)

    response = test_client.get("/doi/10.1234/liga-test/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    # The common blocks stay: title, version, DOI and the file list.
    assert "Liga de prueba 2024-25" in html
    assert "10.1234/liga-test" in html
    assert "liga.csv" in html and "Results files" in html
    # The football block: metadata, standings in order and the matches of each round.
    assert 'id="football-block"' in html
    assert "https://github.com/openfootball/football.json" in html
    standings = html[html.index('id="standings"') : html.index('id="rounds"')]
    positions = [standings.index(f'<td class="team">{team}</td>') for team in ("Alfa", "Gamma", "Delta", "Beta")]
    assert positions == sorted(positions)
    assert "<b>6</b>" in standings and "+3" in standings
    assert html.count('class="round mb-2"') == 2
    assert "Round 2" in html and "<b>0 - 3</b>" in html


def test_the_page_of_a_football_dataset_has_no_uvl_blocks(test_client, monkeypatch, tmp_path):
    _make_football_dataset(test_client, monkeypatch, tmp_path, _LEAGUE_CSV)

    html = test_client.get("/doi/10.1234/liga-test/").get_data(as_text=True)

    assert "UVL models" not in html
    assert "Syntax check" not in html and "Glencoe" not in html
    assert "Related publication" not in html


def test_the_page_of_a_uvl_dataset_has_no_football_block(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset = _make_dataset(user_id, doi="10.1234/uvl-page")
        _attach_file(dataset)

    html = test_client.get("/doi/10.1234/uvl-page/").get_data(as_text=True)

    assert "UVL models" in html and "file1.uvl" in html
    assert 'id="football-block"' not in html


def test_the_page_of_a_football_dataset_opens_when_its_results_cannot_be_read(test_client, monkeypatch, tmp_path):
    broken = "jornada,fecha,local,visitante,goles_local,goles_visitante\n1,2024-08-18,Alfa,Beta,dos,0\n"
    _make_football_dataset(test_client, monkeypatch, tmp_path, broken)

    response = test_client.get("/doi/10.1234/liga-test/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="football-error"' in html
    assert 'id="standings"' not in html


def test_the_unsynchronized_page_of_a_football_dataset_shows_the_standings(test_client, monkeypatch, tmp_path):
    dataset_id = _make_football_dataset(test_client, monkeypatch, tmp_path, _LEAGUE_CSV, doi=None)

    response = test_client.get(f"/dataset/unsynchronized/{dataset_id}/")

    assert response.status_code == 200
    assert 'id="standings"' in response.get_data(as_text=True)


# --------------------------------------------------------------------------
# Partial upload (#61): the list page tells the user why the dataset is not published
# --------------------------------------------------------------------------

PARTIAL = {
    "status": "partial",
    "code": 200,
    "message": "The dataset was saved, but it could not be published in Zenodo",
}


def test_a_partial_football_upload_is_announced_on_the_list_page(test_client, monkeypatch):
    _signup(test_client)
    monkeypatch.setattr(
        "app.features.dataset.routes.dataset_service.upload_football_dataset", lambda form, current_user: PARTIAL
    )

    response = test_client.post("/dataset/upload", data=_football_form())
    page = test_client.get("/dataset/list").get_data(as_text=True)

    assert response.status_code == 200
    assert "alert-warning" in page
    assert "could not be published in Zenodo. It is listed under your unsynchronized datasets." in page


def test_a_partial_uvl_upload_is_announced_on_the_list_page(test_client, monkeypatch):
    _signup(test_client)
    monkeypatch.setattr("app.features.dataset.routes.DataSetForm.validate_on_submit", lambda self: True)
    monkeypatch.setattr(
        "app.features.dataset.routes.dataset_service.upload_dataset", lambda form, current_user: PARTIAL
    )

    test_client.post("/dataset/upload", data={"dataset_type": "uvl"})
    page = test_client.get("/dataset/list").get_data(as_text=True)

    assert "could not be published in Zenodo. It is listed under your unsynchronized datasets." in page


def test_a_complete_upload_shows_no_warning(test_client, monkeypatch):
    _signup(test_client)
    ok = {"status": "ok", "code": 200, "message": "Everything works!"}
    monkeypatch.setattr(
        "app.features.dataset.routes.dataset_service.upload_football_dataset", lambda form, current_user: ok
    )

    test_client.post("/dataset/upload", data=_football_form())

    assert "alert-warning" not in test_client.get("/dataset/list").get_data(as_text=True)
