"""Where the files of a dataset live: one folder per major version (#34). No app, no database."""

import os
from types import SimpleNamespace

import pytest

from app.features.dataset import storage

pytestmark = pytest.mark.unit


def _dataset(dataset_id=7, user_id=3, major=1):
    return SimpleNamespace(id=dataset_id, user_id=user_id, ds_meta_data=SimpleNamespace(version_major=major))


def _write(folder, name, content="x"):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "w") as target:
        target.write(content)


@pytest.fixture
def uploads(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    return tmp_path / "uploads"


def test_new_files_go_to_the_folder_of_the_major_version(uploads):
    assert storage.version_folder(_dataset()) == str(uploads / "user_3" / "dataset_7" / "v1")
    assert storage.version_folder(_dataset(major=2)) == str(uploads / "user_3" / "dataset_7" / "v2")


def test_the_owner_can_be_given_apart_from_the_dataset(uploads):
    assert storage.version_folder(_dataset(), user_id=9) == str(uploads / "user_9" / "dataset_7" / "v1")


@pytest.mark.parametrize("meta", [None, SimpleNamespace(version_major=None), SimpleNamespace(version_major=0)])
def test_a_dataset_without_a_valid_version_is_version_one(meta):
    assert storage.version_major(SimpleNamespace(id=1, user_id=1, ds_meta_data=meta)) == 1


def test_another_uploads_root_can_be_given(tmp_path):
    root = str(tmp_path / "elsewhere")
    assert storage.version_folder(_dataset(), root=root) == os.path.join(root, "user_3", "dataset_7", "v1")


def test_files_are_read_from_the_version_folder(uploads):
    folder = uploads / "user_3" / "dataset_7" / "v2"
    _write(folder, "ida.csv")
    assert storage.files_folder(_dataset(major=2)) == str(folder)


def test_files_of_before_34_are_read_from_the_dataset_folder(uploads):
    legacy = uploads / "user_3" / "dataset_7"
    _write(legacy, "ida.csv")
    assert storage.files_folder(_dataset()) == str(legacy)


def test_with_no_files_yet_the_version_folder_is_used(uploads):
    assert storage.files_folder(_dataset()) == str(uploads / "user_3" / "dataset_7" / "v1")


def test_the_version_folder_wins_over_the_old_files(uploads):
    root = uploads / "user_3" / "dataset_7"
    _write(root, "old.csv")
    _write(root / "v1", "new.csv")
    assert storage.files_folder(_dataset()) == str(root / "v1")


def test_each_version_keeps_its_own_files(uploads):
    root = uploads / "user_3" / "dataset_7"
    _write(root / "v1", "ida.csv", "first")
    _write(root / "v2", "ida.csv", "second")
    assert open(os.path.join(storage.files_folder(_dataset(major=1)), "ida.csv")).read() == "first"
    assert open(os.path.join(storage.files_folder(_dataset(major=2)), "ida.csv")).read() == "second"


def test_old_files_are_moved_into_the_version_folder(uploads):
    root = uploads / "user_3" / "dataset_7"
    _write(root, "ida.csv", "a")
    _write(root, "vuelta.csv", "b")

    assert storage.move_legacy_files(_dataset()) == 2

    assert sorted(os.listdir(root)) == ["v1"]
    assert sorted(os.listdir(root / "v1")) == ["ida.csv", "vuelta.csv"]
    assert storage.files_folder(_dataset()) == str(root / "v1")


def test_moving_twice_or_with_nothing_to_move_does_nothing(uploads):
    root = uploads / "user_3" / "dataset_7"
    _write(root / "v1", "ida.csv")
    assert storage.move_legacy_files(_dataset()) == 0
    assert storage.move_legacy_files(_dataset(dataset_id=99)) == 0
    assert os.listdir(root / "v1") == ["ida.csv"]
