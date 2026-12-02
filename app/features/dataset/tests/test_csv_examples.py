"""Comprueba que los CSV de ejemplo que cargarán los seeders son válidos (#23)."""

from pathlib import Path

import pytest

from app.features.dataset.csv_validator import EXPECTED_COLUMNS, validate_results_csv

pytestmark = pytest.mark.unit

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "csv_examples"

DATASETS = {
    "laliga-2024-25": ("2024-25", ["laliga_2024_25_ida.csv", "laliga_2024_25_vuelta.csv"]),
    "laliga-2023-24": ("2023-24", ["laliga_2023_24.csv"]),
    "premier-2024-25": ("2024-25", ["premier_league_2024_25.csv"]),
    "serie-a-2023-24": ("2023-24", ["serie_a_2023_24.csv"]),
}


@pytest.mark.parametrize("season,filenames", DATASETS.values(), ids=DATASETS.keys())
def test_el_dataset_de_ejemplo_es_una_temporada_completa_y_valida(season, filenames):
    # Se valida la unión para detectar duplicados y jornadas repetidas entre ficheros.
    lines = [",".join(EXPECTED_COLUMNS)]
    for filename in filenames:
        header, *rows = (EXAMPLES_DIR / filename).read_text(encoding="utf-8").splitlines()
        assert header.split(",") == EXPECTED_COLUMNS
        lines += rows

    result = validate_results_csv("\n".join(lines), season=season)

    assert result.errors == []
    assert len(result.matches) == 380
    assert len(result.teams) == 20
    assert sorted(result.jornadas) == list(range(1, 39))


def test_todos_los_csv_de_ejemplo_pertenecen_a_un_dataset():
    listed = {filename for _, filenames in DATASETS.values() for filename in filenames}

    assert {path.name for path in EXAMPLES_DIR.glob("*.csv")} == listed
