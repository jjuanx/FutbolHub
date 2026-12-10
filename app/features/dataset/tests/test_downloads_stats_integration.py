"""HTTP tests for the download and visit counters and the stats endpoint (#43, #44, #57).

They go through the Flask test client, so the cookies, the counters shown to the user and the
JSON of ``/api/v1/datasets/<id>/stats`` are checked as a browser would see them.
"""

from datetime import datetime, timezone
from zipfile import ZipFile

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import DSDownloadRecord, DSViewRecord, PublicationType
from app.features.dataset.repositories import (
    AuthorRepository,
    DataSetRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.featuremodel.repositories import FeatureModelRepository, FMMetaDataRepository
from app.features.hubfile.repositories import HubfileRepository

pytestmark = pytest.mark.integration

TWO_YEARS = 60 * 60 * 24 * 365 * 2
ZERO_STATS = {"downloads": {"total": 0, "by_month": {}}, "views": {"total": 0, "by_month": {}}}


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


def _make_dataset(user_id, title="Sample dataset", doi=None, with_file=False):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
        deposition_id=7,
        tags="tag1,tag2",
    )
    dataset = DataSetRepository().create(
        user_id=user_id, ds_meta_data_id=meta.id, created_at=datetime.now(timezone.utc)
    )
    if with_file:
        # Explore only lists published datasets that have an author and at least one file.
        AuthorRepository().create(name="Alice Doe", affiliation="US", ds_meta_data_id=meta.id)
        fm_meta = FMMetaDataRepository().create(
            uvl_filename="file1.uvl",
            title="Feature model",
            description="A feature model",
            publication_type=PublicationType.SOFTWARE_DOCUMENTATION,
        )
        feature_model = FeatureModelRepository().create(data_set_id=dataset.id, fm_meta_data_id=fm_meta.id)
        HubfileRepository().create(name="file1.uvl", checksum="deadbeef", size=2048, feature_model_id=feature_model.id)
    return dataset


def _published(test_client, title="Published", doi="10.1234/published", with_file=False, email="owner@example.com"):
    """An owner (logged in on ``test_client``) with one published dataset; returns its id."""
    user_id = _signup(test_client, email=email)
    with test_client.application.app_context():
        return _make_dataset(user_id, title=title, doi=doi, with_file=with_file).id


def _new_browser(test_client):
    """Act as a different, anonymous browser: forget the session and every cookie of the counters.

    A second ``test_app.test_client()`` would share the request context that ``test_client`` keeps
    open, so the same client is reused after clearing its cookies.
    """
    for name in ("session", "remember_token", "download_cookie", "view_cookie"):
        test_client.delete_cookie(name)


def _log_in(test_client, email="owner@example.com", password="ownerpass"):
    response = test_client.post("/login", data={"email": email, "password": password}, follow_redirects=False)
    assert response.status_code in (302, 303)


def _set_cookie_headers(response):
    return response.headers.getlist("Set-Cookie")


