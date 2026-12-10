"""Rules of a new version of a football dataset (#35): which files it has and who can publish it.

No app and no database: the dataset is a plain object.
"""

from types import SimpleNamespace

import pytest

from app.features.dataset import versioning
from app.features.dataset.versioning import NewVersionError, check_can_publish_new_version, next_files

pytestmark = pytest.mark.unit

CURRENT = {"ida.csv": b"a", "vuelta.csv": b"b"}


def _dataset(dataset_type="football", user_id=1, published=True, latest=True):
    meta = SimpleNamespace(
        deposition_id=10 if published else None,
        dataset_doi="10.5072/fakenodo.10" if published else None,
        concept_rec_id=9 if published else None,
    )
    return SimpleNamespace(
        dataset_type=dataset_type, user_id=user_id, ds_meta_data=meta, is_latest_version=lambda: latest
    )


OWNER = SimpleNamespace(id=1)


# --------------------------------------------------------------------------
# The files of the new version
# --------------------------------------------------------------------------


def test_an_uploaded_file_with_a_new_name_is_added():
    assert next_files(CURRENT, [("jornada3.csv", b"c")], []) == {**CURRENT, "jornada3.csv": b"c"}


def test_an_uploaded_file_with_the_name_of_a_current_one_replaces_it():
    assert next_files(CURRENT, [("vuelta.csv", b"new")], []) == {"ida.csv": b"a", "vuelta.csv": b"new"}


def test_a_ticked_file_is_removed():
    assert next_files(CURRENT, [], ["vuelta.csv"]) == {"ida.csv": b"a"}


def test_files_can_be_added_replaced_and_removed_at_once():
    result = next_files(CURRENT, [("ida.csv", b"A"), ("extra.csv", b"x")], ["vuelta.csv"])
    assert result == {"ida.csv": b"A", "extra.csv": b"x"}


def test_a_file_removed_and_uploaded_again_is_a_replacement():
    assert next_files(CURRENT, [("vuelta.csv", b"new")], ["vuelta.csv"])["vuelta.csv"] == b"new"


def test_the_path_of_an_uploaded_file_is_dropped():
    assert "jornada3.csv" in next_files(CURRENT, [("../../etc/jornada3.csv", b"c")], [])
    assert "jornada4.csv" in next_files(CURRENT, [("C:\\datos\\jornada4.csv", b"d")], [])


def test_the_current_files_are_not_changed():
    current = dict(CURRENT)
    next_files(current, [("ida.csv", b"A")], ["vuelta.csv"])
    assert current == CURRENT


@pytest.mark.parametrize(
    "uploads, remove, message",
    [
        ([], [], "Nothing changes"),
        ([("ida.csv", b"a")], [], "Nothing changes"),
        ([], ["ida.csv", "vuelta.csv"], "at least one CSV"),
        ([], ["other.csv"], "not part of the dataset"),
        ([("notes.txt", b"x")], [], "Only CSV files"),
        ([(".hidden.csv", b"x")], [], "Only CSV files"),
        ([("", b"x")], [], "Only CSV files"),
        ([("a.csv", b"1"), ("a.csv", b"2")], [], "uploaded twice"),
        ([("x" * 117 + ".csv", b"1")], [], "too long"),
    ],
)
def test_a_new_version_that_is_not_valid_is_rejected(uploads, remove, message):
    with pytest.raises(NewVersionError, match=message) as error:
        next_files(CURRENT, uploads, remove)
    assert error.value.code == 400


def test_a_file_of_120_characters_is_accepted():
    name = "x" * 116 + ".csv"
    assert name in next_files(CURRENT, [(name, b"1")], [])


def test_a_file_too_large_is_rejected(monkeypatch):
    monkeypatch.setattr(versioning, "MAX_VERSION_CSV_SIZE", 3)
    with pytest.raises(NewVersionError, match="too large"):
        next_files(CURRENT, [("big.csv", b"1234")], [])


# --------------------------------------------------------------------------
# Who can publish a new version, and of what
# --------------------------------------------------------------------------


def test_the_owner_can_publish_a_new_version_of_the_latest_published_football_dataset():
    check_can_publish_new_version(_dataset(), OWNER)


@pytest.mark.parametrize(
    "dataset, user, code",
    [
        (_dataset(dataset_type="uvl"), OWNER, 400),
        (_dataset(), SimpleNamespace(id=2), 403),
        (_dataset(), None, 403),
        (_dataset(published=False), OWNER, 409),
        (_dataset(latest=False), OWNER, 409),
    ],
    ids=["uvl", "another-user", "anonymous", "not-published", "not-the-latest"],
)
def test_a_new_version_is_refused(dataset, user, code):
    with pytest.raises(NewVersionError) as error:
        check_can_publish_new_version(dataset, user)
    assert error.value.code == code
