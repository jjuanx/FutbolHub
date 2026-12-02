"""Service-level tests for explore — ExploreService orchestration with a real DB."""

from datetime import datetime

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import (
    Author,
    DataSet,
    DSMetaData,
    DSMetrics,
    FootballDataSet,
    PublicationType,
)
from app.features.explore.services import ExploreService
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

pytestmark = pytest.mark.service


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def _make_dataset(title, description, author_name, tags, created_at, publication_type):
    ds_meta_data = DSMetaData(
        title=title,
        description=description,
        publication_type=publication_type,
        dataset_doi="10.1234/default",
        tags=tags,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(Author(name=author_name, affiliation="Some University", ds_meta_data_id=ds_meta_data.id))
    dataset = DataSet(user_id=_owner().id, ds_meta_data_id=ds_meta_data.id, created_at=created_at)
    fm_meta_data = FMMetaData(
        uvl_filename=f"{title.lower().replace(' ', '_')}.uvl",
        title=title,
        description=description,
        publication_type=publication_type,
        tags=tags,
    )
    db.session.add_all([dataset, fm_meta_data])
    db.session.flush()
    db.session.add(FeatureModel(data_set_id=dataset.id, fm_meta_data_id=fm_meta_data.id))
    db.session.commit()
    return dataset


def _seed_corpus():
    _make_dataset(
        "Smart Home",
        "home automation product line",
        "Alice Doe",
        "iot,home",
        datetime(2024, 1, 1),
        PublicationType.JOURNAL_ARTICLE,
    )
    _make_dataset(
        "Car Configurator",
        "vehicle variability",
        "Bob Roe",
        "automotive",
        datetime(2024, 2, 1),
        PublicationType.BOOK,
    )
    _make_dataset(
        "Home Banking",
        "finance product line",
        "Carol Poe",
        "finance",
        datetime(2024, 3, 1),
        PublicationType.JOURNAL_ARTICLE,
    )


def _titles(datasets):
    return [dataset.ds_meta_data.title for dataset in datasets]


def test_filter_without_arguments_returns_every_dataset(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreService().filter()) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_filter_returns_nothing_when_the_database_is_empty(test_app, clean_database):
    with test_app.app_context():
        assert ExploreService().filter(query="home") == []


def test_filter_passes_the_query_through_to_the_repository(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreService().filter(query="alice")) == ["Smart Home"]


def test_filter_forwards_sorting_to_the_repository(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        service = ExploreService()
        assert _titles(service.filter(query="home", sorting="oldest")) == ["Smart Home", "Home Banking"]
        assert _titles(service.filter(query="home", sorting="newest")) == ["Home Banking", "Smart Home"]


def test_filter_forwards_publication_type_to_the_repository(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreService().filter(publication_type="book")) == ["Car Configurator"]


def test_filter_forwards_author_and_date_range_to_the_repository(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        service = ExploreService()
        assert _titles(service.filter(author="Bob")) == ["Car Configurator"]
        assert _titles(service.filter(date_from="2024-02-01", date_to="2024-02-28")) == ["Car Configurator"]
        assert _titles(service.filter(date_from="2024-03-10", date_to="2024-01-01")) == []


def test_filter_forwards_domain_filters_to_the_repository(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        meta = DSMetaData(
            title="LaLiga 2024-25",
            description="Temporada LaLiga",
            publication_type=PublicationType.JOURNAL_ARTICLE,
            dataset_doi="10.1234/laliga",
            tags="football",
        )
        db.session.add(meta)
        db.session.flush()
        db.session.add(Author(name="Juan Perez", affiliation="US", ds_meta_data_id=meta.id))
        fds = FootballDataSet(
            user_id=_owner().id,
            ds_meta_data_id=meta.id,
            created_at=datetime(2024, 6, 1),
            competition="LaLiga",
            season="2024-25",
            country="España",
            number_of_teams=20,
            data_source="https://laliga.com",
        )
        db.session.add(fds)
        db.session.flush()
        rf = ResultsFile(data_set_id=fds.id, number_of_matches=10)
        db.session.add(rf)
        db.session.flush()
        db.session.add(Hubfile(name="j1.csv", checksum="abc", size=100, results_file_id=rf.id))
        db.session.commit()
        db.session.remove()

        service = ExploreService()
        assert _titles(service.filter(competition="LaLiga", season="2024-25", country="España")) == ["LaLiga 2024-25"]


def test_filter_forwards_tags_metrics_and_domain_filters_combined(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        metrics = DSMetrics(number_of_matches=380, number_of_teams=20)
        db.session.add(metrics)
        db.session.flush()
        meta = DSMetaData(
            title="LaLiga 2024-25",
            description="Temporada LaLiga",
            publication_type=PublicationType.JOURNAL_ARTICLE,
            dataset_doi="10.1234/laliga",
            tags="laliga,espana",
            ds_metrics_id=metrics.id,
        )
        db.session.add(meta)
        db.session.flush()
        db.session.add(Author(name="Juan Perez", affiliation="US", ds_meta_data_id=meta.id))
        fds = FootballDataSet(
            user_id=_owner().id,
            ds_meta_data_id=meta.id,
            created_at=datetime(2024, 6, 1),
            competition="LaLiga",
            season="2024-25",
            country="España",
            number_of_teams=20,
            data_source="https://laliga.com",
        )
        db.session.add(fds)
        db.session.flush()
        rf = ResultsFile(data_set_id=fds.id, number_of_matches=380)
        db.session.add(rf)
        db.session.flush()
        db.session.add(Hubfile(name="j1.csv", checksum="abc", size=100, results_file_id=rf.id))
        db.session.commit()
        db.session.remove()

        service = ExploreService()
        assert _titles(
            service.filter(
                tags="laliga, premier",
                competition="LaLiga",
                season="2024-25",
                country="España",
                min_matches=350,
                max_matches=400,
                min_teams=20,
                max_teams=20,
            )
        ) == ["LaLiga 2024-25"]
