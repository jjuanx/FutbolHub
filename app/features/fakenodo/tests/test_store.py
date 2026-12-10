"""Direct store contracts: real temporary SQLite, no HTTP and no application MariaDB (#57)."""

import hashlib

import pytest
from flask import Flask
from werkzeug.exceptions import Conflict, NotFound

from app.features.fakenodo.services import DepositionStore

pytestmark = pytest.mark.repository


@pytest.fixture
def store(tmp_path):
    application = Flask(__name__)
    application.config["FAKENODO_STORAGE_PATH"] = tmp_path / "store.sqlite3"
    with application.app_context():
        yield DepositionStore()


def published(store):
    draft = store.create({"title": "Original season"})
    store.upload(draft["id"], "round.csv", b"original bytes")
    return store.publish(draft["id"])


def test_a_draft_survives_a_new_store_instance_with_its_metadata(store):
    metadata = {"title": "Liga", "creators": [{"name": "Manuel"}]}
    draft = store.create(metadata)

    restored = DepositionStore().get(draft["id"])

    assert restored["metadata"] == metadata
    assert restored["doi"] is None and restored["submitted"] is False
    assert restored["conceptrecid"] == str(draft["id"])
    assert store.list() == [restored]


def test_upload_preserves_binary_bytes_and_reports_their_size_and_checksum(store):
    draft = store.create({})
    content = b"\x00\xff\r\nCSV bytes\n"
    file = store.upload(draft["id"], "results.csv", content)

    assert store.download(draft["id"], file["id"]) == ("results.csv", content)
    assert file["filesize"] == len(content)
    assert file["checksum"] == "md5:" + hashlib.md5(content, usedforsecurity=False).hexdigest()


def test_duplicate_name_does_not_replace_bytes_or_poison_the_next_transaction(store):
    draft = store.create({})
    original = store.upload(draft["id"], "round.csv", b"original")
    with pytest.raises(Conflict):
        store.upload(draft["id"], "round.csv", b"replacement")

    store.upload(draft["id"], "another.csv", b"another")

    assert store.download(draft["id"], original["id"]) == ("round.csv", b"original")
    assert len(store.get(draft["id"])["files"]) == 2


def test_empty_draft_cannot_be_published_and_can_be_completed_afterwards(store):
    draft = store.create({})
    with pytest.raises(Conflict):
        store.publish(draft["id"])
    assert store.get(draft["id"])["doi"] is None

    store.upload(draft["id"], "round.csv", b"results")
    assert store.publish(draft["id"])["submitted"] is True


def test_repeating_publish_keeps_the_same_doi_and_one_record(store):
    first = published(store)
    assert store.publish(first["id"]) == first
    assert len(store.list()) == 1


@pytest.mark.parametrize("editing", [False, True], ids=["published", "editing-metadata"])
@pytest.mark.parametrize("operation", ["upload", "delete_file", "delete"])
def test_published_files_are_immutable_even_while_metadata_is_unlocked(store, operation, editing):
    original = published(store)
    if editing:
        store.edit(original["id"])
    actions = {
        "upload": lambda: store.upload(original["id"], "extra.csv", b"extra"),
        "delete_file": lambda: store.delete_file(original["id"], original["files"][0]["id"]),
        "delete": lambda: store.delete(original["id"]),
    }

    with pytest.raises(Conflict):
        actions[operation]()

    assert store.get(original["id"])["files"] == original["files"]
    assert store.download(original["id"], original["files"][0]["id"])[1] == b"original bytes"


def test_new_version_has_its_own_files_and_keeps_the_previous_version_intact(store):
    original = published(store)
    draft = store.get(store.new_version(original["id"])["latest_draft_id"])
    assert draft["id"] != original["id"] and draft["doi"] is None
    assert draft["files"][0]["id"] != original["files"][0]["id"]
    assert store.download(draft["id"], draft["files"][0]["id"])[1] == b"original bytes"

    store.delete_file(draft["id"], draft["files"][0]["id"])
    store.upload(draft["id"], "round.csv", b"changed results")
    newer = store.publish(draft["id"])

    assert newer["doi"] != original["doi"]
    assert (newer["conceptrecid"], newer["conceptdoi"]) == (original["conceptrecid"], original["conceptdoi"])
    assert store.get(original["id"]) == original | {"latest_draft_id": newer["id"]}
    assert store.download(original["id"], original["files"][0]["id"])[1] == b"original bytes"


def test_repeating_new_version_reuses_the_existing_draft(store):
    original = published(store)
    first = store.new_version(original["id"])["latest_draft_id"]
    second = store.new_version(original["id"])["latest_draft_id"]
    assert first == second != original["id"]
    assert len(store.list()) == 2


def test_unchanged_new_version_is_rejected_but_its_draft_can_be_discarded_and_recreated(store):
    original = published(store)
    draft_id = store.new_version(original["id"])["latest_draft_id"]
    with pytest.raises(Conflict):
        store.publish(draft_id)
    store.delete(draft_id)

    replacement_id = store.new_version(original["id"])["latest_draft_id"]

    assert replacement_id > draft_id
    assert store.get(original["id"]) == original | {"latest_draft_id": replacement_id}


def test_a_file_cannot_be_deleted_through_another_deposition(store):
    first, second = store.create({}), store.create({})
    file = store.upload(first["id"], "same.csv", b"first")
    with pytest.raises(NotFound):
        store.delete_file(second["id"], file["id"])
    assert store.download(first["id"], file["id"]) == ("same.csv", b"first")


def test_deleting_a_draft_removes_its_files_without_reusing_its_id(store):
    draft = store.create({})
    file = store.upload(draft["id"], "round.csv", b"results")
    store.delete(draft["id"])
    with pytest.raises(NotFound):
        store.get(draft["id"])
    with pytest.raises(NotFound):
        store.download(draft["id"], file["id"])
    assert store.create({})["id"] > draft["id"]


def test_discarding_metadata_restores_the_published_snapshot_without_changing_files(store):
    original = published(store)
    store.edit(original["id"])
    store.update_metadata(original["id"], {"title": "Unpublished title"})
    assert store.discard(original["id"]) == original


@pytest.mark.parametrize("operation", ["get", "publish", "delete", "new_version"])
def test_unknown_depositions_are_not_found_and_leave_no_record(store, operation):
    with pytest.raises(NotFound):
        getattr(store, operation)(999)
    assert store.list() == []
