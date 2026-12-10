"""Pruebas de servicio de la descarga en CSV y la exportación a JSON de un dataset de fútbol (issue #22).

Usan una base de datos real: el dataset y sus ficheros se guardan con los modelos y los CSV se leen de
``WORKING_DIR/uploads/user_<id>/dataset_<id>`` como en la aplicación.
"""

import os
from zipfile import ZipFile

import pytest

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset.export import DatasetExportError, build_json_export
from app.features.dataset.models import DataSet, FootballDataSet, PublicationType
from app.features.dataset.repositories import DSMetaDataRepository
from app.features.dataset.services import DataSetService
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

pytestmark = pytest.mark.service

CSV_HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
IDA = CSV_HEADER + "1,2024-08-15,Athletic,Getafe,2,1\n1,2024-08-16,Sevilla FC,Real Betis,0,0\n"
VUELTA = CSV_HEADER + "20,2025-01-17,Getafe,Sevilla FC,1,1\n20,2025-01-18,Real Betis,Athletic,0,3\n"


def _make_football_dataset(csv_by_name, working_dir):
    """Guarda un FootballDataSet con un Hubfile por CSV y deja los CSV en la carpeta de subidas."""
    user = UserRepository().create(email="owner@example.com", password="secret")
    meta = DSMetaDataRepository().create(
        title="LaLiga 2024-25", description="Resultados", publication_type=PublicationType.OTHER, tags="futbol"
    )
    dataset = FootballDataSet(
        user_id=user.id,
        ds_meta_data_id=meta.id,
        competition="LaLiga",
        country="España",
        season="2024-25",
        number_of_teams=4,
        data_source="openfootball",
    )
    db.session.add(dataset)
    db.session.commit()
    folder = working_dir / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}"
    folder.mkdir(parents=True)
    for name, content in csv_by_name.items():
        (folder / name).write_text(content, encoding="utf-8")
        results_file = ResultsFile(data_set_id=dataset.id, number_of_matches=content.count("\n") - 1)
        results_file.files.append(Hubfile(name=name, checksum="x", size=len(content)))
        db.session.add(results_file)
    db.session.commit()
    return dataset, folder


def test_el_json_de_un_dataset_guardado_tiene_todos_los_partidos_y_la_clasificacion(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        dataset, _folder = _make_football_dataset({"ida.csv": IDA, "vuelta.csv": VUELTA}, tmp_path)

        document = build_json_export(dataset)

        assert len(document["matches"]) == 4
        assert document["metadata"]["id"] == dataset.id
        assert document["metadata"]["tags"] == ["futbol"]
        assert sorted(document["metadata"]["files"]) == ["ida.csv", "vuelta.csv"]
        assert document["metadata"]["number_of_matches"] == 4
        assert document["metadata"]["number_of_teams"] == 4
        # Athletic gana 2-1 y 3-0 (6 pts); Sevilla empata 0-0 y 1-1; Getafe pierde y empata; Betis empata y pierde.
        assert [(r["team"], r["points"], r["goal_difference"]) for r in document["standings"]] == [
            ("Athletic", 6, 4),
            ("Sevilla FC", 2, 0),
            ("Getafe", 1, -1),
            ("Real Betis", 1, -3),
        ]


def test_el_json_de_un_dataset_sin_ficheros_csv_esta_vacio_pero_con_metadatos(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        dataset, _folder = _make_football_dataset({}, tmp_path)

        document = build_json_export(dataset)

        assert document["matches"] == [] and document["standings"] == []
        assert document["metadata"]["title"] == "LaLiga 2024-25"


def test_un_dataset_uvl_no_se_exporta_a_json(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(email="owner@example.com", password="secret")
        meta = DSMetaDataRepository().create(
            title="UVL", description="d", publication_type=PublicationType.DATA_MANAGEMENT_PLAN
        )
        dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
        db.session.add(dataset)
        db.session.commit()

        with pytest.raises(DatasetExportError):
            build_json_export(dataset)


def test_la_descarga_de_un_dataset_de_futbol_contiene_solo_sus_csv(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        dataset, folder = _make_football_dataset({"ida.csv": IDA, "vuelta.CSV": VUELTA}, tmp_path)
        (folder / "notas.txt").write_text("no es un CSV", encoding="utf-8")

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)

        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert sorted(archive.namelist()) == [f"dataset_{dataset.id}/ida.csv", f"dataset_{dataset.id}/vuelta.CSV"]
            assert archive.read(f"dataset_{dataset.id}/ida.csv").decode("utf-8") == IDA


def test_la_descarga_de_un_dataset_de_futbol_sin_subidas_es_un_zip_vacio(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        dataset, folder = _make_football_dataset({}, tmp_path)
        folder.rmdir()

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)

        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert archive.namelist() == []
