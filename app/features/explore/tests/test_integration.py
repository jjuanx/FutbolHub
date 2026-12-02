"""HTTP integration tests for explore via the Flask test client."""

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
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

pytestmark = pytest.mark.integration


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


def _seed_corpus(test_app):
    with test_app.app_context():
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


def test_explore_page_renders_the_search_form(test_client):
    response = test_client.get("/explore")
    assert response.status_code == 200
    assert b"<b>Explore</b>" in response.data
    assert b'name="query"' in response.data
    assert b'name="publication_type"' in response.data
    assert b'name="author"' in response.data
    assert b'name="date_from"' in response.data
    assert b'name="date_to"' in response.data
    assert b'name="competition"' in response.data
    assert b'name="season"' in response.data
    assert b'name="country"' in response.data
    assert b'name="team"' in response.data
    assert b'name="tags"' in response.data
    assert b'name="min_matches"' in response.data
    assert b'name="max_matches"' in response.data
    assert b'name="min_teams"' in response.data
    assert b'name="max_teams"' in response.data


def test_search_returns_only_the_matching_datasets(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "alice"})
    assert response.status_code == 200
    payload = response.get_json()
    assert [dataset["title"] for dataset in payload] == ["Smart Home"]
    assert [author["name"] for author in payload[0]["authors"]] == ["Alice Doe"]
    assert payload[0]["tags"] == ["iot", "home"]


def test_search_with_an_empty_payload_returns_every_dataset_newest_first(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={})
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_search_honours_sorting_and_publication_type(test_app, test_client):
    _seed_corpus(test_app)

    oldest = test_client.post("/explore", json={"query": "home", "sorting": "oldest"})
    assert [dataset["title"] for dataset in oldest.get_json()] == ["Smart Home", "Home Banking"]

    books = test_client.post("/explore", json={"query": "", "publication_type": "book"})
    assert [dataset["title"] for dataset in books.get_json()] == ["Car Configurator"]


def test_search_returns_an_empty_list_when_nothing_matches(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "nothingmatchesthis"})
    assert response.status_code == 200
    assert response.get_json() == []


