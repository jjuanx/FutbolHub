"""Repository-level tests for explore — the dataset search query against the DB."""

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
from app.features.explore.repositories import ExploreRepository
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

pytestmark = pytest.mark.repository


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def _make_dataset(
    title,
    description="a description",
    author_name="Anonymous Author",
    author_affiliation="Some University",
    author_orcid="0000-0000-0000-0000",
    tags="",
    created_at=None,
    publication_type=PublicationType.JOURNAL_ARTICLE,
    dataset_doi="10.1234/default",
    with_feature_model=True,
):
    ds_meta_data = DSMetaData(
        title=title,
        description=description,
        publication_type=publication_type,
        dataset_doi=dataset_doi,
        tags=tags,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(
        Author(
            name=author_name,
            affiliation=author_affiliation,
            orcid=author_orcid,
            ds_meta_data_id=ds_meta_data.id,
        )
    )
    dataset = DataSet(
        user_id=_owner().id,
        ds_meta_data_id=ds_meta_data.id,
        created_at=created_at or datetime(2024, 1, 1),
    )
    db.session.add(dataset)
    db.session.flush()
    if with_feature_model:
        fm_meta_data = FMMetaData(
            uvl_filename=f"{title.lower().replace(' ', '_')}.uvl",
            title=title,
            description=description,
            publication_type=publication_type,
            tags=tags,
        )
        db.session.add(fm_meta_data)
        db.session.flush()
        db.session.add(FeatureModel(data_set_id=dataset.id, fm_meta_data_id=fm_meta_data.id))
    db.session.commit()
    return dataset


def _seed_corpus():
    """Three searchable datasets plus two the query is expected to drop."""
    _make_dataset(
        title="Smart Home",
        description="home automation product line",
        author_name="Alice Doe",
        author_affiliation="Universidad de Sevilla",
        author_orcid="0000-0001-2345-6789",
        tags="iot,home",
        created_at=datetime(2024, 1, 15, 10, 30),
        publication_type=PublicationType.JOURNAL_ARTICLE,
    )
    _make_dataset(
        title="Car Configurator",
        description="vehicle variability",
        author_name="Bob Roe",
        author_affiliation="MIT",
        author_orcid="0000-0002-9876-5432",
        tags="automotive",
        created_at=datetime(2024, 2, 10, 14, 0),
        publication_type=PublicationType.BOOK,
    )
    _make_dataset(
        title="Home Banking",
        description="finance product line",
        author_name="Carol Poe",
        author_affiliation="Universidad de Málaga",
        author_orcid="0000-0003-1111-2222",
        tags="finance",
        created_at=datetime(2024, 3, 20, 18, 45),
        publication_type=PublicationType.JOURNAL_ARTICLE,
    )
    # Never returned: the query requires a non-null dataset_doi.
    _make_dataset(title="Draft Home", dataset_doi=None, created_at=datetime(2024, 4, 1))
    # Never returned: the query inner-joins feature models.
    _make_dataset(title="Modelless Home", with_feature_model=False, created_at=datetime(2024, 5, 1))


def _titles(datasets):
    return [dataset.ds_meta_data.title for dataset in datasets]


def test_blank_query_returns_every_eligible_dataset_newest_first(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("")
        assert _titles(results) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_whitespace_only_query_behaves_like_a_blank_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("   ")) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_query_narrows_results_to_matching_datasets(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("banking")) == ["Home Banking"]
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("nothingmatchesthis")) == []


def test_query_matches_author_name_case_insensitively(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("alice")) == ["Smart Home"]
        assert _titles(repository.filter("ALICE")) == ["Smart Home"]


def test_query_matches_tags(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("automotive")) == ["Car Configurator"]


def test_query_is_normalized_for_accents_and_punctuation(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("hóme")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("¿home?!")) == ["Home Banking", "Smart Home"]


def test_multiple_words_are_combined_with_or(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("banking automotive")
        assert _titles(results) == ["Home Banking", "Car Configurator"]


def test_oldest_sorting_reverses_the_result_order(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("home", sorting="oldest")) == ["Smart Home", "Home Banking"]
        assert _titles(repository.filter("home", sorting="newest")) == ["Home Banking", "Smart Home"]


def test_datasets_without_a_doi_or_a_feature_model_are_never_returned(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("draft")) == []
        assert _titles(repository.filter("modelless")) == []


def test_publication_type_narrows_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="book")) == ["Car Configurator"]
        assert _titles(repository.filter("", publication_type="article")) == ["Home Banking", "Smart Home"]


def test_unknown_publication_type_is_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="any")) == _titles(
            repository.filter("", publication_type="not-a-publication-type")
        )


