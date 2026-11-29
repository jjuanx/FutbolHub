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


def _make_football_dataset_with_metrics(
    title,
    tags="football",
    number_of_matches=380,
    number_of_teams=20,
    created_at=None,
):
    metrics = DSMetrics(
        number_of_matches=number_of_matches,
        number_of_teams=number_of_teams,
    )
    db.session.add(metrics)
    db.session.flush()

    ds_meta_data = DSMetaData(
        title=title,
        description=f"Dataset {title}",
        publication_type=PublicationType.JOURNAL_ARTICLE,
        dataset_doi="10.1234/football",
        tags=tags,
        ds_metrics_id=metrics.id,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(Author(name="Football Author", affiliation="US", ds_meta_data_id=ds_meta_data.id))

    dataset = FootballDataSet(
        user_id=_owner().id,
        ds_meta_data_id=ds_meta_data.id,
        created_at=created_at or datetime(2024, 6, 1),
        competition="LaLiga",
        season="2024-25",
        country="España",
        number_of_teams=number_of_teams,
        data_source="https://laliga.com",
    )
    db.session.add(dataset)
    db.session.flush()

    rf = ResultsFile(data_set_id=dataset.id, number_of_matches=number_of_matches)
    db.session.add(rf)
    db.session.flush()
    db.session.add(Hubfile(name="season.csv", checksum="123456", size=128, results_file_id=rf.id))
    db.session.commit()
    return dataset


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
        # Añadir métricas UVL (number_of_models="50", number_of_features="20") a Smart Home:
        # NO debe coincidir al filtrar por number_of_matches o number_of_teams.
        smart_home = DataSet.query.filter(DataSet.ds_meta_data.has(title="Smart Home")).first()
        uvl_metrics = DSMetrics(number_of_models="50", number_of_features="20")
        db.session.add(uvl_metrics)
        db.session.flush()
        smart_home.ds_meta_data.ds_metrics_id = uvl_metrics.id
        db.session.commit()

        _make_football_dataset_with_metrics(
            title="Bundesliga 2024-25",
            tags="bundesliga,europe",
            number_of_matches=306,
            number_of_teams=18,
            created_at=datetime(2024, 6, 1),
        )
        _make_football_dataset_with_metrics(
            title="LaLiga 2024-25",
            tags="laliga,europe",
            number_of_matches=380,
            number_of_teams=20,
            created_at=datetime(2024, 6, 2),
        )
        _make_football_dataset_with_metrics(
            title="Segunda 2024-25",
            tags="segunda,espana",
            number_of_matches=462,
            number_of_teams=22,
            created_at=datetime(2024, 6, 3),
        )

        # Vaciar la sesión para forzar lectura real desde la base de datos
        db.session.remove()

        repository = ExploreRepository()

        # UVL con number_of_models="50" no aparece al filtrar min_matches=40
        assert "Smart Home" not in _titles(repository.filter("", min_matches=40))
        assert "Smart Home" not in _titles(repository.filter("", min_teams=10))

        # Particiones y límites de nº de partidos (306, 380, 462)
        assert _titles(repository.filter("", min_matches=380)) == ["Segunda 2024-25", "LaLiga 2024-25"]
        assert _titles(repository.filter("", max_matches=380)) == ["LaLiga 2024-25", "Bundesliga 2024-25"]
        assert _titles(repository.filter("", min_matches=306, max_matches=380)) == [
            "LaLiga 2024-25",
            "Bundesliga 2024-25",
        ]
        assert _titles(repository.filter("", min_matches=380, max_matches=380)) == ["LaLiga 2024-25"]

        # Particiones y límites de nº de equipos (18, 20, 22)
        assert _titles(repository.filter("", min_teams=20)) == ["Segunda 2024-25", "LaLiga 2024-25"]
        assert _titles(repository.filter("", max_teams=20)) == ["LaLiga 2024-25", "Bundesliga 2024-25"]
        assert _titles(repository.filter("", min_teams=20, max_teams=20)) == ["LaLiga 2024-25"]

        # Combinación de varias etiquetas y métricas
        assert _titles(repository.filter("", tags="bundesliga, laliga", min_matches=350, max_teams=20)) == [
            "LaLiga 2024-25"
        ]


def test_metrics_filters_boundary_and_invalid_values(test_app, clean_database):
    with test_app.app_context():
        _make_football_dataset_with_metrics(
            title="LaLiga 2024-25",
            number_of_matches=380,
            number_of_teams=20,
        )
        db.session.remove()
        repository = ExploreRepository()

        # Mínimo mayor que máximo (rango vacío)
        assert repository.filter("", min_matches=400, max_matches=300) == []
        assert repository.filter("", min_teams=22, max_teams=18) == []

        # Límite superior negativo devuelve vacío
        assert repository.filter("", max_matches=-1) == []
        assert repository.filter("", max_teams=-1) == []

        # Valores vacíos, texto no numérico o booleanos se ignoran sin lanzar error
        assert _titles(
            repository.filter(
                "",
                min_matches="",
                max_matches="no-num",
                min_teams=None,
                max_teams=False,
            )
        ) == ["LaLiga 2024-25"]
