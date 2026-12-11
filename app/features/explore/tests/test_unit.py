"""Pruebas unitarias puras de explore y búsqueda avanzada (Issue #57).

Ejercitan los helpers de normalización y parseo de filtros de
``app/features/explore/repositories.py``, la extracción de filtros de URL de
``app/features/explore/routes.py`` y el formulario ``ExploreForm`` sin tocar
Flask (salvo el propio formulario) ni la base de datos.
"""

from __future__ import annotations

from datetime import date, datetime, time
from types import SimpleNamespace

import pytest
from werkzeug.datastructures import MultiDict

from app.features.explore.forms import ExploreForm
from app.features.explore.repositories import (
    _author_matches_term,
    _clean_str,
    _norm,
    _parse_date_boundary,
    _parse_int,
    _parse_tags,
)
from app.features.explore.routes import FILTER_KEYS, _extract_url_filters

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# 1. _clean_str y _norm
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ""),
        (True, ""),
        (False, ""),
        ("", ""),
        ("   ", ""),
        ("  LaLiga  ", "LaLiga"),
        (2025, "2025"),
    ],
)
def test_clean_str_normaliza_espacios_y_descarta_nulos_y_booleanos(raw, expected):
    assert _clean_str(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Atlético de Madrid  ", "atletico de madrid"),
        ("ESPAÑA", "espana"),
        ("Cádiz CF", "cadiz cf"),
        (None, ""),
        (True, ""),
    ],
)
def test_norm_elimina_tildes_y_pasa_a_minusculas(raw, expected):
    assert _norm(raw) == expected


# ---------------------------------------------------------------------------
# 2. _parse_int
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        (True, None),
        (False, None),
        ("", None),
        ("   ", None),
        ("abc", None),
        ("3.14", None),
        (0, 0),
        (38, 38),
        (-5, -5),
        ("0", 0),
        (" 20 ", 20),
        ("-1", -1),
    ],
)
def test_parse_int_particiones_validas_e_invalidas(raw, expected):
    assert _parse_int(raw) == expected


# ---------------------------------------------------------------------------
# 3. _parse_tags
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw", [None, "", "   ", " , , ", True, False, 123, {}])
def test_parse_tags_valores_vacios_o_no_soportados_devuelven_lista_vacia(raw):
    assert _parse_tags(raw) == []


def test_parse_tags_separa_cadena_por_comas_y_recorta_espacios():
    assert _parse_tags(" laliga , 2024-25 , , futbol ") == ["laliga", "2024-25", "futbol"]


def test_parse_tags_aplana_colecciones_y_descarta_nulos_y_booleanos():
    raw = ["laliga, espana", "  ", None, True, False, 2025, "futbol"]
    assert _parse_tags(raw) == ["laliga", "espana", "2025", "futbol"]

    assert _parse_tags(("premier", "2024-25")) == ["premier", "2024-25"]
    assert set(_parse_tags({"a", "b, c"})) == {"a", "b", "c"}


# ---------------------------------------------------------------------------
# 4. _parse_date_boundary
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw", [None, True, False, "", "   ", "15-08-2024", "no-es-fecha", 20240815])
def test_parse_date_boundary_devuelve_none_para_entradas_invalidas(raw):
    assert _parse_date_boundary(raw) is None
    assert _parse_date_boundary(raw, end_of_day=True) is None


def test_parse_date_boundary_respeta_datetime_sin_modificar():
    dt = datetime(2024, 8, 15, 19, 30, 0)
    assert _parse_date_boundary(dt) == dt
    assert _parse_date_boundary(dt, end_of_day=True) == dt


def test_parse_date_boundary_combina_date_con_inicio_o_fin_de_dia():
    d = date(2024, 8, 15)
    assert _parse_date_boundary(d, end_of_day=False) == datetime.combine(d, time.min)
    assert _parse_date_boundary(d, end_of_day=True) == datetime.combine(d, time.max)


def test_parse_date_boundary_parsea_cadena_ymd_y_cadena_iso():
    assert _parse_date_boundary(" 2024-08-15 ", end_of_day=False) == datetime.combine(date(2024, 8, 15), time.min)
    assert _parse_date_boundary("2024-08-15", end_of_day=True) == datetime.combine(date(2024, 8, 15), time.max)
    assert _parse_date_boundary("2024-08-15T14:30:00") == datetime(2024, 8, 15, 14, 30, 0)


# ---------------------------------------------------------------------------
# 5. _author_matches_term
# ---------------------------------------------------------------------------


def test_author_matches_term_con_termino_vacio_siempre_coincide():
    assert _author_matches_term([], "") is True
    assert _author_matches_term(None, "   ") is True


def test_author_matches_term_busca_en_nombre_afiliacion_y_orcid_sin_tildes():
    authors = [
        SimpleNamespace(name="José María López", affiliation="Universidad de Sevilla", orcid="0000-0001-2345-6789"),
        SimpleNamespace(name="Ana Ruiz", affiliation=None, orcid=None),
    ]

    assert _author_matches_term(authors, "jose maria") is True
    assert _author_matches_term(authors, "SEVILLA") is True
    assert _author_matches_term(authors, "0000-0001-2345") is True
    assert _author_matches_term(authors, "inexistente") is False
    assert _author_matches_term([], "ana") is False


# ---------------------------------------------------------------------------
# 6. _extract_url_filters y ExploreForm
# ---------------------------------------------------------------------------


def test_extract_url_filters_valores_por_defecto_con_query_vacia():
    extracted = _extract_url_filters(MultiDict())

    assert set(extracted.keys()) == set(FILTER_KEYS)
    assert extracted["publication_type"] == "any"
    assert extracted["sorting"] == "newest"
    assert extracted["tags"] == ""
    assert extracted["query"] == ""
    assert extracted["competition"] == ""


def test_extract_url_filters_extrae_tag_unico_y_multiples_tags_y_filtros_de_futbol():
    single = _extract_url_filters(MultiDict([("tags", "  laliga  "), ("competition", "LaLiga")]))
    assert single["tags"] == "laliga"
    assert single["competition"] == "LaLiga"

    multiple = _extract_url_filters(
        MultiDict(
            [
                ("tags", " laliga "),
                ("tags", "   "),
                ("tags", "2024-25"),
                ("season", "2024-25"),
                ("country", "España"),
                ("team", "Sevilla FC"),
                ("min_matches", "10"),
                ("max_matches", "380"),
                ("min_teams", "18"),
                ("max_teams", "20"),
                ("sorting", "oldest"),
                ("publication_type", "other"),
            ]
        )
    )
    assert multiple["tags"] == "laliga, 2024-25"
    assert multiple["season"] == "2024-25"
    assert multiple["country"] == "España"
    assert multiple["team"] == "Sevilla FC"
    assert multiple["min_matches"] == "10"
    assert multiple["max_matches"] == "380"
    assert multiple["min_teams"] == "18"
    assert multiple["max_teams"] == "20"
    assert multiple["sorting"] == "oldest"
    assert multiple["publication_type"] == "other"


def test_explore_form_define_campo_submit():
    assert hasattr(ExploreForm, "submit")
    assert ExploreForm.submit.args == ("Submit",)
