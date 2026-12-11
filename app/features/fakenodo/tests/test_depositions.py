from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

BASE = "/fakenodo/api/deposit/depositions"
pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated_store(test_client, tmp_path, monkeypatch):
    monkeypatch.setitem(test_client.application.config, "FAKENODO_STORAGE_PATH", tmp_path / "depositions.sqlite3")


def create(test_client):
    response = test_client.post(BASE, json={"metadata": {"title": "LaLiga", "creators": [{"name": "Manuel"}]}})
    assert response.status_code == 201
    return response.get_json()


def upload(test_client, deposition_id, content=b"jornada,fecha\n1,2026-11-29\n", name="results.csv"):
    return test_client.post(f"{BASE}/{deposition_id}/files", data={"name": name, "file": (BytesIO(content), name)})


def test_create_list_and_get_preserve_metadata(test_client):
    assert test_client.get(BASE).get_json() == []
    deposition = create(test_client)
    assert deposition["metadata"]["title"] == "LaLiga"
    assert deposition["doi"] is None
    assert deposition["submitted"] is False
    assert test_client.get(f"{BASE}/{deposition['id']}").get_json() == deposition
    assert test_client.get(BASE).get_json() == [deposition]


def test_empty_draft_and_trailing_slash(test_client):
    response = test_client.post(BASE + "/", json={})
    assert response.status_code == 201
    assert response.get_json()["metadata"] == {}


def test_default_store_path_is_created_under_uploads(test_client, tmp_path, monkeypatch):
    monkeypatch.delitem(test_client.application.config, "FAKENODO_STORAGE_PATH")
    monkeypatch.setattr(test_client.application, "root_path", str(tmp_path / "app"))
    deposition = create(test_client)
    assert (tmp_path / "uploads" / "fakenodo" / "depositions.sqlite3").is_file()
    assert test_client.get(f"{BASE}/{deposition['id']}").get_json() == deposition


@pytest.mark.parametrize("payload", [None, [], "wrong", {"metadata": []}, {"metadata": None}])
def test_invalid_creation_returns_json_error(test_client, payload):
    response = test_client.post(BASE, json=payload)
    assert response.status_code == 400
    assert response.get_json()["status"] == 400
    assert test_client.get(BASE).get_json() == []


def test_upload_and_download_preserve_bytes_and_size(test_client):
    deposition = create(test_client)
    content = b"\x00\xffCSV UTF-8: \xc3\xb1"
    response = upload(test_client, deposition["id"], content)
    assert response.status_code == 201
    file = response.get_json()
    assert file["filesize"] == len(content)
    assert file["filename"] == "results.csv"
    assert file["checksum"].startswith("md5:")
    download = test_client.get(urlsplit(file["links"]["download"]).path)
    assert download.status_code == 200
    assert download.data == content


def test_files_cannot_be_read_through_another_deposition(test_client):
    first, second = create(test_client), create(test_client)
    file = upload(test_client, first["id"]).get_json()
    assert test_client.get(f"{BASE}/{second['id']}/files/{file['id']}").status_code == 404


def test_duplicate_names_conflict_and_unsafe_names_are_normalized(test_client):
    deposition = create(test_client)
    first = upload(test_client, deposition["id"], name="../../results.csv")
    assert first.status_code == 201
    assert first.get_json()["filename"] == "results.csv"
    assert upload(test_client, deposition["id"]).status_code == 409


def test_upload_requires_file_and_filename(test_client):
    deposition = create(test_client)
    path = f"{BASE}/{deposition['id']}/files"
    assert test_client.post(path, data={}).status_code == 400
    assert test_client.post(path, data={"file": (BytesIO(b""), "")}).status_code == 400


def test_upload_limit(test_client):
    deposition = create(test_client)
    response = upload(test_client, deposition["id"], b"x" * (16 * 1024 * 1024))
    assert response.status_code == 413
    assert response.get_json()["status"] == 413
    assert test_client.get(f"{BASE}/{deposition['id']}").get_json()["files"] == []


def test_publish_assigns_stable_fake_doi_and_protects_files(test_client):
    deposition = create(test_client)
    path = f"{BASE}/{deposition['id']}"
    assert test_client.post(path + "/actions/publish").status_code == 409
    assert upload(test_client, deposition["id"]).status_code == 201
    published = test_client.post(path + "/actions/publish")
    assert published.status_code == 202
    assert published.get_json()["doi"] == f"10.5072/fakenodo.{deposition['id']}"
    assert published.get_json()["submitted"] is True
    assert test_client.post(path + "/actions/publish").get_json()["doi"] == published.get_json()["doi"]
    assert test_client.get(path).get_json()["doi"] == published.get_json()["doi"]
    assert upload(test_client, deposition["id"], name="new.csv").status_code == 409
    assert test_client.delete(path).status_code == 409


def test_delete_draft_removes_files_and_ids_are_not_reused(test_client):
    deposition = create(test_client)
    file = upload(test_client, deposition["id"]).get_json()
    deleted = test_client.delete(f"{BASE}/{deposition['id']}")
    assert deleted.status_code == 204
    assert deleted.data == b""
    assert test_client.get(BASE).get_json() == []
    assert test_client.get(urlsplit(file["links"]["download"]).path).status_code == 404
    assert create(test_client)["id"] > deposition["id"]


