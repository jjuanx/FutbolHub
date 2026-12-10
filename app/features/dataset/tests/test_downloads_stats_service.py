"""Service tests for the download and visit counters and the monthly statistics (#43, #44, #57).

They complement the basic cases of ``test_service.py`` with a real database: anonymous visitors,
the cookie rules, isolation between datasets and the month and year boundaries.
"""

import uuid
from datetime import datetime, timezone

import pytest
from flask_login import login_user
from flask_login.mixins import AnonymousUserMixin

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import DSDownloadRecord, DSViewRecord, PublicationType
from app.features.dataset.repositories import (
    DataSetRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.dataset.services import (
    DataSetService,
    DSDownloadRecordService,
    DSStatsService,
    DSViewRecordService,
)

pytestmark = pytest.mark.service


def _make_user(email):
    return UserRepository().create(email=email, password="secret")


def _make_dataset(user, title="Sample dataset"):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=f"10.1234/{title.replace(' ', '-').lower()}",
    )
    return DataSetRepository().create(user_id=user.id, ds_meta_data_id=meta.id, created_at=datetime.now(timezone.utc))


def _download(dataset_id, when, cookie, user_id=None):
    DSDownloadRecordRepository().create(
        user_id=user_id, dataset_id=dataset_id, download_date=when, download_cookie=cookie
    )


def _view(dataset_id, when, cookie, user_id=None):
    DSViewRecordRepository().create(user_id=user_id, dataset_id=dataset_id, view_date=when, view_cookie=cookie)


# --------------------------------------------------------------------------
# record_download
# --------------------------------------------------------------------------