def test_search_without_a_json_body_behaves_like_an_unfiltered_search(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore")
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_search_filters_by_author_and_date_range(test_app, test_client):
    _seed_corpus(test_app)

    by_author = test_client.post("/explore", json={"author": "Carol Poe"})
    assert by_author.status_code == 200
    assert [d["title"] for d in by_author.get_json()] == ["Home Banking"]

    by_affiliation = test_client.post("/explore", json={"author": "Some University", "date_to": "2024-02-01"})
    assert by_affiliation.status_code == 200
    assert [d["title"] for d in by_affiliation.get_json()] == ["Car Configurator", "Smart Home"]

    empty_range = test_client.post("/explore", json={"date_from": "2024-03-01", "date_to": "2024-01-01"})
    assert empty_range.status_code == 200
    assert empty_range.get_json() == []


def test_search_filters_by_competition_season_country_and_team(test_app, test_client, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    _seed_corpus(test_app)
    with test_app.app_context():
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
        rf = ResultsFile(data_set_id=fds.id, number_of_matches=1)
        db.session.add(rf)
        db.session.flush()
        db.session.add(Hubfile(name="j1.csv", checksum="abc", size=100, results_file_id=rf.id))
        db.session.commit()

        ds_dir = tmp_path / "uploads" / f"user_{fds.user_id}" / f"dataset_{fds.id}"
        ds_dir.mkdir(parents=True, exist_ok=True)
        (ds_dir / "j1.csv").write_text(
            "jornada,fecha,local,visitante,goles_local,goles_visitante\n" "1,2024-08-15,Sevilla FC,Real Betis,2,1\n",
            encoding="utf-8",
        )
        db.session.remove()

    response = test_client.post(
        "/explore",
        json={
            "competition": "LaLiga",
            "season": "2024-25",
            "country": "España",
            "team": "Sevilla FC",
        },
    )
    assert response.status_code == 200
    assert [d["title"] for d in response.get_json()] == ["LaLiga 2024-25"]


def test_search_filters_by_multi_tags_metrics_and_domain_combined(test_app, test_client, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    _seed_corpus(test_app)
    with test_app.app_context():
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

        ds_dir = tmp_path / "uploads" / f"user_{fds.user_id}" / f"dataset_{fds.id}"
        ds_dir.mkdir(parents=True, exist_ok=True)
        (ds_dir / "j1.csv").write_text(
            "jornada,fecha,local,visitante,goles_local,goles_visitante\n" "1,2024-08-15,Sevilla FC,Real Betis,2,1\n",
            encoding="utf-8",
        )
        db.session.remove()

    res = test_client.post(
        "/explore",
        json={
            "tags": "laliga, premier",
            "competition": "LaLiga",
            "season": "2024-25",
            "country": "España",
            "team": "Sevilla FC",
            "min_matches": 350,
            "max_matches": 400,
            "min_teams": 20,
            "max_teams": 20,
        },
    )
    assert res.status_code == 200
    assert [d["title"] for d in res.get_json()] == ["LaLiga 2024-25"]


def test_opening_url_with_filters_restores_form_fields_and_returns_same_results(
    test_app, test_client, tmp_path, monkeypatch
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    _seed_corpus(test_app)
    with test_app.app_context():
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
        db.session.add(Author(name="Alice Doe", affiliation="US", ds_meta_data_id=meta.id))
        fds = FootballDataSet(
            user_id=_owner().id,
            ds_meta_data_id=meta.id,
            created_at=datetime(2024, 6, 15),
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

        ds_dir = tmp_path / "uploads" / f"user_{fds.user_id}" / f"dataset_{fds.id}"
        ds_dir.mkdir(parents=True, exist_ok=True)
        (ds_dir / "j1.csv").write_text(
            "jornada,fecha,local,visitante,goles_local,goles_visitante\n" "1,2024-08-15,Sevilla FC,Real Betis,2,1\n",
            encoding="utf-8",
        )
        db.session.remove()

    query_string = (
        "query=LaLiga&publication_type=article&tags=laliga,espana&author=Alice"
        "&date_from=2024-06-01&date_to=2024-06-30&competition=LaLiga"
        "&season=2024-25&country=España&team=Sevilla+FC"
        "&min_matches=300&max_matches=400&min_teams=18&max_teams=20&sorting=oldest"
    )

    page_res = test_client.get(f"/explore?{query_string}")
    assert page_res.status_code == 200
    html = page_res.data.decode("utf-8")
    assert 'value="LaLiga"' in html
    assert 'value="laliga,espana"' in html
    assert 'value="Alice"' in html
    assert 'value="2024-25"' in html
    assert 'value="Sevilla FC"' in html
    assert 'value="300"' in html

    json_payload = {
        "query": "LaLiga",
        "publication_type": "article",
        "tags": ["laliga", "espana"],
        "author": "Alice",
        "date_from": "2024-06-01",
        "date_to": "2024-06-30",
        "competition": "LaLiga",
        "season": "2024-25",
        "country": "España",
        "team": "Sevilla FC",
        "min_matches": 300,
        "max_matches": 400,
        "min_teams": 18,
        "max_teams": 20,
        "sorting": "oldest",
    }
    post_res = test_client.post("/explore", json=json_payload)
    url_get_res = test_client.get(f"/explore?{query_string}&format=json")
    url_post_res = test_client.post(f"/explore?{query_string}")

    assert post_res.status_code == 200
    assert url_get_res.status_code == 200
    assert url_post_res.status_code == 200
    assert url_get_res.get_json() == post_res.get_json()
    assert url_post_res.get_json() == post_res.get_json()
    assert [d["title"] for d in url_get_res.get_json()] == ["LaLiga 2024-25"]
