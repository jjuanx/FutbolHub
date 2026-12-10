"""Unit tests for the download and visit counters and the monthly statistics (#43, #44, #57).

Pure logic: no Flask app and no database. The repositories are replaced by stubs, so only the
rules of the services are exercised: one record per (user or anonymous, dataset, cookie) and the
grouping of the dates by month.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.features.dataset.models import DSDownloadRecord, DSViewRecord
from app.features.dataset.services import DSDownloadRecordService, DSStatsService, summarise_by_month

pytestmark = pytest.mark.unit


class StubRepository:
    """Keeps the rows in memory and answers like ``DSDownloadRecordRepository``."""

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.created = []

    def find_by_user_dataset_cookie(self, user_id, dataset_id, cookie):
        for row in self.rows:
            if (row["user_id"], row["dataset_id"], row["download_cookie"]) == (user_id, dataset_id, cookie):
                return row
        return None

    def create(self, **kwargs):
        self.rows.append(kwargs)
        self.created.append(kwargs)
        return kwargs


def _service(rows=()):
    service = DSDownloadRecordService()
    service.repository = StubRepository(rows)
    return service


ANONYMOUS = SimpleNamespace(id=None, is_authenticated=False)
OLIVIA = SimpleNamespace(id=7, is_authenticated=True)
PABLO = SimpleNamespace(id=8, is_authenticated=True)


# --------------------------------------------------------------------------
# DSDownloadRecord and DSViewRecord
# --------------------------------------------------------------------------


def test_download_record_repr_shows_the_dataset_and_the_cookie():
    record = DSDownloadRecord(id=3, dataset_id=12, download_cookie="cookie-a")

    text = repr(record)

    assert "id=3" in text
    assert "dataset_id=12" in text
    assert "cookie=cookie-a" in text


def test_view_record_repr_shows_the_dataset_and_the_cookie():
    record = DSViewRecord(id=4, dataset_id=12, view_cookie="cookie-v")

    text = repr(record)

    assert "id=4" in text
    assert "dataset_id=12" in text
    assert "cookie=cookie-v" in text


# --------------------------------------------------------------------------
# record_download: one record per user (or anonymous), dataset and cookie
# --------------------------------------------------------------------------


def test_record_download_of_an_anonymous_visitor_has_no_user():
    service = _service()

    service.record_download(ANONYMOUS, 1, "cookie-a")

    assert [row["user_id"] for row in service.repository.created] == [None]


def test_record_download_of_a_logged_in_user_stores_their_id():
    service = _service()

    service.record_download(OLIVIA, 1, "cookie-a")

    assert [row["user_id"] for row in service.repository.created] == [7]


def test_record_download_keeps_the_dataset_and_the_cookie():
    service = _service()

    service.record_download(OLIVIA, 5, "cookie-a")

    row = service.repository.created[0]
    assert (row["dataset_id"], row["download_cookie"]) == (5, "cookie-a")


def test_record_download_dates_the_download_in_utc_at_the_time_of_the_call():
    service = _service()
    before = datetime.now(timezone.utc)

    service.record_download(OLIVIA, 1, "cookie-a")

    when = service.repository.created[0]["download_date"]
    assert when.tzinfo is not None
    assert when.utcoffset() == timedelta(0)
    assert before <= when <= datetime.now(timezone.utc)


def test_record_download_does_not_repeat_the_same_user_dataset_and_cookie():
    service = _service()

    service.record_download(OLIVIA, 1, "cookie-a")
    service.record_download(OLIVIA, 1, "cookie-a")
    service.record_download(OLIVIA, 1, "cookie-a")

    assert len(service.repository.created) == 1


def test_record_download_does_not_repeat_an_anonymous_visitor_either():
    service = _service()

    service.record_download(ANONYMOUS, 1, "cookie-a")
    service.record_download(ANONYMOUS, 1, "cookie-a")

    assert len(service.repository.created) == 1


@pytest.mark.parametrize(
    "first, second",
    [
        pytest.param((OLIVIA, 1, "cookie-a"), (OLIVIA, 1, "cookie-b"), id="other-cookie"),
        pytest.param((OLIVIA, 1, "cookie-a"), (OLIVIA, 2, "cookie-a"), id="other-dataset"),
        pytest.param((OLIVIA, 1, "cookie-a"), (PABLO, 1, "cookie-a"), id="other-user"),
        pytest.param((OLIVIA, 1, "cookie-a"), (ANONYMOUS, 1, "cookie-a"), id="same-cookie-but-anonymous"),
        pytest.param((ANONYMOUS, 1, "cookie-a"), (ANONYMOUS, 1, "cookie-b"), id="anonymous-other-cookie"),
    ],
)
def test_record_download_counts_a_different_user_dataset_or_cookie_as_a_new_download(first, second):
    service = _service()

    service.record_download(*first)
    service.record_download(*second)

    assert len(service.repository.created) == 2


# --------------------------------------------------------------------------
# summarise_by_month: boundaries between months and years
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "when, month",
    [
        (datetime(2026, 1, 1, 0, 0, 0), "2026-01"),
        (datetime(2026, 1, 31, 23, 59, 59), "2026-01"),
        (datetime(2026, 2, 1, 0, 0, 0), "2026-02"),
        (datetime(2028, 2, 29, 12), "2028-02"),
        (datetime(2026, 9, 5), "2026-09"),
        (datetime(2026, 12, 31, 23, 59, 59), "2026-12"),
    ],
)
def test_summarise_by_month_labels_each_date_with_its_year_and_zero_padded_month(when, month):
    assert summarise_by_month([when]) == {"total": 1, "by_month": {month: 1}}


def test_summarise_by_month_splits_the_last_second_of_a_year_from_the_first_of_the_next():
    dates = [datetime(2026, 1, 1, 0, 0, 0), datetime(2025, 12, 31, 23, 59, 59)]

    assert summarise_by_month(dates) == {"total": 2, "by_month": {"2025-12": 1, "2026-01": 1}}


def test_summarise_by_month_keeps_the_same_month_of_different_years_apart():
    dates = [datetime(2026, 3, 10), datetime(2025, 3, 10), datetime(2026, 3, 11)]

    assert summarise_by_month(dates) == {"total": 3, "by_month": {"2025-03": 1, "2026-03": 2}}


def test_summarise_by_month_orders_the_months_chronologically_whatever_the_input_order():
    dates = [datetime(2026, 10, 1), datetime(2025, 11, 1), datetime(2026, 2, 1), datetime(2025, 12, 1)]

    result = summarise_by_month(dates)

    assert list(result["by_month"]) == ["2025-11", "2025-12", "2026-02", "2026-10"]


def test_summarise_by_month_counts_every_record_even_on_the_same_instant():
    when = datetime(2026, 5, 5, 10)

    assert summarise_by_month([when, when, when]) == {"total": 3, "by_month": {"2026-05": 3}}


def test_summarise_by_month_total_is_the_sum_of_the_months():
    dates = [datetime(2026, month, day) for month in (1, 6, 11) for day in (1, 15, 28)]

    result = summarise_by_month(dates)

    assert result["total"] == sum(result["by_month"].values()) == 9


# --------------------------------------------------------------------------
# DSStatsService: combines downloads and views of one dataset
# --------------------------------------------------------------------------


def _stats_service(download_dates, view_dates):
    asked = []

    def dates(source):
        def lookup(dataset_id):
            asked.append(dataset_id)
            return source

        return lookup

    service = DSStatsService()
    service.download_repository = SimpleNamespace(download_dates_by_dataset=dates(download_dates))
    service.view_repository = SimpleNamespace(view_dates_by_dataset=dates(view_dates))
    return service, asked


def test_stats_service_reports_downloads_and_views_apart():
    service, _ = _stats_service([datetime(2026, 9, 2), datetime(2026, 10, 5)], [datetime(2026, 10, 9)])

    assert service.get_stats(3) == {
        "downloads": {"total": 2, "by_month": {"2026-09": 1, "2026-10": 1}},
        "views": {"total": 1, "by_month": {"2026-10": 1}},
    }


def test_stats_service_of_a_dataset_without_activity_is_all_zeros():
    service, _ = _stats_service([], [])

    assert service.get_stats(3) == {
        "downloads": {"total": 0, "by_month": {}},
        "views": {"total": 0, "by_month": {}},
    }


def test_stats_service_may_have_visits_and_no_downloads():
    service, _ = _stats_service([], [datetime(2026, 1, 1)])

    stats = service.get_stats(3)

    assert stats["downloads"] == {"total": 0, "by_month": {}}
    assert stats["views"] == {"total": 1, "by_month": {"2026-01": 1}}


def test_stats_service_asks_both_repositories_for_the_requested_dataset_only():
    service, asked = _stats_service([], [])

    service.get_stats(42)

    assert asked == [42, 42]