@pytest.mark.parametrize("operation", ["get", "delete", "upload", "publish"])
def test_missing_deposition_returns_404(test_client, operation):
    if operation == "upload":
        response = upload(test_client, 999)
    elif operation == "publish":
        response = test_client.post(f"{BASE}/999/actions/publish")
    else:
        response = getattr(test_client, operation)(f"{BASE}/999")
    assert response.status_code == 404
    assert response.get_json()["status"] == 404


def test_store_survives_new_application(test_client):
    from app import create_app

    deposition = create(test_client)
    restarted = create_app("testing")
    restarted.config["FAKENODO_STORAGE_PATH"] = test_client.application.config["FAKENODO_STORAGE_PATH"]
    assert restarted.test_client().get(f"{BASE}/{deposition['id']}").get_json() == deposition


def test_api_is_available_in_production(monkeypatch):
    """Render has no Zenodo: uploads there get their DOI from Fakenodo in the same service (#62)."""
    from app import create_app

    monkeypatch.setenv("SECRET_KEY", "local-test-only-secret-key")
    application = create_app("production")
    assert any(rule.rule == "/fakenodo/health" for rule in application.url_map.iter_rules())


def test_real_zenodo_client_can_create_upload_publish_and_read_doi(test_client, tmp_path, monkeypatch):
    from app.features.zenodo import services as zenodo

    monkeypatch.setenv("ZENODO_API_URL", "http://localhost" + BASE)
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setattr(zenodo, "uploads_folder_name", lambda: str(tmp_path))

    def transport(method):
        def call(url, **kwargs):
            data = kwargs.get("data", {}).copy()
            for key, file in kwargs.get("files", {}).items():
                data[key] = (BytesIO(file.read()), "results.csv")
            options = {"json": kwargs["json"]} if "json" in kwargs else {"data": data}
            response = test_client.open(urlsplit(url).path, method=method, **options)
            return SimpleNamespace(status_code=response.status_code, json=response.get_json, content=response.data)

        return call

    for method in ["get", "post", "delete"]:
        monkeypatch.setattr(zenodo.requests, method, transport(method.upper()))

    service = zenodo.ZenodoService()
    assert service.test_connection() is True
    assert service.test_full_connection().get_json()["success"] is True
    metadata = SimpleNamespace(
        title="LaLiga", description="Results", publication_type=SimpleNamespace(value="none"), authors=[], tags=""
    )
    dataset = SimpleNamespace(id=1, dataset_type="uvl", ds_meta_data=metadata)
    deposition = service.create_new_deposition(dataset)
    folder = tmp_path / "user_1" / "dataset_1"
    folder.mkdir(parents=True)
    (folder / "results.csv").write_bytes(b"test data")
    model = SimpleNamespace(fm_meta_data=SimpleNamespace(uvl_filename="results.csv"))
    assert service.upload_file(dataset, deposition["id"], model, user=SimpleNamespace(id=1))["filesize"] == 9
    published = service.publish_deposition(deposition["id"])
    assert service.get_doi(deposition["id"]) == published["doi"]


def test_real_zenodo_client_corrects_the_metadata_of_a_published_deposition_keeping_the_doi(
    test_client, tmp_path, monkeypatch
):
    from app.features.zenodo import services as zenodo

    monkeypatch.setenv("ZENODO_API_URL", "http://localhost" + BASE)
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(zenodo, "uploads_folder_name", lambda: str(tmp_path))

    def transport(method):
        def call(url, **kwargs):
            data = kwargs.get("data", {}).copy()
            for key, file in kwargs.get("files", {}).items():
                data[key] = (BytesIO(file.read()), "results.csv")
            options = {"json": kwargs["json"]} if "json" in kwargs else {"data": data}
            response = test_client.open(urlsplit(url).path, method=method, **options)
            return SimpleNamespace(status_code=response.status_code, json=response.get_json, content=response.data)

        return call

    for method in ["get", "post", "put", "delete"]:
        monkeypatch.setattr(zenodo.requests, method, transport(method.upper()))

    def dataset_with(title):
        metadata = SimpleNamespace(
            title=title, description="Results", publication_type=SimpleNamespace(value="none"), authors=[], tags=""
        )
        return SimpleNamespace(id=1, dataset_type="uvl", ds_meta_data=metadata)

    service = zenodo.ZenodoService()
    deposition = service.create_new_deposition(dataset_with("LaLiga"))
    folder = tmp_path / "user_1" / "dataset_1"
    folder.mkdir(parents=True)
    (folder / "results.csv").write_bytes(b"test data")
    model = SimpleNamespace(fm_meta_data=SimpleNamespace(uvl_filename="results.csv"))
    service.upload_file(dataset_with("LaLiga"), deposition["id"], model, user=SimpleNamespace(id=1))
    published = service.publish_deposition(deposition["id"])

    service.update_deposition_metadata(deposition["id"], dataset_with("LaLiga 2024-25"))

    current = service.get_deposition(deposition["id"])
    assert current["metadata"]["title"] == "LaLiga 2024-25"
    assert current["doi"] == published["doi"]
    assert current["submitted"] is True
