"""Rankings against MariaDB, with a fixed clock and activity on either side of each boundary."""

from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import (
    Author,
    DataSet,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
    FootballDataSet,
    PublicationType,
)
from app.features.dataset.trending import TrendingService

pytestmark = pytest.mark.service
NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)


@pytest.fixture
def catalog(test_app, clean_database):
    with test_app.app_context():
        owner = UserRepository().create(email="ranking@example.com", password="testpass")

        def create(title, *, doi="published", football=False):
            metadata = DSMetaData(
                title=title,
                description=f"Description of {title}",
                publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
                dataset_doi=f"10.1234/{title}" if doi == "published" else doi,
            )
            fields = {"user_id": owner.id, "ds_meta_data": metadata}
            if football:
                dataset = FootballDataSet(
                    **fields,
                    competition="LaLiga",
                    country="Spain",
                    season="2026/27",
                    number_of_teams=20,
                    data_source="Example source",
                )
            else:
                dataset = DataSet(**fields)
            db.session.add(dataset)
            db.session.commit()
            return dataset

        yield create


def activity(dataset, metric, dates):
    record_type, date_field, cookie_field = {
        "downloads": (DSDownloadRecord, "download_date", "download_cookie"),
        "views": (DSViewRecord, "view_date", "view_cookie"),
    }[metric]
    for index, when in enumerate(dates):
        db.session.add(
            record_type(
                dataset_id=dataset.id,
                user_id=None,
                **{date_field: when, cookie_field: f"{dataset.id}-{metric}-{index}"},
            )
        )
    db.session.commit()


@pytest.mark.parametrize(
    "metric,period,expected",
    [
        ("downloads", "week", [("A", 2, 1), ("B", 1, 3)]),
        ("views", "week", [("B", 1, 3), ("A", 2, 1)]),
        ("downloads", "month", [("C", 3, 4), ("A", 2, 1), ("B", 1, 3)]),
        ("views", "month", [("C", 3, 4), ("B", 1, 3), ("A", 2, 1)]),
    ],
)
def test_ranking_uses_the_selected_metric_and_period_without_multiplying_rows(catalog, metric, period, expected):
    for title, downloads, views, days_ago in [("A", 2, 1, 2), ("B", 1, 3, 2), ("C", 3, 4, 10)]:
        dataset = catalog(title)
        activity(dataset, "downloads", [NOW - timedelta(days=days_ago)] * downloads)
        activity(dataset, "views", [NOW - timedelta(days=days_ago)] * views)
    catalog("Inactive")

    result = TrendingService().rank(metric=metric, period=period, now=NOW)
    assert [(item.dataset.ds_meta_data.title, item.downloads, item.views) for item in result] == expected


@pytest.mark.parametrize("metric", ["downloads", "views"])
@pytest.mark.parametrize("period,days", [("week", 7), ("month", 30)])
def test_inclusive_utc_boundaries_exclude_older_and_future_activity(catalog, metric, period, days):
    dataset = catalog("Boundary")
    cutoff = NOW - timedelta(days=days)
    activity(dataset, metric, [cutoff - timedelta(seconds=1), cutoff, NOW, NOW + timedelta(seconds=1)])

    result = TrendingService().rank(metric=metric, period=period, now=NOW)
    assert len(result) == 1
    assert getattr(result[0], metric) == 2
    assert getattr(result[0], "views" if metric == "downloads" else "downloads") == 0


@pytest.mark.parametrize("metric", ["downloads", "views"])
def test_drafts_and_empty_dois_never_enter_a_public_ranking(catalog, metric):
    published = catalog("Published")
    for dataset, count in [(published, 1), (catalog("Draft", doi=None), 3), (catalog("Empty", doi=""), 4)]:
        activity(dataset, metric, [NOW] * count)
    assert [item.dataset.id for item in TrendingService().rank(metric=metric, now=NOW)] == [published.id]


@pytest.mark.parametrize("metric", ["downloads", "views"])
def test_limit_and_ties_are_deterministic_for_both_dataset_types(catalog, metric):
    first = catalog("First", football=True)
    second = catalog("Second")
    third = catalog("Third")
    for dataset in (third, second, first):
        activity(dataset, metric, [NOW])

    result = TrendingService().rank(metric=metric, limit=2, now=NOW)
    assert [item.dataset.id for item in result] == [first.id, second.id]
    assert isinstance(result[0].dataset, FootballDataSet)
    assert isinstance(result[1].dataset, DataSet)


def test_empty_activity_or_no_activity_for_the_selected_metric_returns_an_empty_ranking(catalog):
    service = TrendingService()
    assert service.rank(now=NOW) == []
    dataset = catalog("Only visits")
    activity(dataset, "views", [NOW])
    assert service.rank(metric="downloads", now=NOW) == []


@pytest.mark.parametrize("now", [NOW.replace(tzinfo=None), NOW.astimezone(timezone(timedelta(hours=2)))])
def test_naive_and_offset_clocks_use_the_same_utc_window(catalog, now):
    dataset = catalog("UTC")
    activity(dataset, "downloads", [NOW - timedelta(days=7), NOW - timedelta(days=7, seconds=1)])
    assert TrendingService().rank(now=now)[0].downloads == 1


def test_published_metadata_and_authors_are_available_without_per_dataset_queries(catalog):
    dataset = catalog("With author")
    db.session.add(Author(name="Primary author", ds_meta_data_id=dataset.ds_meta_data_id))
    db.session.commit()
    activity(dataset, "downloads", [NOW])
    db.session.remove()

    result = TrendingService().rank(now=NOW)
    # Detaching the result proves the homepage can read its title and authors without lazy SQL.
    db.session.expunge_all()
    assert result[0].dataset.ds_meta_data.title == "With author"
    assert result[0].dataset.ds_meta_data.authors[0].name == "Primary author"


def test_default_clock_and_limit_are_usable_by_the_homepage(catalog):
    current = datetime.now(timezone.utc) - timedelta(seconds=1)
    datasets = [catalog(f"Dataset {index}") for index in range(6)]
    for dataset in datasets:
        activity(dataset, "downloads", [current])
    assert [item.dataset.id for item in TrendingService().rank()] == [dataset.id for dataset in datasets[:5]]
