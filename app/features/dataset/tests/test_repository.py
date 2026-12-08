"""Repository-level tests for dataset — queries against a real database."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import FootballDataSet, PublicationType
from app.features.dataset.repositories import (
    BaseDatasetRepository,
    DataSetRepository,
    DOIMappingRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)

pytestmark = pytest.mark.repository


def _make_user(email):
    return UserRepository().create(email=email, password="secret")


def _make_dataset(user, title="Sample dataset", doi=None, created_at=None):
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
        created_at=created_at or datetime.now(timezone.utc),
    )


def test_get_synchronized_and_unsynchronized_split_on_dataset_doi(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        synced = _make_dataset(owner, title="Synced", doi="10.1234/synced")
        unsynced = _make_dataset(owner, title="Local")
        _make_dataset(other, title="Someone else", doi="10.1234/other")

        repo = DataSetRepository()
        assert [d.id for d in repo.get_synchronized(owner.id)] == [synced.id]
        assert [d.id for d in repo.get_unsynchronized(owner.id)] == [unsynced.id]


def test_get_unsynchronized_dataset_is_scoped_to_owner_and_missing_doi(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        intruder = _make_user("intruder@example.com")
        local = _make_dataset(owner, title="Local")
        synced = _make_dataset(owner, title="Synced", doi="10.1234/synced")

        repo = DataSetRepository()
        assert repo.get_unsynchronized_dataset(owner.id, local.id).id == local.id
        # A published dataset is no longer "unsynchronized"...
        assert repo.get_unsynchronized_dataset(owner.id, synced.id) is None
        # ...and another user must not reach it either.
        assert repo.get_unsynchronized_dataset(intruder.id, local.id) is None


def test_counts_split_datasets_across_every_user(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        _make_dataset(owner, title="A", doi="10.1234/a")
        _make_dataset(other, title="B", doi="10.1234/b")
        _make_dataset(owner, title="C")

        repo = DataSetRepository()
        assert repo.count_synchronized_datasets() == 2
        assert repo.count_unsynchronized_datasets() == 1
        assert repo.count_for_user(owner.id) == 2
        assert repo.count_for_user(other.id) == 1


def test_paginate_for_user_returns_newest_first_and_respects_page_size(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        base = datetime(2024, 1, 1, tzinfo=timezone.utc)
        oldest = _make_dataset(owner, title="Oldest", created_at=base)
        middle = _make_dataset(owner, title="Middle", created_at=base + timedelta(days=1))
        newest = _make_dataset(owner, title="Newest", created_at=base + timedelta(days=2))
        _make_dataset(other, title="Not mine", created_at=base + timedelta(days=3))

        page = DataSetRepository().paginate_for_user(owner.id, page=1, per_page=2)
        assert page.total == 3
        assert [d.id for d in page.items] == [newest.id, middle.id]

        second = DataSetRepository().paginate_for_user(owner.id, page=2, per_page=2)
        assert [d.id for d in second.items] == [oldest.id]


def test_latest_synchronized_caps_the_result_at_five_newest(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        synced_ids = [_make_dataset(owner, title=f"Synced {i}", doi=f"10.1234/s{i}").id for i in range(7)]
        _make_dataset(owner, title="Local")

        latest = DataSetRepository().latest_synchronized()
        assert [d.id for d in latest] == sorted(synced_ids, reverse=True)[:5]


def test_filter_by_doi_finds_metadata_or_returns_none(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published")

        repo = DSMetaDataRepository()
        found = repo.filter_by_doi("10.1234/published")
        assert found is not None
        assert found.id == dataset.ds_meta_data_id
        assert found.title == "Published"
        assert repo.filter_by_doi("10.1234/nope") is None


def test_doi_mapping_resolves_old_doi_to_the_new_row(test_app, clean_database):
    with test_app.app_context():
        repo = DOIMappingRepository()
        repo.create(dataset_doi_old="10.1234/old", dataset_doi_new="10.5678/new")

        mapping = repo.get_new_doi("10.1234/old")
        assert mapping is not None
        assert mapping.dataset_doi_new == "10.5678/new"
        assert repo.get_new_doi("10.5678/new") is None


def test_download_records_are_looked_up_by_user_dataset_and_cookie(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Downloadable")

        repo = DSDownloadRecordRepository()
        assert repo.total_dataset_downloads() == 0

        record = repo.create(
            user_id=owner.id,
            dataset_id=dataset.id,
            download_date=datetime.now(timezone.utc),
            download_cookie="cookie-a",
        )

        assert repo.find_by_user_dataset_cookie(owner.id, dataset.id, "cookie-a") is not None
        assert repo.find_by_user_dataset_cookie(owner.id, dataset.id, "cookie-b") is None
        assert repo.find_by_user_dataset_cookie(None, dataset.id, "cookie-a") is None
        assert repo.total_dataset_downloads() == 1

        repo.create(
            user_id=owner.id,
            dataset_id=dataset.id,
            download_date=datetime.now(timezone.utc),
            download_cookie="cookie-b",
        )
        assert repo.total_dataset_downloads() == 2

        # Deleting a row lowers the count even though the highest id survives.
        repo.delete(record.id)
        assert repo.total_dataset_downloads() == 1


def test_download_and_view_dates_only_cover_their_own_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        second = _make_dataset(owner, title="Second")
        when = datetime(2026, 10, 1, tzinfo=timezone.utc)

        DSDownloadRecordRepository().create(user_id=None, dataset_id=first.id, download_date=when, download_cookie="a")
        DSDownloadRecordRepository().create(user_id=None, dataset_id=second.id, download_date=when, download_cookie="a")
        DSViewRecordRepository().create(user_id=None, dataset_id=first.id, view_date=when, view_cookie="a")

        downloads = DSDownloadRecordRepository().download_dates_by_dataset(first.id)
        views = DSViewRecordRepository().view_dates_by_dataset(first.id)
        assert [(date.year, date.month) for date in downloads] == [(2026, 10)]
        assert [(date.year, date.month) for date in views] == [(2026, 10)]
        assert DSViewRecordRepository().view_dates_by_dataset(second.id) == []


def test_count_by_dataset_counts_only_that_datasets_downloads(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        second = _make_dataset(owner, title="Second")

        repo = DSDownloadRecordRepository()
        assert repo.count_by_dataset(first.id) == 0
        for cookie in ("cookie-a", "cookie-b"):
            repo.create(
                user_id=None, dataset_id=first.id, download_date=datetime.now(timezone.utc), download_cookie=cookie
            )
        repo.create(
            user_id=None, dataset_id=second.id, download_date=datetime.now(timezone.utc), download_cookie="cookie-a"
        )

        assert repo.count_by_dataset(first.id) == 2
        assert repo.count_by_dataset(second.id) == 1


def test_count_by_dataset_counts_only_that_datasets_views(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        first = _make_dataset(owner, title="First")
        second = _make_dataset(owner, title="Second")

        repo = DSViewRecordRepository()
        assert repo.count_by_dataset(first.id) == 0
        repo.create(user_id=None, dataset_id=first.id, view_date=datetime.now(timezone.utc), view_cookie="cookie-a")
        repo.create(user_id=None, dataset_id=second.id, view_date=datetime.now(timezone.utc), view_cookie="cookie-a")

        assert repo.count_by_dataset(first.id) == 1
        assert repo.count_by_dataset(second.id) == 1


def test_total_dataset_views_tracks_created_records(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Viewable")

        repo = DSViewRecordRepository()
        assert repo.total_dataset_views() == 0

        records = [
            repo.create(
                user_id=owner.id,
                dataset_id=dataset.id,
                view_date=datetime.now(timezone.utc),
                view_cookie=cookie,
            )
            for cookie in ("cookie-a", "cookie-b")
        ]

        assert repo.total_dataset_views() == 2

        # Deleting a row lowers the count even though the highest id survives.
        repo.delete(records[0].id)
        assert repo.total_dataset_views() == 1


# ── Versions (#33) ──────────────────────────────────────────────────────────


def _make_version(user, concept, major, minor=0, doi=None, football=False):
    meta = DSMetaDataRepository().create(
        title=f"LaLiga 2024-25 v{major}.{minor}",
        description="Results of LaLiga 2024-25",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
        concept_rec_id=concept,
        dataset_concept_doi=f"10.5281/zenodo.{concept}" if concept else None,
        version_major=major,
        version_minor=minor,
    )
    if not football:
        return DataSetRepository().create(user_id=user.id, ds_meta_data_id=meta.id)
    dataset = FootballDataSet(
        user_id=user.id,
        ds_meta_data_id=meta.id,
        competition="LaLiga",
        country="España",
        season="2024-25",
        number_of_teams=20,
        data_source="https://www.football-data.co.uk",
    )
    db.session.add(dataset)
    db.session.commit()
    return dataset


def test_new_dataset_metadata_is_stored_as_version_1_0(test_app, clean_database):
    with test_app.app_context():
        dataset = _make_version(_make_user("owner@example.com"), concept=None, major=1)
        db.session.expire_all()
        meta = DSMetaDataRepository().get_by_id(dataset.ds_meta_data_id)
        assert (meta.version_major, meta.version_minor, meta.concept_rec_id) == (1, 0, None)


def test_get_versions_returns_every_version_of_the_concept_oldest_first(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        v2 = _make_version(owner, concept=100, major=2, doi="10.5281/zenodo.102")
        v1 = _make_version(owner, concept=100, major=1, minor=3, doi="10.5281/zenodo.101")
        _make_version(owner, concept=200, major=1, doi="10.5281/zenodo.201")
        _make_version(owner, concept=None, major=1)

        versions = BaseDatasetRepository().get_versions(100)
        assert [d.id for d in versions] == [v1.id, v2.id]
        assert [d.get_version() for d in versions] == ["v1.3", "v2.0"]


def test_get_versions_includes_every_dataset_type(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        v1 = _make_version(owner, concept=100, major=1, football=True)
        v2 = _make_version(owner, concept=100, major=2, football=True)

        versions = BaseDatasetRepository().get_versions(100)
        assert [d.id for d in versions] == [v1.id, v2.id]
        assert all(isinstance(d, FootballDataSet) for d in versions)


def test_get_versions_without_a_concept_is_empty(test_app, clean_database):
    with test_app.app_context():
        _make_version(_make_user("owner@example.com"), concept=None, major=1)
        assert BaseDatasetRepository().get_versions(None) == []
        assert BaseDatasetRepository().get_latest_version(None) is None


def test_dataset_lists_its_versions_and_knows_which_is_the_latest(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        v1 = _make_version(owner, concept=100, major=1)
        v2 = _make_version(owner, concept=100, major=2)

        assert [d.id for d in v1.versions()] == [v1.id, v2.id]
        assert BaseDatasetRepository().get_latest_version(100).id == v2.id
        assert v2.is_latest_version()
        assert not v1.is_latest_version()


def test_a_concept_cannot_have_two_datasets_with_the_same_major_version(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        _make_version(owner, concept=100, major=2)
        with pytest.raises(IntegrityError):
            _make_version(owner, concept=100, major=2, minor=1)
        db.session.rollback()


def test_datasets_without_a_concept_can_share_the_major_version(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        _make_version(owner, concept=None, major=1)
        _make_version(owner, concept=None, major=1)
        assert DataSetRepository().count_for_user(owner.id) == 2


def test_to_dict_exposes_the_version_and_the_concept_doi(test_app, clean_database):
    with test_app.app_context(), test_app.test_request_context():
        dataset = _make_version(_make_user("owner@example.com"), concept=100, major=2, minor=1)
        data = dataset.to_dict()
        assert data["version"] == "v2.1"
        assert data["dataset_concept_doi"] == "10.5281/zenodo.100"


def _make_football(user, title="LaLiga 2024-25", doi=None):
    meta = DSMetaDataRepository().create(
        title=title,
        description="Resultados",
        publication_type=PublicationType.OTHER,
        dataset_doi=doi,
    )
    dataset = FootballDataSet(
        user_id=user.id,
        ds_meta_data_id=meta.id,
        competition="LaLiga",
        country="España",
        season="2024-25",
        number_of_teams=20,
        data_source="openfootball",
    )
    db.session.add(dataset)
    db.session.commit()
    return dataset


def test_user_listings_include_the_football_datasets(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        uvl = _make_dataset(owner, title="Uvl")
        local = _make_football(owner, title="Local football")
        synced = _make_football(owner, title="Synced football", doi="10.1234/football")
        _make_football(other, title="Theirs")

        repo = DataSetRepository()
        assert {d.id for d in repo.get_unsynchronized(owner.id)} == {uvl.id, local.id}
        assert [d.id for d in repo.get_synchronized(owner.id)] == [synced.id]
        assert isinstance(repo.get_unsynchronized_dataset(owner.id, local.id), FootballDataSet)
        assert repo.get_unsynchronized_dataset(owner.id, synced.id) is None
        assert repo.get_unsynchronized_dataset(other.id, local.id) is None


def test_counts_and_lists_include_football_datasets(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        uvl = _make_dataset(owner, title="UVL", doi="10.1234/uvl")
        football = _make_football(owner, doi="10.5072/fakenodo.1")
        local = _make_football(owner, title="Local football")

        repo = DataSetRepository()
        assert repo.count_synchronized_datasets() == 2
        assert repo.count_unsynchronized_datasets() == 1
        assert repo.count_for_user(owner.id) == 3
        assert {d.id for d in repo.latest_synchronized()} == {uvl.id, football.id}
        page = repo.paginate_for_user(owner.id, page=1, per_page=10)
        assert {d.id for d in page.items} == {uvl.id, football.id, local.id}
