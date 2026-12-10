"""Pruebas unitarias de la exportación a JSON de un dataset de fútbol (issue #22).

Particiones de equivalencia: dataset con partidos, dataset sin partidos, dataset que no es de fútbol,
CSV inválido. Valores límite: un único partido, empate a puntos y goles, nombres con acentos.
"""

import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.features.dataset.csv_validator import MatchRecord
from app.features.dataset.export import (
    EXPORT_FORMAT_VERSION,
    DatasetExportError,
    build_json_export,
    dumps_json_export,
    match_to_dict,
)
from app.features.dataset.models import Author, DataSet, DSMetaData, FootballDataSet, PublicationType
from app.features.dataset.standings import StandingsService
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

pytestmark = pytest.mark.unit

CSV_HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante\n"


def _football_dataset(tmp_path, monkeypatch, csv_by_name, number_of_teams=4):
    """Un FootballDataSet en memoria (sin base de datos) cuyos CSV están en ``tmp_path``."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    folder = tmp_path / "uploads" / "user_3" / "dataset_10"
    folder.mkdir(parents=True)
    dataset = FootballDataSet(
        id=10,
        user_id=3,
        created_at=datetime(2026, 12, 1, 10, 30),
        competition="LaLiga",
        country="España",
        season="2024-25",
        number_of_teams=number_of_teams,
        data_source="openfootball",
    )
    dataset.ds_meta_data = DSMetaData(
        title="LaLiga 2024-25",
        description="Resultados de la temporada",
        publication_type=PublicationType.OTHER,
        tags="liga,españa",
        authors=[Author(name="Ana Árbitro", affiliation="US", orcid=None)],
    )
    for name, content in csv_by_name.items():
        (folder / name).write_text(content, encoding="utf-8")
        results_file = ResultsFile(number_of_matches=content.count("\n") - 1)
        results_file.files.append(Hubfile(name=name, checksum="x", size=len(content)))
        dataset.results_files.append(results_file)
    return dataset


TWO_FILES = {
    "vuelta.csv": CSV_HEADER + "2,2024-08-22,FC Barcelona,Sevilla FC,0,1\n2,2024-08-23,Real Betis,Real Madrid,0,2\n",
    "ida.csv": CSV_HEADER + "1,2024-08-15,Sevilla FC,Real Betis,2,1\n1,2024-08-16,Real Madrid,FC Barcelona,1,1\n",
}


def test_el_json_contiene_todos_los_partidos_de_todos_los_ficheros_ordenados(tmp_path, monkeypatch):
    dataset = _football_dataset(tmp_path, monkeypatch, TWO_FILES)

    document = build_json_export(dataset)

    assert len(document["matches"]) == 4
    assert [(m["jornada"], m["local"], m["visitante"]) for m in document["matches"]] == [
        (1, "Sevilla FC", "Real Betis"),
        (1, "Real Madrid", "FC Barcelona"),
        (2, "FC Barcelona", "Sevilla FC"),
        (2, "Real Betis", "Real Madrid"),
    ]
    assert document["matches"][0] == {
        "jornada": 1,
        "fecha": "2024-08-15",
        "local": "Sevilla FC",
        "visitante": "Real Betis",
        "goles_local": 2,
        "goles_visitante": 1,
    }


def test_la_clasificacion_del_json_coincide_con_el_servicio_de_clasificacion(tmp_path, monkeypatch):
    dataset = _football_dataset(tmp_path, monkeypatch, TWO_FILES)

    document = build_json_export(dataset)

    assert document["standings"] == StandingsService().calculate_as_dicts(dataset)
    assert [(row["position"], row["team"], row["points"]) for row in document["standings"]] == [
        (1, "Sevilla FC", 6),
        (2, "Real Madrid", 4),
        (3, "FC Barcelona", 1),
        (4, "Real Betis", 0),
    ]


def test_la_clasificacion_del_json_resuelve_los_empates_con_las_reglas_del_acta(tmp_path, monkeypatch):
    # G e I suman 3 puntos: decide la diferencia de goles (+3 frente a +1).
    # A..F empatan a 1 punto y DG 0: decide los goles a favor (A y B 2, C y D 1, E y F 0) y, a igualdad, el nombre.
    # H y J pierden: decide la diferencia de goles (-1 frente a -3).
    csv = CSV_HEADER + (
        "1,2024-08-15,A,B,2,2\n"
        "1,2024-08-15,C,D,1,1\n"
        "1,2024-08-15,E,F,0,0\n"
        "1,2024-08-15,G,H,3,0\n"
        "1,2024-08-15,I,J,1,0\n"
    )
    dataset = _football_dataset(tmp_path, monkeypatch, {"liga.csv": csv}, number_of_teams=10)

    standings = build_json_export(dataset)["standings"]

    assert [row["team"] for row in standings] == ["G", "I", "A", "B", "C", "D", "E", "F", "J", "H"]
    assert [row["position"] for row in standings] == list(range(1, 11))
    assert [row["points"] for row in standings] == [3, 3, 1, 1, 1, 1, 1, 1, 0, 0]
    assert [row["goal_difference"] for row in standings] == [3, 1, 0, 0, 0, 0, 0, 0, -1, -3]


def test_los_metadatos_del_json_describen_el_dataset(tmp_path, monkeypatch):
    dataset = _football_dataset(tmp_path, monkeypatch, TWO_FILES)

    metadata = build_json_export(dataset)["metadata"]

    assert metadata["id"] == 10
    assert metadata["title"] == "LaLiga 2024-25"
    assert metadata["description"] == "Resultados de la temporada"
    assert metadata["authors"] == [{"name": "Ana Árbitro", "affiliation": "US", "orcid": None}]
    assert metadata["tags"] == ["liga", "españa"]
    assert metadata["version"] == "v1.0"
    assert metadata["dataset_type"] == "football"
    assert (metadata["competition"], metadata["country"], metadata["season"]) == ("LaLiga", "España", "2024-25")
    assert metadata["data_source"] == "openfootball"
    assert metadata["created_at"] == "2026-12-01T10:30:00"
    assert sorted(metadata["files"]) == ["ida.csv", "vuelta.csv"]
    assert metadata["number_of_matches"] == 4
    assert metadata["number_of_teams"] == 4
    assert build_json_export(dataset)["format_version"] == EXPORT_FORMAT_VERSION


def test_dataset_sin_partidos_exporta_partidos_y_clasificacion_vacios(tmp_path, monkeypatch):
    dataset = _football_dataset(tmp_path, monkeypatch, {"vacio.csv": CSV_HEADER})

    document = build_json_export(dataset)

    assert document["matches"] == []
    assert document["standings"] == []
    assert document["metadata"]["number_of_matches"] == 0
    assert document["metadata"]["number_of_teams"] == 0
    assert document["metadata"]["title"] == "LaLiga 2024-25"


def test_dataset_sin_ficheros_exporta_partidos_y_clasificacion_vacios(tmp_path, monkeypatch):
    dataset = _football_dataset(tmp_path, monkeypatch, {})

    document = build_json_export(dataset)

    assert (document["matches"], document["standings"], document["metadata"]["files"]) == ([], [], [])


def test_un_unico_partido_genera_dos_filas_de_clasificacion(tmp_path, monkeypatch):
    dataset = _football_dataset(tmp_path, monkeypatch, {"uno.csv": CSV_HEADER + "1,2024-08-15,Getafe,Athletic,0,0\n"})

    document = build_json_export(dataset)

    assert len(document["matches"]) == 1
    assert [(row["team"], row["points"], row["drawn"]) for row in document["standings"]] == [
        ("Athletic", 1, 1),
        ("Getafe", 1, 1),
    ]


def test_un_csv_invalido_lanza_error_de_exportacion(tmp_path, monkeypatch):
    dataset = _football_dataset(tmp_path, monkeypatch, {"malo.csv": CSV_HEADER + "1,2024-08-15,Getafe,Getafe,0,0\n"})

    with pytest.raises(DatasetExportError):
        build_json_export(dataset)


def test_un_dataset_que_no_es_de_futbol_no_se_exporta():
    with pytest.raises(DatasetExportError, match="fútbol"):
        build_json_export(DataSet(id=1, user_id=1))
    with pytest.raises(DatasetExportError):
        build_json_export(SimpleNamespace(id=1))


def test_match_to_dict_serializa_la_fecha_en_iso():
    match = MatchRecord(
        row=2,
        jornada=5,
        fecha=date(2025, 1, 17),
        local="Getafe",
        visitante="Athletic",
        goles_local=0,
        goles_visitante=2,
    )

    assert match_to_dict(match) == {
        "jornada": 5,
        "fecha": "2025-01-17",
        "local": "Getafe",
        "visitante": "Athletic",
        "goles_local": 0,
        "goles_visitante": 2,
    }


def test_dumps_json_export_conserva_los_acentos_y_es_json_valido(tmp_path, monkeypatch):
    dataset = _football_dataset(
        tmp_path, monkeypatch, {"a.csv": CSV_HEADER + "1,2024-08-15,Atlético de Madrid,Alavés,1,0\n"}
    )

    text = dumps_json_export(build_json_export(dataset))

    assert "Atlético de Madrid" in text and "\\u" not in text
    assert json.loads(text)["matches"][0]["visitante"] == "Alavés"
