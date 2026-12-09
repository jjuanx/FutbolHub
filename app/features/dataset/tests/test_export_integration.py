"""Pruebas de integración HTTP de la descarga en CSV y la exportación a JSON (issue #22)."""

import io
import json
import zipfile
from datetime import datetime, timezone

import pytest

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import DataSet, DSDownloadRecord, FootballDataSet, PublicationType
from app.features.dataset.repositories import DSMetaDataRepository
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

pytestmark = pytest.mark.integration

CSV_HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
IDA = CSV_HEADER + "1,2024-08-15,Athletic,Getafe,2,1\n1,2024-08-16,Sevilla FC,Real Betis,0,0\n"
VUELTA = CSV_HEADER + "20,2025-01-17,Getafe,Sevilla FC,1,1\n20,2025-01-18,Real Betis,Athletic,0,3\n"


def _signup(test_client, email="owner@example.com", password="ownerpass"):
    response = test_client.post(
        "/signup/", data={"email": email, "password": password, "name": "Olivia", "surname": "Owner"}
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return UserRepository().get_by_email(email).id


def _make_football_dataset(test_client, working_dir, csv_by_name):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        meta = DSMetaDataRepository().create(
            title="LaLiga 2024-25",
            description="Resultados",
            publication_type=PublicationType.OTHER,
            dataset_doi="10.1234/laliga",
        )
        dataset = FootballDataSet(
            user_id=user_id,
            ds_meta_data_id=meta.id,
            created_at=datetime.now(timezone.utc),
            competition="LaLiga",
            country="España",
            season="2024-25",
            number_of_teams=4,
            data_source="openfootball",
        )
        db.session.add(dataset)
        db.session.commit()
        dataset_id = dataset.id
        folder = working_dir / "uploads" / f"user_{user_id}" / f"dataset_{dataset_id}"
        folder.mkdir(parents=True)
        for name, content in csv_by_name.items():
            (folder / name).write_text(content, encoding="utf-8")
            results_file = ResultsFile(data_set_id=dataset_id, number_of_matches=content.count("\n") - 1)
            results_file.files.append(Hubfile(name=name, checksum="x", size=len(content)))
            db.session.add(results_file)
        db.session.commit()
    return dataset_id


def _downloads(test_client, dataset_id):
    with test_client.application.app_context():
        return DSDownloadRecord.query.filter_by(dataset_id=dataset_id).count()


def test_el_json_contiene_todos_los_partidos_y_la_clasificacion_correcta(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(test_client, tmp_path, {"ida.csv": IDA, "vuelta.csv": VUELTA})

    response = test_client.get(f"/dataset/download/{dataset_id}/json")

    assert response.status_code == 200
    assert response.mimetype == "application/json"
    assert response.headers["Content-Disposition"] == f"attachment; filename=dataset_{dataset_id}.json"
    document = json.loads(response.get_data(as_text=True))
    assert len(document["matches"]) == 4
    assert {(m["jornada"], m["local"], m["visitante"]) for m in document["matches"]} == {
        (1, "Athletic", "Getafe"),
        (1, "Sevilla FC", "Real Betis"),
        (20, "Getafe", "Sevilla FC"),
        (20, "Real Betis", "Athletic"),
    }
    assert [(r["position"], r["team"], r["points"]) for r in document["standings"]] == [
        (1, "Athletic", 6),
        (2, "Sevilla FC", 2),
        (3, "Getafe", 1),
        (4, "Real Betis", 1),
    ]
    assert document["metadata"]["title"] == "LaLiga 2024-25"
    assert document["metadata"]["competition"] == "LaLiga"
    assert document["metadata"]["season"] == "2024-25"
    assert document["metadata"]["dataset_doi"] == "10.1234/laliga"


def test_el_json_de_un_dataset_sin_partidos_tiene_listas_vacias(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(test_client, tmp_path, {"vacio.csv": CSV_HEADER})

    response = test_client.get(f"/dataset/download/{dataset_id}/json")

    assert response.status_code == 200
    document = response.get_json(force=True)
    assert document["matches"] == [] and document["standings"] == []
    assert document["metadata"]["number_of_matches"] == 0


def test_la_exportacion_a_json_de_un_dataset_inexistente_devuelve_404(test_client):
    assert test_client.get("/dataset/download/9999/json").status_code == 404


def test_la_exportacion_a_json_de_un_dataset_uvl_devuelve_404(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        meta = DSMetaDataRepository().create(
            title="UVL", description="d", publication_type=PublicationType.DATA_MANAGEMENT_PLAN
        )
        dataset = DataSet(user_id=user_id, ds_meta_data_id=meta.id)
        db.session.add(dataset)
        db.session.commit()
        dataset_id = dataset.id

    assert test_client.get(f"/dataset/download/{dataset_id}/json").status_code == 404
    assert _downloads(test_client, dataset_id) == 0


def test_un_csv_invalido_en_disco_devuelve_422_y_no_registra_descarga(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(
        test_client, tmp_path, {"malo.csv": CSV_HEADER + "1,2024-08-15,Getafe,Getafe,0,0\n"}
    )

    response = test_client.get(f"/dataset/download/{dataset_id}/json")

    assert response.status_code == 422
    assert "no se puede exportar" in response.get_json()["message"]
    assert _downloads(test_client, dataset_id) == 0


def test_la_descarga_zip_de_un_dataset_de_futbol_contiene_los_csv_originales(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(test_client, tmp_path, {"ida.csv": IDA, "vuelta.csv": VUELTA})

    response = test_client.get(f"/dataset/download/{dataset_id}")

    assert response.status_code == 200
    assert response.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        assert sorted(archive.namelist()) == [f"dataset_{dataset_id}/ida.csv", f"dataset_{dataset_id}/vuelta.csv"]
        assert archive.read(f"dataset_{dataset_id}/vuelta.csv").decode("utf-8") == VUELTA


def test_la_descarga_zip_sigue_registrando_la_descarga_una_vez_por_navegador(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(test_client, tmp_path, {"ida.csv": IDA})
    assert _downloads(test_client, dataset_id) == 0

    assert test_client.get(f"/dataset/download/{dataset_id}").status_code == 200
    assert test_client.get(f"/dataset/download/{dataset_id}").status_code == 200

    assert _downloads(test_client, dataset_id) == 1


def test_la_exportacion_a_json_tambien_registra_la_descarga_una_vez_por_navegador(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(test_client, tmp_path, {"ida.csv": IDA})

    assert test_client.get(f"/dataset/download/{dataset_id}/json").status_code == 200
    assert test_client.get(f"/dataset/download/{dataset_id}/json").status_code == 200
    assert test_client.get(f"/dataset/download/{dataset_id}").status_code == 200

    assert _downloads(test_client, dataset_id) == 1


def test_un_visitante_anonimo_puede_exportar_y_se_registra_su_descarga(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(test_client, tmp_path, {"ida.csv": IDA})
    test_client.get("/logout")

    response = test_client.get(f"/dataset/download/{dataset_id}/json")

    assert response.status_code == 200
    with test_client.application.app_context():
        record = DSDownloadRecord.query.filter_by(dataset_id=dataset_id).one()
        assert record.user_id is None


def test_la_pagina_del_dataset_ofrece_los_botones_de_csv_y_json(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset_id = _make_football_dataset(test_client, tmp_path, {"ida.csv": IDA})

    response = test_client.get("/doi/10.1234/laliga/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert f'href="/dataset/download/{dataset_id}"' in html
    assert f'href="/dataset/download/{dataset_id}/json"' in html
    assert "Descargar CSV" in html and "Exportar JSON" in html
