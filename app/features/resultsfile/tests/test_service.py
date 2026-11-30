"""Service-level tests for resultsfile — services and repositories against a real database."""

import os

import pytest

from app.features.auth.seeders import AuthSeeder
from app.features.dataset.models import FootballDataSet
from app.features.resultsfile import seeders
from app.features.resultsfile.seeders import ResultsFileSeeder
from app.features.resultsfile.services import ResultsFileService

pytestmark = pytest.mark.service


def test_total_matches_adds_up_the_files_of_the_dataset(test_app, clean_database, make_user, make_football_dataset):
    with test_app.app_context():
        user = make_user()
        dataset = make_football_dataset(user, files=(("j1-19.csv", 190), ("j20-38.csv", 180)))
        make_football_dataset(user, title="Other", files=(("other.csv", 999),))

        assert ResultsFileService().total_matches(dataset.id) == 370


def test_total_matches_counts_files_with_unknown_matches_as_zero(
    test_app, clean_database, make_user, make_football_dataset
):
    with test_app.app_context():
        dataset = make_football_dataset(make_user(), files=(("known.csv", 10), ("pending.csv", None)))
        assert ResultsFileService().total_matches(dataset.id) == 10


def test_total_matches_of_a_dataset_without_files_is_zero(test_app, clean_database, make_user, make_football_dataset):
    with test_app.app_context():
        dataset = make_football_dataset(make_user(), files=())
        assert ResultsFileService().total_matches(dataset.id) == 0


def test_count_results_files(test_app, clean_database, make_user, make_football_dataset):
    with test_app.app_context():
        make_football_dataset(make_user(), files=(("a.csv", 1), ("b.csv", 2)))
        assert ResultsFileService().count_results_files() == 2


def test_football_dataset_to_dict_exposes_type_and_metadata(test_app, clean_database, make_user, make_football_dataset):
    with test_app.test_request_context("/"):
        data = make_football_dataset(make_user()).to_dict()

        assert data["dataset_type"] == "football"
        assert data["competition"] == "LaLiga"
        assert data["season"] == "2023-24"
        assert data["files_count"] == 1
        assert data["files"][0]["name"] == "results.csv"


def test_seeder_loads_the_example_football_datasets(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        AuthSeeder().run()
        ResultsFileSeeder().run()

        datasets = FootballDataSet.query.order_by(FootballDataSet.id).all()
        assert [(d.competition, d.season, len(d.results_files)) for d in datasets] == [
            ("LaLiga", "2024-25", 2),
            ("LaLiga", "2023-24", 1),
            ("Premier League", "2024-25", 1),
            ("Serie A", "2023-24", 1),
        ]
        for dataset in datasets:
            metrics = dataset.ds_meta_data.ds_metrics
            assert (metrics.number_of_matches, metrics.number_of_teams) == (380, 20)
            assert ResultsFileService().total_matches(dataset.id) == 380
            for hubfile in dataset.files():
                assert os.path.getsize(hubfile.get_path()) == hubfile.size


def test_seeder_needs_the_users_first(test_app, clean_database):
    with test_app.app_context():
        with pytest.raises(Exception, match="seed users first"):
            ResultsFileSeeder().run()


def test_seeder_rejects_an_invalid_example_file(test_app, clean_database, tmp_path, monkeypatch):
    (tmp_path / "roto.csv").write_text("jornada,fecha\n1,2024-08-15\n", encoding="utf-8")
    monkeypatch.setattr(seeders, "EXAMPLES_DIR", tmp_path)
    monkeypatch.setattr(seeders, "FOOTBALL_EXAMPLES", [("LaLiga", "España", "2024-25", "roto", ["roto.csv"])])
    with test_app.app_context():
        AuthSeeder().run()

        with pytest.raises(ValueError, match="roto.csv is not a valid results file"):
            ResultsFileSeeder().run()
        assert FootballDataSet.query.count() == 0