def test_an_anonymous_download_is_stored_without_a_user(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_dataset(_make_user("owner@example.com"))

        DSDownloadRecordService().record_download(AnonymousUserMixin(), dataset.id, "cookie-a")

        record = DSDownloadRecord.query.one()
        assert (record.user_id, record.dataset_id, record.download_cookie) == (None, dataset.id, "cookie-a")


def test_an_anonymous_visitor_is_counted_once_per_cookie(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_dataset(_make_user("owner@example.com"))
        service = DSDownloadRecordService()

        service.record_download(AnonymousUserMixin(), dataset.id, "cookie-a")
        service.record_download(AnonymousUserMixin(), dataset.id, "cookie-a")
        assert dataset.get_downloads_count() == 1

        service.record_download(AnonymousUserMixin(), dataset.id, "cookie-b")
        assert dataset.get_downloads_count() == 2


def test_the_same_cookie_is_a_new_download_for_each_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        second = _make_dataset(owner, title="Second")
        service = DSDownloadRecordService()

        service.record_download(owner, first.id, "cookie-a")
        service.record_download(owner, second.id, "cookie-a")

        assert (first.get_downloads_count(), second.get_downloads_count()) == (1, 1)


def test_two_users_sharing_a_cookie_are_two_downloads_and_an_anonymous_one_is_a_third(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        dataset = _make_dataset(owner)
        service = DSDownloadRecordService()

        service.record_download(owner, dataset.id, "shared-cookie")
        service.record_download(other, dataset.id, "shared-cookie")
        service.record_download(AnonymousUserMixin(), dataset.id, "shared-cookie")

        assert dataset.get_downloads_count() == 3
        user_ids = sorted(str(record.user_id) for record in DSDownloadRecord.query.all())
        assert user_ids == sorted([str(owner.id), str(other.id), "None"])


def test_a_recorded_download_carries_the_date_of_the_moment(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)
        before = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

        DSDownloadRecordService().record_download(owner, dataset.id, "cookie-a")

        stored = DSDownloadRecord.query.one().download_date
        assert before <= stored <= datetime.now(timezone.utc).replace(tzinfo=None)


# --------------------------------------------------------------------------
# create_cookie (visits)
# --------------------------------------------------------------------------


def test_a_visitor_without_cookie_gets_a_new_uuid_and_one_view(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_dataset(_make_user("owner@example.com"))
        service = DSViewRecordService()

        with test_app.test_request_context("/"):
            cookie = service.create_cookie(dataset)

        assert str(uuid.UUID(cookie)) == cookie
        record = DSViewRecord.query.one()
        assert (record.dataset_id, record.view_cookie, record.user_id) == (dataset.id, cookie, None)


def test_two_visitors_without_cookie_get_different_cookies_and_two_views(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_dataset(_make_user("owner@example.com"))
        service = DSViewRecordService()

        with test_app.test_request_context("/"):
            first = service.create_cookie(dataset)
        with test_app.test_request_context("/"):
            second = service.create_cookie(dataset)

        assert first != second
        assert dataset.get_views_count() == 2


def test_the_cookie_of_a_returning_visitor_is_kept_and_counted_once(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_dataset(_make_user("owner@example.com"))
        service = DSViewRecordService()
        with test_app.test_request_context("/"):
            cookie = service.create_cookie(dataset)

        for _ in range(3):
            with test_app.test_request_context("/", headers={"Cookie": f"view_cookie={cookie}"}):
                assert service.create_cookie(dataset) == cookie

        assert dataset.get_views_count() == 1


def test_the_same_cookie_is_a_new_view_for_each_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        second = _make_dataset(owner, title="Second")
        service = DSViewRecordService()

        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=abc"}):
            service.create_cookie(first)
            service.create_cookie(second)

        assert (first.get_views_count(), second.get_views_count()) == (1, 1)


def test_a_logged_in_visit_is_attributed_to_the_user_and_is_not_the_anonymous_one(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)
        service = DSViewRecordService()

        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=abc"}):
            service.create_cookie(dataset)
        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=abc"}):
            login_user(owner)
            service.create_cookie(dataset)
            service.create_cookie(dataset)

        assert sorted(str(record.user_id) for record in DSViewRecord.query.all()) == sorted([str(owner.id), "None"])


def test_the_view_record_is_found_only_for_its_dataset_cookie_and_user(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        second = _make_dataset(owner, title="Second")
        service = DSViewRecordService()

        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=abc"}):
            service.create_cookie(first)

            assert service.the_record_exists(first, "abc") is not None
            assert service.the_record_exists(first, "other-cookie") is None
            assert service.the_record_exists(second, "abc") is None


# --------------------------------------------------------------------------
# Totals of the whole hub
# --------------------------------------------------------------------------


def test_the_hub_totals_are_zero_without_activity(test_app, clean_database):
    with test_app.app_context():
        service = DataSetService()

        assert (service.total_dataset_downloads(), service.total_dataset_views()) == (0, 0)


def test_the_hub_totals_add_up_the_unique_records_of_every_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        second = _make_dataset(owner, title="Second")
        downloads = DSDownloadRecordService()

        downloads.record_download(owner, first.id, "cookie-a")
        downloads.record_download(owner, first.id, "cookie-a")
        downloads.record_download(owner, second.id, "cookie-a")
        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=abc"}):
            DSViewRecordService().create_cookie(first)
            DSViewRecordService().create_cookie(first)

        service = DataSetService()
        assert service.total_dataset_downloads() == 2
        assert service.total_dataset_views() == 1


# --------------------------------------------------------------------------
# DSStatsService
# --------------------------------------------------------------------------


def test_the_stats_of_a_dataset_without_activity_are_zero(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_dataset(_make_user("owner@example.com"))

        assert DSStatsService().get_stats(dataset.id) == {
            "downloads": {"total": 0, "by_month": {}},
            "views": {"total": 0, "by_month": {}},
        }


def test_the_stats_only_count_the_records_of_the_requested_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        mine = _make_dataset(owner, title="Mine")
        other = _make_dataset(owner, title="Other")
        when = datetime(2026, 10, 5, tzinfo=timezone.utc)
        _download(mine.id, when, "cookie-a")
        _download(other.id, when, "cookie-a")
        _download(other.id, when, "cookie-b")
        _view(other.id, when, "cookie-a")

        assert DSStatsService().get_stats(mine.id) == {
            "downloads": {"total": 1, "by_month": {"2026-10": 1}},
            "views": {"total": 0, "by_month": {}},
        }


def test_the_stats_separate_the_last_moment_of_a_year_from_the_first_of_the_next(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_dataset(_make_user("owner@example.com"))
        _download(dataset.id, datetime(2025, 12, 31, 23, 59, 59), "cookie-a")
        _download(dataset.id, datetime(2026, 1, 1, 0, 0, 0), "cookie-b")
        _view(dataset.id, datetime(2025, 12, 31, 23, 59, 59), "cookie-a")

        stats = DSStatsService().get_stats(dataset.id)

        assert stats["downloads"] == {"total": 2, "by_month": {"2025-12": 1, "2026-01": 1}}
        assert stats["views"] == {"total": 1, "by_month": {"2025-12": 1}}


def test_the_stats_total_matches_the_counters_of_the_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner)
        downloads = DSDownloadRecordService()
        for cookie in ("cookie-a", "cookie-a", "cookie-b", "cookie-c"):
            downloads.record_download(owner, dataset.id, cookie)
        for cookie in ("view-a", "view-a", "view-b"):
            with test_app.test_request_context("/", headers={"Cookie": f"view_cookie={cookie}"}):
                DSViewRecordService().create_cookie(dataset)

        stats = DSStatsService().get_stats(dataset.id)

        assert stats["downloads"]["total"] == dataset.get_downloads_count() == 3
        assert stats["views"]["total"] == dataset.get_views_count() == 2


def test_the_stats_of_an_unknown_dataset_are_empty(test_app, clean_database):
    with test_app.app_context():
        assert DSStatsService().get_stats(999) == {
            "downloads": {"total": 0, "by_month": {}},
            "views": {"total": 0, "by_month": {}},
        }
