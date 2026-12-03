import sqlite3
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from urllib.parse import urlsplit

import pytest

BASE = "/fakenodo/api/deposit/depositions"
pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated_store(test_client, tmp_path, monkeypatch):
    path = tmp_path / "versions.sqlite3"
    monkeypatch.setitem(test_client.application.config, "FAKENODO_STORAGE_PATH", path)
    return path


def publish_initial(client):
    draft = client.post(BASE, json={"metadata": {"title": "Original"}}).get_json()
    url = f"{BASE}/{draft['id']}"
    assert client.post(url + "/files", data={"file": (BytesIO(b"original"), "results.csv")}).status_code == 201
    response = client.post(url + "/actions/publish")
    assert response.status_code == 202
    return response.get_json()


def next_draft(client, published):
    response = client.post(urlsplit(published["links"]["newversion"]).path)
    assert response.status_code == 201
    return client.get(urlsplit(response.get_json()["links"]["latest_draft"]).path).get_json()


def replace_file(client, draft, content=b"new results"):
    file = draft["files"][0]
    url = f"{BASE}/{draft['id']}/files"
    assert client.delete(f"{url}/{file['id']}").status_code == 204
    assert client.post(url, data={"file": (BytesIO(content), file["filename"])}).status_code == 201


def test_edit_metadata_preserves_record_doi_concept_and_files(test_client):
    original = publish_initial(test_client)
    url = f"{BASE}/{original['id']}"
    assert test_client.put(url, json={"metadata": {"title": "Corrected"}}).status_code == 409
    assert test_client.post(url + "/actions/edit").status_code == 201
    updated = test_client.put(url, json={"metadata": {"title": "Corrected"}})
    assert updated.status_code == 200
    published = test_client.post(url + "/actions/publish").get_json()
    assert published["metadata"] == {"title": "Corrected"}
    for key in ["id", "doi", "conceptrecid", "conceptdoi", "files"]:
        assert published[key] == original[key]
    assert published["state"] == "done"
    assert len(test_client.get(BASE).get_json()) == 1


def test_discard_restores_published_metadata_and_keeps_doi(test_client):
    original = publish_initial(test_client)
    url = f"{BASE}/{original['id']}"
    test_client.post(url + "/actions/edit")
    test_client.put(url, json={"metadata": {"title": "Unsaved"}})
    discarded = test_client.post(url + "/actions/discard")
    assert discarded.status_code == 201
    assert discarded.get_json() == original
    assert test_client.post(url + "/actions/discard").status_code == 409


def test_published_files_remain_locked_during_metadata_edit(test_client):
    original = publish_initial(test_client)
    url = f"{BASE}/{original['id']}"
    test_client.post(url + "/actions/edit")
    assert test_client.delete(f"{url}/files/{original['files'][0]['id']}").status_code == 409
    assert test_client.post(url + "/files", data={"file": (BytesIO(b"x"), "new.csv")}).status_code == 409
    assert test_client.post(url + "/actions/newversion").status_code == 409


def test_new_version_preserves_old_files_and_shares_concept_doi(test_client):
    original = publish_initial(test_client)
    draft = next_draft(test_client, original)
    assert draft["id"] != original["id"]
    assert draft["doi"] is None
    assert draft["conceptrecid"] == original["conceptrecid"]
    assert draft["conceptdoi"] == original["conceptdoi"]
    assert draft["metadata"] == original["metadata"]
    assert draft["files"][0]["id"] != original["files"][0]["id"]
    replace_file(test_client, draft)
    response = test_client.post(f"{BASE}/{draft['id']}/actions/publish")
    assert response.status_code == 202
    newer = response.get_json()
    assert newer["doi"] != original["doi"]
    assert newer["conceptdoi"] == original["conceptdoi"]
    assert newer["conceptrecid"] == original["conceptrecid"]
    old = test_client.get(f"{BASE}/{original['id']}").get_json()
    assert old["doi"] == original["doi"]
    assert old["metadata"] == original["metadata"]
    assert test_client.get(urlsplit(old["files"][0]["links"]["download"]).path).data == b"original"
    assert test_client.get(urlsplit(newer["files"][0]["links"]["download"]).path).data == b"new results"
    assert test_client.post(f"{BASE}/{original['id']}/actions/newversion").status_code == 409


