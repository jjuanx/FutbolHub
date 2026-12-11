"""Demo data on Render (#62): seed an empty database and restore the example files on every boot."""

import os

import pytest

from app import db
from app.features.auth.models import User
from app.features.auth.seeders import AuthSeeder
from app.features.dataset import demo_data
from app.features.dataset.models import BaseDataset, FootballDataSet
from app.features.resultsfile.seeders import ResultsFileSeeder

pytestmark = pytest.mark.service


def _football_files(dataset):
    return [hubfile.get_path() for hubfile in dataset.files()]


def test_discover_seeders_finds_every_feature_seeder_in_priority_order():
    names = [type(seeder).__name__ for seeder in demo_data.discover_seeders()]

    assert {"AuthSeeder", "DataSetSeeder", "ResultsFileSeeder", "DatasetActivitySeeder"} <= set(names)
    order = ["AuthSeeder", "DataSetSeeder", "ResultsFileSeeder", "DatasetActivitySeeder"]
    assert [names.index(name) for name in order] == sorted(names.index(name) for name in order)
    assert len(names) == len(set(names))


def test_seed_if_empty_seeds_a_database_without_the_example_users(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        assert demo_data.seed_if_empty() is True

        assert User.query.filter_by(email=demo_data.SEED_MARKER_EMAIL).count() == 1
        assert FootballDataSet.query.count() == 4


def test_seed_if_empty_does_nothing_when_the_example_users_exist(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        AuthSeeder().run()

        assert demo_data.seed_if_empty() is False
        assert BaseDataset.query.count() == 0


def test_seed_if_empty_keeps_going_when_a_seeder_fails(test_app, clean_database, monkeypatch):
    class Broken:
        def run(self):
            raise RuntimeError("boom")

    class Works:
        ran = False

        def run(self):
            Works.ran = True

    monkeypatch.setattr(demo_data, "discover_seeders", lambda: [Broken(), Works()])
    with test_app.app_context():
        assert demo_data.seed_if_empty() is True
        assert Works.ran


def test_restore_example_files_copies_the_missing_files_of_seeded_datasets(
    test_app, clean_database, tmp_path, monkeypatch
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        AuthSeeder().run()
        ResultsFileSeeder().run()
        dataset = FootballDataSet.query.order_by(FootballDataSet.id).first()
        lost = _football_files(dataset)
        for path in lost:
            os.remove(path)

        assert demo_data.restore_example_files() == len(lost)

        for hubfile in dataset.files():
            assert os.path.getsize(hubfile.get_path()) == hubfile.size
        assert demo_data.restore_example_files() == 0


def test_restore_example_files_ignores_datasets_that_were_not_seeded(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        AuthSeeder().run()
        ResultsFileSeeder().run()
        dataset = FootballDataSet.query.order_by(FootballDataSet.id).first()
        dataset.ds_meta_data.dataset_doi = "10.5072/fakenodo.1"
        db.session.commit()
        for path in _football_files(dataset):
            os.remove(path)

        assert demo_data.restore_example_files() == 0


def test_restore_example_files_skips_seeded_datasets_with_a_new_major_version(
    test_app, clean_database, tmp_path, monkeypatch
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        AuthSeeder().run()
        ResultsFileSeeder().run()
        dataset = FootballDataSet.query.order_by(FootballDataSet.id).first()
        dataset.ds_meta_data.version_major = 2
        db.session.commit()

        assert demo_data.restore_example_files() == 0


def test_restore_example_files_skips_files_without_an_example(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setattr(demo_data, "EXAMPLE_DIRS", (tmp_path / "vacio",))
    with test_app.app_context():
        AuthSeeder().run()
        ResultsFileSeeder().run()
        for dataset in FootballDataSet.query.all():
            for path in _football_files(dataset):
                os.remove(path)

        assert demo_data.restore_example_files() == 0


def test_prepare_demo_data_seeds_and_restores(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        seeded, restored = demo_data.prepare_demo_data()

        assert seeded is True
        assert restored == 0
        assert demo_data.prepare_demo_data() == (False, 0)
