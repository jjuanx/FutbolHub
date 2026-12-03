"""Pruebas de la validación conjunta de los ficheros CSV de un dataset (#18)."""

import pytest

from app.features.dataset.csv_validator import validate_results_files

pytestmark = pytest.mark.unit

HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante"
SEASON = "2024-25"


def _csv(*rows):
    return "\n".join([HEADER, *rows]) + "\n"


IDA = _csv("1,2024-08-15,Athletic,Getafe,1,1", "1,2024-08-15,Betis,Girona,2,0")
VUELTA = _csv("20,2025-01-17,Getafe,Athletic,0,2", "20,2025-01-18,Girona,Betis,1,1")


def test_sin_ficheros_no_es_valido():
    result = validate_results_files([], season=SEASON)

    assert not result
    assert "al menos un fichero" in str(result.errors[0])


def test_dos_ficheros_validos_se_unen_en_un_dataset():
    result = validate_results_files([("ida.csv", IDA), ("vuelta.csv", VUELTA)], season=SEASON)

    assert result.is_valid
    assert result.errors == []
    assert len(result.matches) == 4
    assert result.teams == ["Athletic", "Betis", "Getafe", "Girona"]
    assert result.jornadas == [1, 20]


def test_un_solo_fichero_valido():
    result = validate_results_files([("ida.csv", IDA)], season=SEASON)

    assert result.is_valid
    assert len(result.matches) == 2


def test_error_dentro_de_un_fichero_indica_fichero_y_fila():
    roto = _csv("1,2024-08-15,Athletic,Getafe,x,1")

    result = validate_results_files([("roto.csv", roto)], season=SEASON)

    assert not result
    assert result.errors[0].filename == "roto.csv"
    assert result.errors[0].row == 2
    assert str(result.errors[0]).startswith("roto.csv, fila 2")


def test_partido_repetido_en_dos_ficheros_se_detecta():
    repetido = _csv("20,2025-01-17,Athletic,Getafe,3,3")

    result = validate_results_files([("ida.csv", IDA), ("repetido.csv", repetido)], season=SEASON)

    assert not result
    assert [(e.filename, e.row) for e in result.errors] == [("repetido.csv", 2)]
    assert "ida.csv, fila 2" in result.errors[0].message


def test_equipo_que_juega_dos_veces_la_misma_jornada_en_ficheros_distintos():
    otro = _csv("1,2024-08-16,Getafe,Sevilla,0,0")

    result = validate_results_files([("ida.csv", IDA), ("otro.csv", otro)], season=SEASON)

    assert not result
    assert [(e.filename, e.row) for e in result.errors] == [("otro.csv", 2)]
    assert "jornada 1" in result.errors[0].message
    assert "ida.csv" in result.errors[0].message


def test_la_misma_jornada_en_ficheros_distintos_es_valida_si_no_se_repiten_equipos():
    otro = _csv("1,2024-08-16,Sevilla,Valencia,0,0")

    result = validate_results_files([("ida.csv", IDA), ("otro.csv", otro)], season=SEASON)

    assert result.is_valid


def test_dos_ficheros_con_el_mismo_nombre_se_rechazan():
    result = validate_results_files([("a.csv", IDA), ("a.csv", VUELTA)], season=SEASON)

    assert not result
    assert "mismo nombre" in result.errors[0].message


def test_fecha_fuera_de_temporada_se_notifica_con_fichero_y_columna():
    fuera = _csv("1,2023-08-15,Athletic,Getafe,1,1")

    result = validate_results_files([("vieja.csv", fuera)], season=SEASON)

    assert not result
    assert result.errors[0].filename == "vieja.csv"
    assert result.errors[0].column == "fecha"


def test_to_dict_es_serializable_a_json():
    import json

    result = validate_results_files([("ida.csv", IDA), ("ida2.csv", IDA)], season=SEASON)

    payload = json.loads(json.dumps(result.to_dict()))
    assert payload["valid"] is False
    assert payload["errors"][0]["file"] == "ida2.csv"