def test_repeated_newversion_reuses_one_draft_even_concurrently(test_client):
    original = publish_initial(test_client)
    application = test_client.application
    path = urlsplit(original["links"]["newversion"]).path

    def create_draft(_):
        with application.test_client() as client:
            response = client.post(path)
            assert response.status_code == 201
            return response.get_json()["links"]["latest_draft"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        links = list(pool.map(create_draft, range(2)))
    assert links[0] == links[1]
    assert len(test_client.get(BASE).get_json()) == 2


def test_metadata_only_new_version_is_rejected_until_files_change(test_client):
    original = publish_initial(test_client)
    draft = next_draft(test_client, original)
    url = f"{BASE}/{draft['id']}"
    assert test_client.put(url, json={"metadata": {"title": "Only metadata"}}).status_code == 200
    assert test_client.post(url + "/actions/publish").status_code == 409
    replace_file(test_client, draft)
    assert test_client.post(url + "/actions/publish").status_code == 202


def test_deleted_version_draft_can_be_created_again(test_client):
    original = publish_initial(test_client)
    first = next_draft(test_client, original)
    assert test_client.delete(f"{BASE}/{first['id']}").status_code == 204
    second = next_draft(test_client, original)
    assert second["id"] > first["id"]
    assert second["conceptrecid"] == original["conceptrecid"]


def test_third_version_keeps_common_concept_and_can_remove_files(test_client):
    first = publish_initial(test_client)
    second_draft = next_draft(test_client, first)
    second_url = f"{BASE}/{second_draft['id']}"
    assert test_client.post(second_url + "/files", data={"file": (BytesIO(b"extra"), "extra.csv")}).status_code == 201
    second = test_client.post(second_url + "/actions/publish").get_json()
    third = next_draft(test_client, second)
    extra = next(file for file in third["files"] if file["filename"] == "extra.csv")
    assert test_client.delete(f"{BASE}/{third['id']}/files/{extra['id']}").status_code == 204
    third = test_client.post(f"{BASE}/{third['id']}/actions/publish").get_json()
    assert len({record["doi"] for record in [first, second, third]}) == 3
    assert len({record["conceptdoi"] for record in [first, second, third]}) == 1
    assert len({record["conceptrecid"] for record in [first, second, third]}) == 1


def test_draft_updates_without_unlock_and_cannot_create_version(test_client):
    draft = test_client.post(BASE, json={}).get_json()
    url = f"{BASE}/{draft['id']}"
    assert test_client.put(url, json={"metadata": {"title": "Draft"}}).status_code == 200
    assert test_client.post(url + "/actions/newversion").status_code == 409
    assert test_client.post(url + "/actions/edit").status_code == 409
    assert test_client.post(url + "/actions/discard").status_code == 409


@pytest.mark.parametrize("payload", [None, [], {}, {"metadata": None}, {"metadata": []}])
def test_invalid_metadata_payload_is_not_applied(test_client, payload):
    original = publish_initial(test_client)
    url = f"{BASE}/{original['id']}"
    test_client.post(url + "/actions/edit")
    response = test_client.put(url, json=payload)
    assert response.status_code == 400
    assert response.get_json()["status"] == 400
    assert test_client.get(url).get_json()["metadata"] == original["metadata"]


@pytest.mark.parametrize("action", ["edit", "discard", "newversion"])
def test_missing_version_actions_return_json_404(test_client, action):
    response = test_client.post(f"{BASE}/999/actions/{action}")
    assert response.status_code == 404
    assert response.get_json()["status"] == 404


def test_delete_file_is_scoped_to_its_draft(test_client):
    first = publish_initial(test_client)
    draft = next_draft(test_client, first)
    file_id = first["files"][0]["id"]
    assert test_client.delete(f"{BASE}/{draft['id']}/files/{file_id}").status_code == 404
    assert test_client.delete(f"{BASE}/999/files/{file_id}").status_code == 404
    assert test_client.put(f"{BASE}/999", json={"metadata": {}}).status_code == 404


def test_upgrade_legacy_store_preserves_files_doi_and_metadata(test_client, isolated_store):
    with sqlite3.connect(isolated_store) as connection:
        connection.executescript(
            "CREATE TABLE depositions (id INTEGER PRIMARY KEY AUTOINCREMENT, metadata TEXT NOT NULL, "
            "doi TEXT, created TEXT NOT NULL DEFAULT '2026-11-29T00:00:00Z');"
            "CREATE TABLE deposition_files (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "deposition_id INTEGER REFERENCES depositions(id) ON DELETE CASCADE, "
            "filename TEXT NOT NULL, content BLOB NOT NULL, UNIQUE(deposition_id, filename));"
        )
        connection.execute(
            "INSERT INTO depositions(metadata, doi) VALUES (?, ?)", ('{"title":"Legacy"}', "10.5072/fakenodo.1")
        )
        connection.execute(
            "INSERT INTO deposition_files(deposition_id, filename, content) VALUES (1, ?, ?)", ("old.csv", b"old")
        )
    legacy = test_client.get(f"{BASE}/1").get_json()
    assert legacy["doi"] == "10.5072/fakenodo.1"
    assert legacy["metadata"]["title"] == "Legacy"
    assert legacy["conceptrecid"] == "1"
    assert test_client.get(urlsplit(legacy["files"][0]["links"]["download"]).path).data == b"old"
    assert next_draft(test_client, legacy)["conceptdoi"] == legacy["conceptdoi"]