def test_tags_narrow_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", tags=["iot"])) == ["Smart Home"]
        assert _titles(repository.filter("", tags=["automotive", "finance"])) == ["Home Banking", "Car Configurator"]
        assert _titles(repository.filter("", tags=["nonexistent"])) == []


def test_tags_combine_with_the_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # "home" alone matches two datasets; the tag narrows them to one.
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("home", tags=["iot"])) == ["Smart Home"]


def test_filter_by_author_matches_name_affiliation_and_orcid(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # Por nombre de autor
        assert _titles(repository.filter("", author="Alice")) == ["Smart Home"]
        # Por afiliación (incluyendo coincidencia sin tilde: "Malaga" -> "Universidad de Málaga")
        assert _titles(repository.filter("", author="Sevilla")) == ["Smart Home"]
        assert _titles(repository.filter("", author="Malaga")) == ["Home Banking"]
        assert _titles(repository.filter("", author="Universidad")) == ["Home Banking", "Smart Home"]
        # Por ORCID
        assert _titles(repository.filter("", author="0000-0002-9876-5432")) == ["Car Configurator"]
        # Sin coincidencias
        assert _titles(repository.filter("", author="Inexistente")) == []


def test_filter_by_non_string_author_does_not_crash(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", author=5432)) == ["Car Configurator"]
        assert _titles(repository.filter("", author=999999)) == []


def test_filter_by_date_range_boundaries_and_empty_ranges(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # Límite exacto del día (incluye horas dentro del día límite)
        assert _titles(repository.filter("", date_from="2024-01-15", date_to="2024-02-10")) == [
            "Car Configurator",
            "Smart Home",
        ]
        # Un día después del primero y un día antes del tercero
        assert _titles(repository.filter("", date_from="2024-01-16", date_to="2024-03-19")) == [
            "Car Configurator",
        ]
        # Solo límite inferior (date_from)
        assert _titles(repository.filter("", date_from="2024-02-10")) == [
            "Home Banking",
            "Car Configurator",
        ]
        # Solo límite superior (date_to)
        assert _titles(repository.filter("", date_to="2024-02-10")) == [
            "Car Configurator",
            "Smart Home",
        ]
        # Rango vacío (sin datasets en ese intervalo)
        assert _titles(repository.filter("", date_from="2025-01-01", date_to="2025-12-31")) == []
        # Rango invertido (date_from > date_to) devuelve lista vacía
        assert _titles(repository.filter("", date_from="2024-03-20", date_to="2024-01-15")) == []
        # Fechas vacías o con formato inválido se ignoran sin lanzar error
        assert len(repository.filter("", date_from="", date_to="fecha-invalida")) == 3


def _make_football_dataset(
    title,
    competition="LaLiga",
    season="2024-25",
    country="España",
    number_of_teams=20,
    number_of_matches=None,
    author_name="Football Author",
    tags="football",
    created_at=None,
    csv_filename="matches.csv",
    csv_content=None,
    base_upload_dir=None,
):
    ds_metrics = None
    if number_of_matches is not None:
        ds_metrics = DSMetrics(
            number_of_matches=number_of_matches,
            number_of_teams=number_of_teams,
        )
        db.session.add(ds_metrics)
        db.session.flush()

    ds_meta_data = DSMetaData(
        title=title,
        description=f"{competition} {season}",
        publication_type=PublicationType.JOURNAL_ARTICLE,
        dataset_doi="10.1234/football",
        tags=tags,
        ds_metrics_id=ds_metrics.id if ds_metrics is not None else None,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(Author(name=author_name, affiliation="Football Lab", ds_meta_data_id=ds_meta_data.id))

    dataset = FootballDataSet(
        user_id=_owner().id,
        ds_meta_data_id=ds_meta_data.id,
        created_at=created_at or datetime(2024, 6, 1),
        competition=competition,
        season=season,
        country=country,
        number_of_teams=number_of_teams,
        data_source="https://example.org",
    )
    db.session.add(dataset)
    db.session.flush()

    rf = ResultsFile(data_set_id=dataset.id, number_of_matches=1)
    db.session.add(rf)
    db.session.flush()

    hubfile = Hubfile(name=csv_filename, checksum="123456", size=128, results_file_id=rf.id)
    db.session.add(hubfile)
    db.session.commit()

    if csv_content and base_upload_dir is not None:
        ds_dir = base_upload_dir / "uploads" / f"user_{dataset.user_id}" / f"dataset_{dataset.id}"
        ds_dir.mkdir(parents=True, exist_ok=True)
        (ds_dir / csv_filename).write_text(csv_content, encoding="utf-8")

    return dataset


def test_domain_filters_by_competition_season_country_and_persistence_after_session_remove(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        _make_football_dataset(
            title="LaLiga 2024-25",
            competition="LaLiga",
            season="2024-25",
            country="España",
            created_at=datetime(2024, 6, 1),
        )
        _make_football_dataset(
            title="Premier League 2024-25",
            competition="Premier League",
            season="2024-25",
            country="England",
            created_at=datetime(2024, 6, 2),
        )
        _make_football_dataset(
            title="LaLiga 2023-24",
            competition="LaLiga",
            season="2023-24",
            country="España",
            created_at=datetime(2024, 6, 3),
        )

        # Vaciar la sesión para comprobar que los datos se leen realmente de la base de datos
        db.session.remove()

        repository = ExploreRepository()
        assert _titles(repository.filter("", competition="LaLiga")) == ["LaLiga 2023-24", "LaLiga 2024-25"]
        assert _titles(repository.filter("", competition="Premier")) == ["Premier League 2024-25"]
        assert _titles(repository.filter("", season="2024-25")) == ["Premier League 2024-25", "LaLiga 2024-25"]
        assert _titles(repository.filter("", season="2023-24")) == ["LaLiga 2023-24"]
        assert _titles(repository.filter("", country="España")) == ["LaLiga 2023-24", "LaLiga 2024-25"]
        assert _titles(repository.filter("", country="England")) == ["Premier League 2024-25"]
        assert _titles(repository.filter("", competition="LaLiga", season="2024-25", country="España")) == [
            "LaLiga 2024-25"
        ]


def test_team_filter_and_combinations_with_domain_filters(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        _seed_corpus()
        _make_football_dataset(
            title="LaLiga 2024-25",
            competition="LaLiga",
            season="2024-25",
            country="España",
            created_at=datetime(2024, 6, 1),
            base_upload_dir=tmp_path,
            csv_content=(
                "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
                "1,2024-08-15,Sevilla FC,Real Betis,2,1\n"
                "1,2024-08-16,Real Madrid,Valencia CF,3,0\n"
            ),
        )
        _make_football_dataset(
            title="LaLiga 2023-24",
            competition="LaLiga",
            season="2023-24",
            country="España",
            created_at=datetime(2024, 6, 2),
            base_upload_dir=tmp_path,
            csv_content=(
                "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
                "1,2023-08-15,Real Madrid,Athletic Club,2,0\n"
            ),
        )
        db.session.remove()

        repository = ExploreRepository()
        assert _titles(repository.filter("", team="Sevilla FC")) == ["LaLiga 2024-25"]
        assert _titles(repository.filter("", team="Real Betis")) == ["LaLiga 2024-25"]
        assert _titles(repository.filter("", team="Real Madrid")) == ["LaLiga 2023-24", "LaLiga 2024-25"]
        assert _titles(repository.filter("", competition="LaLiga", season="2023-24", team="Real Madrid")) == [
            "LaLiga 2023-24"
        ]
        assert _titles(repository.filter("", team="Juventus")) == []


def test_multi_tags_from_form_string_list_and_invalid_inputs(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        db.session.remove()
        repository = ExploreRepository()

        assert _titles(repository.filter("", tags="automotive, finance")) == ["Home Banking", "Car Configurator"]
        assert _titles(repository.filter("", tags=["iot, finance"])) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("", tags="   ,  ")) == ["Home Banking", "Car Configurator", "Smart Home"]
        assert _titles(repository.filter("", tags=True)) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_metrics_filters_persist_after_session_remove_and_do_not_match_uvl_metrics(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        smart_home = DataSet.query.filter(DataSet.ds_meta_data.has(title="Smart Home")).first()
        uvl_metrics = DSMetrics(number_of_models="50", number_of_features="20")
        db.session.add(uvl_metrics)
        db.session.flush()
        smart_home.ds_meta_data.ds_metrics_id = uvl_metrics.id
        db.session.commit()

        _make_football_dataset(
            title="Bundesliga 2024-25",
            competition="Bundesliga",
            season="2024-25",
            country="Germany",
            tags="bundesliga,europe",
            number_of_matches=306,
            number_of_teams=18,
            created_at=datetime(2024, 6, 1),
        )
        _make_football_dataset(
            title="LaLiga 2024-25",
            competition="LaLiga",
            season="2024-25",
            country="España",
            tags="laliga,europe",
            number_of_matches=380,
            number_of_teams=20,
            created_at=datetime(2024, 6, 2),
        )
        _make_football_dataset(
            title="Segunda 2024-25",
            competition="Segunda División",
            season="2024-25",
            country="España",
            tags="segunda,espana",
            number_of_matches=462,
            number_of_teams=22,
            created_at=datetime(2024, 6, 3),
        )
        db.session.remove()

        repository = ExploreRepository()

        # UVL con number_of_models="50" no aparece al filtrar min_matches=40 ni min_teams=10
        assert "Smart Home" not in _titles(repository.filter("", min_matches=40))
        assert "Smart Home" not in _titles(repository.filter("", min_teams=10))

        # Límites de nº de partidos (306, 380, 462)
        assert _titles(repository.filter("", min_matches=380)) == ["Segunda 2024-25", "LaLiga 2024-25"]
        assert _titles(repository.filter("", max_matches=380)) == ["LaLiga 2024-25", "Bundesliga 2024-25"]
        assert _titles(repository.filter("", min_matches=380, max_matches=380)) == ["LaLiga 2024-25"]

        # Límites de nº de equipos (18, 20, 22)
        assert _titles(repository.filter("", min_teams=20)) == ["Segunda 2024-25", "LaLiga 2024-25"]
        assert _titles(repository.filter("", max_teams=20)) == ["LaLiga 2024-25", "Bundesliga 2024-25"]
        assert _titles(repository.filter("", min_teams=20, max_teams=20)) == ["LaLiga 2024-25"]


def test_metrics_filters_boundary_and_invalid_values(test_app, clean_database):
    with test_app.app_context():
        _make_football_dataset(
            title="LaLiga 2024-25",
            number_of_matches=380,
            number_of_teams=20,
        )
        db.session.remove()
        repository = ExploreRepository()

        assert repository.filter("", min_matches=400, max_matches=300) == []
        assert repository.filter("", min_teams=22, max_teams=18) == []
        assert repository.filter("", max_matches=-1) == []
        assert repository.filter("", max_teams=-1) == []
        assert _titles(
            repository.filter(
                "",
                min_matches="",
                max_matches="no-num",
                min_teams=None,
                max_teams=False,
            )
        ) == ["LaLiga 2024-25"]


def test_tags_and_metrics_combine_with_domain_filters(test_app, clean_database, tmp_path, monkeypatch):
    """Combina etiquetas múltiples y métricas con competición, temporada, país y equipo."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        _make_football_dataset(
            title="LaLiga 2024-25",
            competition="LaLiga",
            season="2024-25",
            country="España",
            tags="primera,espana",
            number_of_matches=380,
            number_of_teams=20,
            created_at=datetime(2024, 6, 1),
            base_upload_dir=tmp_path,
            csv_content=(
                "jornada,fecha,local,visitante,goles_local,goles_visitante\n" "1,2024-08-15,Sevilla FC,Real Betis,2,1\n"
            ),
        )
        _make_football_dataset(
            title="LaLiga 2023-24",
            competition="LaLiga",
            season="2023-24",
            country="España",
            tags="primera,historico",
            number_of_matches=380,
            number_of_teams=20,
            created_at=datetime(2024, 6, 2),
            base_upload_dir=tmp_path,
            csv_content=(
                "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
                "1,2023-08-15,Sevilla FC,Valencia CF,1,0\n"
            ),
        )
        _make_football_dataset(
            title="Segunda 2024-25",
            competition="Segunda División",
            season="2024-25",
            country="España",
            tags="segunda,espana",
            number_of_matches=462,
            number_of_teams=22,
            created_at=datetime(2024, 6, 3),
            base_upload_dir=tmp_path,
            csv_content=(
                "jornada,fecha,local,visitante,goles_local,goles_visitante\n" "1,2024-08-15,Málaga CF,Cádiz CF,1,1\n"
            ),
        )
        db.session.remove()

        repository = ExploreRepository()

        # Etiquetas + país + métricas (equipos y partidos)
        assert _titles(
            repository.filter(
                "",
                tags="primera, segunda",
                country="España",
                min_matches=350,
                max_matches=400,
                min_teams=20,
                max_teams=20,
            )
        ) == ["LaLiga 2023-24", "LaLiga 2024-25"]

        # Etiquetas + métricas + competición + temporada + equipo
        assert _titles(
            repository.filter(
                "",
                tags="primera, segunda",
                competition="LaLiga",
                season="2024-25",
                country="España",
                team="Sevilla FC",
                min_matches=300,
                max_teams=20,
            )
        ) == ["LaLiga 2024-25"]

        # Combinación sin resultados cuando el equipo no está en el dataset que cumple las métricas
        assert (
            repository.filter(
                "",
                tags="segunda",
                country="España",
                min_matches=400,
                team="Sevilla FC",
            )
            == []
        )