def _counts(test_client, dataset_id):
    body = test_client.get(f"/api/v1/datasets/{dataset_id}").get_json()
    return body["downloads"], body["views"]


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    """Point the dataset uploads at an empty temporary folder, so the download builds an empty zip."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    return tmp_path


# --------------------------------------------------------------------------
# Download of a dataset
# --------------------------------------------------------------------------


def test_downloading_an_unknown_dataset_answers_404_and_records_nothing(test_client, uploads):
    _published(test_client)

    response = test_client.get("/dataset/download/999")

    assert response.status_code == 404
    with test_client.application.app_context():
        assert DSDownloadRecord.query.count() == 0


def test_the_download_is_a_zip_attachment_named_after_the_dataset(test_client, uploads):
    dataset_id = _published(test_client)
    folder = uploads / "uploads" / "user_1" / f"dataset_{dataset_id}"
    folder.mkdir(parents=True)
    (folder / "results.csv").write_text("jornada,fecha\n")

    response = test_client.get(f"/dataset/download/{dataset_id}")

    assert response.status_code == 200
    assert response.mimetype == "application/zip"
    assert f"dataset_{dataset_id}.zip" in response.headers["Content-Disposition"]
    assert response.headers["Content-Disposition"].startswith("attachment")
    response.direct_passthrough = False
    zip_path = uploads / "download.zip"
    zip_path.write_bytes(response.get_data())
    with ZipFile(zip_path) as archive:
        assert archive.namelist() == [f"dataset_{dataset_id}/results.csv"]


def test_the_first_download_sets_a_download_cookie_that_lasts_two_years(test_client, uploads):
    dataset_id = _published(test_client)
    test_client.delete_cookie("download_cookie")

    response = test_client.get(f"/dataset/download/{dataset_id}")

    cookies = [header for header in _set_cookie_headers(response) if header.startswith("download_cookie=")]
    assert len(cookies) == 1
    assert f"Max-Age={TWO_YEARS}" in cookies[0]
    with test_client.application.app_context():
        assert DSDownloadRecord.query.one().download_cookie == cookies[0].split("=", 1)[1].split(";", 1)[0]


def test_a_browser_that_already_has_the_cookie_is_not_given_another_one(test_client, uploads):
    dataset_id = _published(test_client)
    test_client.set_cookie("download_cookie", "known-browser")

    response = test_client.get(f"/dataset/download/{dataset_id}")

    assert not any(header.startswith("download_cookie=") for header in _set_cookie_headers(response))
    with test_client.application.app_context():
        assert DSDownloadRecord.query.one().download_cookie == "known-browser"


def test_downloading_again_with_the_same_cookie_does_not_add_a_download(test_client, uploads):
    dataset_id = _published(test_client)

    for _ in range(3):
        assert test_client.get(f"/dataset/download/{dataset_id}").status_code == 200

    with test_client.application.app_context():
        assert DSDownloadRecord.query.count() == 1


def test_each_browser_counts_as_one_download(test_client, uploads):
    dataset_id = _published(test_client)

    test_client.get(f"/dataset/download/{dataset_id}")
    _new_browser(test_client)
    test_client.get(f"/dataset/download/{dataset_id}")
    test_client.get(f"/dataset/download/{dataset_id}")

    with test_client.application.app_context():
        assert DSDownloadRecord.query.count() == 2


def test_an_anonymous_download_has_no_user_and_a_logged_in_one_has_theirs(test_client, uploads):
    dataset_id = _published(test_client)
    _new_browser(test_client)

    test_client.get(f"/dataset/download/{dataset_id}")
    _log_in(test_client)
    test_client.get(f"/dataset/download/{dataset_id}")

    with test_client.application.app_context():
        users = sorted(str(record.user_id) for record in DSDownloadRecord.query.all())
    assert users == ["1", "None"]


def test_downloading_one_dataset_does_not_count_for_another(test_client, uploads):
    first = _published(test_client, title="First", doi="10.1234/first")
    with test_client.application.app_context():
        second = _make_dataset(1, title="Second", doi="10.1234/second").id

    test_client.get(f"/dataset/download/{first}")

    assert _counts(test_client, first)[0] == 1
    assert _counts(test_client, second)[0] == 0


# --------------------------------------------------------------------------
# Visits to the dataset page
# --------------------------------------------------------------------------


def test_the_first_visit_sets_a_view_cookie_that_lasts_two_years(test_client):
    _published(test_client)
    test_client.delete_cookie("view_cookie")

    response = test_client.get("/doi/10.1234/published/")

    cookies = [header for header in _set_cookie_headers(response) if header.startswith("view_cookie=")]
    assert len(cookies) == 1
    assert f"Max-Age={TWO_YEARS}" in cookies[0]


def test_a_visitor_keeps_the_cookie_they_bring_and_is_counted_once(test_client):
    dataset_id = _published(test_client)
    test_client.set_cookie("view_cookie", "known-visitor")

    for _ in range(3):
        response = test_client.get("/doi/10.1234/published/")
        assert "view_cookie=known-visitor" in " ".join(_set_cookie_headers(response))

    with test_client.application.app_context():
        record = DSViewRecord.query.one()
        assert (record.dataset_id, record.view_cookie) == (dataset_id, "known-visitor")


def test_each_browser_counts_as_one_visit(test_client):
    dataset_id = _published(test_client)

    test_client.get("/doi/10.1234/published/")
    _new_browser(test_client)
    test_client.get("/doi/10.1234/published/")

    assert _counts(test_client, dataset_id)[1] == 2


def test_an_anonymous_visit_has_no_user_and_a_logged_in_one_has_theirs(test_client):
    _published(test_client)
    _new_browser(test_client)

    test_client.get("/doi/10.1234/published/")
    _log_in(test_client)
    test_client.get("/doi/10.1234/published/")

    with test_client.application.app_context():
        users = sorted(str(record.user_id) for record in DSViewRecord.query.all())
    assert users == ["1", "None"]


def test_visiting_an_unknown_doi_answers_404_and_records_nothing(test_client):
    _published(test_client)

    assert test_client.get("/doi/10.1234/unknown/").status_code == 404

    with test_client.application.app_context():
        assert DSViewRecord.query.count() == 0


def test_a_superseded_doi_redirects_without_counting_and_the_new_page_counts_once(test_client):
    from app.features.dataset.repositories import DOIMappingRepository

    dataset_id = _published(test_client, doi="10.5678/new")
    with test_client.application.app_context():
        DOIMappingRepository().create(dataset_doi_old="10.1234/old", dataset_doi_new="10.5678/new")

    redirect = test_client.get("/doi/10.1234/old/", follow_redirects=False)
    with test_client.application.app_context():
        assert DSViewRecord.query.count() == 0

    assert redirect.status_code == 302
    test_client.get(redirect.headers["Location"])
    assert _counts(test_client, dataset_id)[1] == 1


def test_the_owners_draft_page_does_not_count_as_a_visit(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        draft_id = _make_dataset(user_id, title="Draft").id

    assert test_client.get(f"/dataset/unsynchronized/{draft_id}/").status_code == 200

    with test_client.application.app_context():
        assert DSViewRecord.query.count() == 0


# --------------------------------------------------------------------------
# Where the counters are shown
# --------------------------------------------------------------------------


def test_the_dataset_page_shows_its_downloads_and_visits(test_client, uploads):
    dataset_id = _published(test_client)
    test_client.get(f"/dataset/download/{dataset_id}")
    _new_browser(test_client)
    test_client.get(f"/dataset/download/{dataset_id}")
    test_client.get("/doi/10.1234/published/")

    body = test_client.get("/doi/10.1234/published/").get_data(as_text=True)

    assert "2 downloads" in body
    assert "1 views" in body


def test_the_first_visitor_of_a_new_dataset_sees_no_downloads_and_their_own_visit(test_client):
    _published(test_client)
    _new_browser(test_client)

    # The visit is stored before the page is rendered, so the first visitor already counts.
    body = test_client.get("/doi/10.1234/published/").get_data(as_text=True)

    assert "0 downloads" in body
    assert "1 views" in body


def test_the_explore_json_carries_the_counters_of_each_dataset(test_client, uploads):
    dataset_id = _published(test_client, with_file=True)
    test_client.get(f"/dataset/download/{dataset_id}")
    test_client.get("/doi/10.1234/published/")
    _new_browser(test_client)
    test_client.get("/doi/10.1234/published/")

    searched = test_client.post("/explore", json={}).get_json()
    listed = test_client.get("/explore?format=json").get_json()

    for results in (searched, listed):
        assert [(item["id"], item["downloads"], item["views"]) for item in results] == [(dataset_id, 1, 2)]


def test_the_landing_page_totals_follow_the_unique_downloads_and_visits(test_client, uploads):
    dataset_id = _published(test_client)
    for _ in range(2):
        test_client.get(f"/dataset/download/{dataset_id}")
        test_client.get("/doi/10.1234/published/")
    _new_browser(test_client)
    test_client.get(f"/dataset/download/{dataset_id}")

    body = test_client.get("/").get_data(as_text=True)

    assert "2 datasets downloaded" in body
    assert "1 datasets viewed" in body


# --------------------------------------------------------------------------
# GET /api/v1/datasets/<id>/stats
# --------------------------------------------------------------------------


def test_the_stats_of_a_dataset_without_activity_are_zero(test_client):
    dataset_id = _published(test_client)

    response = test_client.get(f"/api/v1/datasets/{dataset_id}/stats")

    assert response.status_code == 200
    assert response.get_json() == ZERO_STATS


def test_the_stats_are_public_and_need_no_login(test_client):
    dataset_id = _published(test_client)
    _new_browser(test_client)

    response = test_client.get(f"/api/v1/datasets/{dataset_id}/stats")

    assert response.status_code == 200
    assert response.mimetype == "application/json"


def test_the_stats_of_an_unknown_dataset_answer_404_with_a_json_message(test_client):
    _published(test_client)

    for dataset_id in (0, 999):
        response = test_client.get(f"/api/v1/datasets/{dataset_id}/stats")
        assert response.status_code == 404
        assert response.get_json() == {"message": "DataSet not found"}


@pytest.mark.parametrize("dataset_id", ["abc", "-1", "1.5"])
def test_the_stats_of_an_id_that_is_not_a_natural_number_do_not_match_the_route(test_client, dataset_id):
    _published(test_client)

    assert test_client.get(f"/api/v1/datasets/{dataset_id}/stats").status_code == 404


def test_the_stats_endpoint_only_accepts_get(test_client):
    dataset_id = _published(test_client)

    for method in ("post", "put", "delete"):
        assert getattr(test_client, method)(f"/api/v1/datasets/{dataset_id}/stats").status_code == 405


def test_the_stats_only_cover_the_requested_dataset(test_client):
    mine = _published(test_client, title="Mine", doi="10.1234/mine")
    with test_client.application.app_context():
        other = _make_dataset(1, title="Other", doi="10.1234/other").id
        when = datetime(2026, 10, 5, tzinfo=timezone.utc)
        DSDownloadRecordRepository().create(user_id=None, dataset_id=other, download_date=when, download_cookie="a")
        DSViewRecordRepository().create(user_id=None, dataset_id=other, view_date=when, view_cookie="a")

    assert test_client.get(f"/api/v1/datasets/{mine}/stats").get_json() == ZERO_STATS
    assert test_client.get(f"/api/v1/datasets/{other}/stats").get_json() == {
        "downloads": {"total": 1, "by_month": {"2026-10": 1}},
        "views": {"total": 1, "by_month": {"2026-10": 1}},
    }


def test_the_stats_split_a_year_boundary_and_list_the_months_in_order(test_client):
    dataset_id = _published(test_client)
    with test_client.application.app_context():
        for when, cookie in (
            (datetime(2026, 1, 1, 0, 0, 0), "c-3"),
            (datetime(2025, 12, 31, 23, 59, 59), "c-2"),
            (datetime(2025, 3, 10), "c-1"),
            (datetime(2026, 1, 31, 23, 59, 59), "c-4"),
        ):
            DSDownloadRecordRepository().create(
                user_id=None, dataset_id=dataset_id, download_date=when, download_cookie=cookie
            )

    stats = test_client.get(f"/api/v1/datasets/{dataset_id}/stats").get_json()

    assert stats["downloads"]["total"] == 4
    assert list(stats["downloads"]["by_month"].items()) == [("2025-03", 1), ("2025-12", 1), ("2026-01", 2)]
    assert stats["views"] == {"total": 0, "by_month": {}}


def test_the_stats_reflect_a_real_download_and_visit_in_the_current_month(test_client, uploads):
    dataset_id = _published(test_client)
    this_month = datetime.now(timezone.utc).strftime("%Y-%m")

    test_client.get(f"/dataset/download/{dataset_id}")
    test_client.get(f"/dataset/download/{dataset_id}")
    test_client.get("/doi/10.1234/published/")
    _new_browser(test_client)
    test_client.get("/doi/10.1234/published/")

    assert test_client.get(f"/api/v1/datasets/{dataset_id}/stats").get_json() == {
        "downloads": {"total": 1, "by_month": {this_month: 1}},
        "views": {"total": 2, "by_month": {this_month: 2}},
    }


def test_the_stats_totals_equal_the_counters_of_the_dataset_api(test_client, uploads):
    dataset_id = _published(test_client)
    test_client.get(f"/dataset/download/{dataset_id}")
    _new_browser(test_client)
    test_client.get(f"/dataset/download/{dataset_id}")
    test_client.get("/doi/10.1234/published/")

    stats = test_client.get(f"/api/v1/datasets/{dataset_id}/stats").get_json()
    downloads, views = _counts(test_client, dataset_id)

    assert (stats["downloads"]["total"], stats["views"]["total"]) == (downloads, views) == (2, 1)
