import os
import threading
from io import BytesIO
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from app.features.auth.repositories import UserRepository
from app.features.dataset import storage
from app.features.dataset.models import DataSet, FootballDataSet
from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.integration


@pytest.fixture
def local_fakenodo(test_client, tmp_path, monkeypatch):
    application = test_client.application
    monkeypatch.setitem(application.config, "FAKENODO_STORAGE_PATH", tmp_path / "fakenodo.sqlite3")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path) + os.sep)
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    # Real HTTP to the same application; no requests mocking and no external API.
    server = make_server("127.0.0.1", 0, application, threaded=True)
    monkeypatch.setenv("ZENODO_API_URL", f"http://127.0.0.1:{server.server_port}/fakenodo/api/deposit/depositions")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield application
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_dataset_upload_uses_fakenodo_without_a_token(test_client, local_fakenodo):
    signup = test_client.post(
        "/signup/",
        data={"email": "fakenodo@example.com", "password": "testpass", "name": "Local", "surname": "Owner"},
    )
    assert signup.status_code in (302, 303)
    uploaded = test_client.post("/dataset/file/upload", data={"file": (BytesIO(b"features\n\tRoot\n"), "sample.uvl")})
    assert uploaded.status_code == 200
    response = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "uvl",
            "title": "Local dataset",
            "desc": "Published without a Zenodo token",
            "publication_type": "none",
            "feature_models-0-uvl_filename": uploaded.get_json()["filename"],
            "feature_models-0-title": "Example model",
            "feature_models-0-desc": "Example feature model",
            "feature_models-0-publication_type": "none",
        },
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["message"] == "Everything works!"
    owner = UserRepository().get_by_email("fakenodo@example.com")
    dataset = DataSet.query.filter_by(user_id=owner.id).one()
    metadata = dataset.ds_meta_data
    assert metadata.dataset_doi.startswith("10.5072/fakenodo.")
    assert metadata.concept_rec_id is not None
    assert metadata.dataset_concept_doi.startswith("10.5072/fakenodo.concept.")
    path = f"/fakenodo/api/deposit/depositions/{metadata.deposition_id}"
    deposition = test_client.get(path).get_json()
    assert deposition["doi"] == metadata.dataset_doi
    assert deposition["files"][0]["filename"] == "sample.uvl"
    page = test_client.get(f"/doi/{metadata.dataset_doi}/")
    assert page.status_code == 200
    body = page.get_data(as_text=True)
    assert f'href="{path}"' in body
    assert "Repository record" in body
    assert "sandbox.zenodo.org/records/" not in body
    assert "zenodo.org/records/" not in body


def test_connection_probe_works_without_token(test_client, local_fakenodo):
    response = test_client.get("/zenodo/test")
    assert response.status_code == 200
    assert response.get_json() == {"success": True, "messages": []}


FOOTBALL_CSV = "jornada,fecha,local,visitante,goles_local,goles_visitante\n1,2024-08-15,Athletic,Getafe,1,1\n"


def test_a_football_dataset_upload_is_published_in_fakenodo_with_its_csv_and_gets_a_doi(test_client, local_fakenodo):
    signup = test_client.post(
        "/signup/",
        data={"email": "football@example.com", "password": "testpass", "name": "Local", "surname": "Owner"},
    )
    assert signup.status_code in (302, 303)
    uploaded = test_client.post("/dataset/file/upload", data={"file": (BytesIO(FOOTBALL_CSV.encode()), "ida.csv")})
    assert uploaded.status_code == 200, uploaded.get_json()

    response = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "football",
            "title": "LaLiga 2024-25",
            "desc": "Resultados de la jornada 1",
            "competition": "LaLiga",
            "country": "España",
            "season": "2024-25",
            "number_of_teams": "2",
            "data_source": "openfootball",
            "results_files-0-filename": uploaded.get_json()["filename"],
        },
    )

    assert response.status_code == 200, response.get_json()
    assert response.get_json()["message"] == "Everything works!"
    owner = UserRepository().get_by_email("football@example.com")
    metadata = FootballDataSet.query.filter_by(user_id=owner.id).one().ds_meta_data
    assert metadata.dataset_doi.startswith("10.5072/fakenodo.")
    assert metadata.dataset_concept_doi
    deposition = test_client.get(f"/fakenodo/api/deposit/depositions/{metadata.deposition_id}").get_json()
    assert [file["filename"] for file in deposition["files"]] == ["ida.csv"]
    assert deposition["doi"] == metadata.dataset_doi
    assert "football" in deposition["metadata"]["keywords"]
    assert "Competition: LaLiga" in deposition["metadata"]["notes"]
    assert test_client.get(f"/doi/{metadata.dataset_doi}/").status_code == 200


def test_second_csv_failure_keeps_a_recoverable_remote_draft_and_both_local_files(
    test_client, local_fakenodo, monkeypatch
):
    test_client.post(
        "/signup/",
        data={"email": "partial@example.com", "password": "testpass", "name": "Local", "surname": "Owner"},
    )
    second_csv = FOOTBALL_CSV.replace("1,2024-08-15,Athletic,Getafe", "2,2024-08-22,Getafe,Athletic")
    contents = {"ida.csv": FOOTBALL_CSV, "vuelta.csv": second_csv}
    names = []
    for name, content in contents.items():
        response = test_client.post("/dataset/file/upload", data={"file": (BytesIO(content.encode()), name)})
        assert response.status_code == 200, response.get_json()
        names.append(response.get_json()["filename"])

    real_upload = ZenodoService.upload_dataset_file

    def fail_second_file(service, deposition_id, path, name):
        if name == "vuelta.csv":
            raise ConnectionError("second file failed before acceptance")
        return real_upload(service, deposition_id, path, name)

    with monkeypatch.context() as transport:
        transport.setattr(ZenodoService, "upload_dataset_file", fail_second_file)
        response = test_client.post(
            "/dataset/upload",
            data={
                "dataset_type": "football",
                "title": "Partial season",
                "desc": "Two files, second transport fails",
                "competition": "Test league",
                "country": "España",
                "season": "2024-25",
                "number_of_teams": "2",
                "data_source": "Fictional results",
                **{f"results_files-{index}-filename": name for index, name in enumerate(names)},
            },
        )

    assert response.status_code == 200
    assert "could not be published" in response.get_json()["message"]
    dataset = FootballDataSet.query.one()
    metadata = dataset.ds_meta_data
    deposition_id = metadata.deposition_id
    assert deposition_id is not None and metadata.dataset_doi is None
    folder = Path(storage.files_folder(dataset))
    assert {name: (folder / name).read_bytes() for name in contents} == {
        name: content.encode() for name, content in contents.items()
    }
    remote = ZenodoService()
    draft = remote.get_deposition(deposition_id)
    assert draft["submitted"] is False and draft["doi"] is None
    assert [file["filename"] for file in draft["files"]] == ["ida.csv"]

    # Explicit client-level continuation after a known failure before acceptance.
    # This is not a user-facing resynchronization endpoint or an automatic retry.
    remote.upload_dataset_file(deposition_id, str(folder / "vuelta.csv"), "vuelta.csv")
    remote.publish_deposition(deposition_id)
    published = remote.get_deposition(deposition_id)
    assert published["id"] == deposition_id
    assert published["submitted"] is True and published["doi"]
    assert sorted(file["filename"] for file in published["files"]) == sorted(contents)
    assert FootballDataSet.query.one().ds_meta_data.dataset_doi is None
