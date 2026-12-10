"""A new version of a football dataset, end to end against the local Fakenodo (#35).

The application talks to its own Fakenodo through real HTTP (a local server of the same app), so the
whole flow runs: upload a season, publish it, then publish a new version with other CSV files.
"""

import os
import threading
from io import BytesIO

import pytest
from werkzeug.serving import make_server

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import FootballDataSet

pytestmark = pytest.mark.integration

HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
ROUND_1 = HEADER + "1,2024-08-15,Athletic,Getafe,1,1\n1,2024-08-16,Betis,Girona,2,0\n"
ROUND_2 = HEADER + "2,2024-08-22,Getafe,Betis,0,1\n2,2024-08-23,Girona,Athletic,3,2\n"
ROUND_1_FIXED = HEADER + "1,2024-08-15,Athletic,Getafe,2,1\n1,2024-08-16,Betis,Girona,2,0\n"


@pytest.fixture
def local_fakenodo(test_client, tmp_path, monkeypatch):
    application = test_client.application
    monkeypatch.setitem(application.config, "FAKENODO_STORAGE_PATH", tmp_path / "fakenodo.sqlite3")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path) + os.sep)
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    server = make_server("127.0.0.1", 0, application, threaded=True)
    monkeypatch.setenv("ZENODO_API_URL", f"http://127.0.0.1:{server.server_port}/fakenodo/api/deposit/depositions")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield tmp_path
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _sign_up(test_client, email="owner@example.com"):
    response = test_client.post(
        "/signup/", data={"email": email, "password": "testpass", "name": "Olivia", "surname": "Owner"}
    )
    assert response.status_code in (302, 303)


def _published_season(test_client, files=(("ida.csv", ROUND_1),)):
    """Upload a football dataset of the signed-up user; it is published in Fakenodo. Returns its id."""
    names = []
    for name, content in files:
        uploaded = test_client.post("/dataset/file/upload", data={"file": (BytesIO(content.encode()), name)})
        assert uploaded.status_code == 200, uploaded.get_json()
        names.append(uploaded.get_json()["filename"])
    data = {
        "dataset_type": "football",
        "title": "LaLiga 2024-25",
        "desc": "Resultados de la temporada en curso",
        "competition": "LaLiga",
        "country": "España",
        "season": "2024-25",
        "number_of_teams": "4",
        "data_source": "openfootball",
        **{f"results_files-{i}-filename": name for i, name in enumerate(names)},
    }
    response = test_client.post("/dataset/upload", data=data)
    assert response.status_code == 200, response.get_json()
    dataset = FootballDataSet.query.order_by(FootballDataSet.id.desc()).first()
    assert dataset.ds_meta_data.dataset_doi
    return dataset.id


def _new_version(test_client, dataset_id, files=(), remove=()):
    data = {"files": [(BytesIO(content.encode()), name) for name, content in files], "remove": list(remove)}
    return test_client.post(
        f"/dataset/{dataset_id}/new-version", data=data, content_type="multipart/form-data", follow_redirects=False
    )


def _folder(root, dataset):
    return (
        root
        / "uploads"
        / f"user_{dataset.user_id}"
        / f"dataset_{dataset.id}"
        / f"v{dataset.ds_meta_data.version_major}"
    )


def test_a_new_version_has_a_new_doi_shares_the_concept_and_the_previous_one_keeps_its_files(
    test_client, local_fakenodo
):
    _sign_up(test_client)
    first_id = _published_season(test_client)

    response = _new_version(test_client, first_id, files=[("vuelta.csv", ROUND_2)])

    assert response.status_code == 302, response.get_data(as_text=True)
    first = FootballDataSet.query.get(first_id)
    second = FootballDataSet.query.filter(FootballDataSet.id != first_id).one()
    old, new = first.ds_meta_data, second.ds_meta_data
    assert response.headers["Location"].endswith(f"/doi/{new.dataset_doi}/")

    # New DOI and deposition, same concept, next major version.
    assert new.dataset_doi != old.dataset_doi and new.deposition_id != old.deposition_id
    assert (new.concept_rec_id, new.dataset_concept_doi) == (old.concept_rec_id, old.dataset_concept_doi)
    assert (old.version_label(), new.version_label()) == ("v1.0", "v2.0")
    assert [d.id for d in first.versions()] == [first_id, second.id]
    assert second.is_latest_version() and not first.is_latest_version()

    # Each version keeps its own files, on disk and in Fakenodo.
    assert sorted(os.listdir(_folder(local_fakenodo, first))) == ["ida.csv"]
    assert sorted(os.listdir(_folder(local_fakenodo, second))) == ["ida.csv", "vuelta.csv"]
    assert sorted(f.name for f in second.files()) == ["ida.csv", "vuelta.csv"]
    old_record = test_client.get(f"/fakenodo/api/deposit/depositions/{old.deposition_id}").get_json()
    new_record = test_client.get(f"/fakenodo/api/deposit/depositions/{new.deposition_id}").get_json()
    assert [f["filename"] for f in old_record["files"]] == ["ida.csv"]
    assert sorted(f["filename"] for f in new_record["files"]) == ["ida.csv", "vuelta.csv"]
    assert new_record["doi"] == new.dataset_doi

    # The metrics follow the files of the new version, and both DOIs keep opening their own version.
    # (Read again: the requests above end the session that loaded ``first`` and ``second``.)
    matches = {d.id: d.ds_meta_data.ds_metrics.number_of_matches for d in FootballDataSet.query.all()}
    assert (matches[second.id], matches[first_id]) == (4, 2)
    assert "v1.0" in test_client.get(f"/doi/{old.dataset_doi}/").get_data(as_text=True)
    assert "v2.0" in test_client.get(f"/doi/{new.dataset_doi}/").get_data(as_text=True)


def test_a_file_can_be_replaced_and_another_removed(test_client, local_fakenodo):
    _sign_up(test_client)
    first_id = _published_season(test_client, files=[("ida.csv", ROUND_1), ("vuelta.csv", ROUND_2)])

    response = _new_version(test_client, first_id, files=[("ida.csv", ROUND_1_FIXED)], remove=["vuelta.csv"])

    assert response.status_code == 302, response.get_data(as_text=True)
    first = FootballDataSet.query.get(first_id)
    second = FootballDataSet.query.filter(FootballDataSet.id != first_id).one()
    assert sorted(os.listdir(_folder(local_fakenodo, second))) == ["ida.csv"]
    assert (_folder(local_fakenodo, second) / "ida.csv").read_text() == ROUND_1_FIXED
    # The previous version still has both files, with the old result.
    assert sorted(os.listdir(_folder(local_fakenodo, first))) == ["ida.csv", "vuelta.csv"]
    assert (_folder(local_fakenodo, first) / "ida.csv").read_text() == ROUND_1
    record = test_client.get(f"/fakenodo/api/deposit/depositions/{second.ds_meta_data.deposition_id}").get_json()
    assert [f["filename"] for f in record["files"]] == ["ida.csv"]


def test_the_owner_sees_the_new_version_button_and_form(test_client, local_fakenodo):
    _sign_up(test_client)
    dataset_id = _published_season(test_client)
    doi = FootballDataSet.query.get(dataset_id).ds_meta_data.dataset_doi

    assert f"/dataset/{dataset_id}/new-version" in test_client.get(f"/doi/{doi}/").get_data(as_text=True)
    form = test_client.get(f"/dataset/{dataset_id}/new-version")
    assert form.status_code == 200
    html = form.get_data(as_text=True)
    assert 'name="remove" value="ida.csv"' in html and "v2.0" in html


def test_a_new_version_without_changes_or_with_an_invalid_csv_is_rejected_and_nothing_is_stored(
    test_client, local_fakenodo
):
    _sign_up(test_client)
    dataset_id = _published_season(test_client)

    unchanged = _new_version(test_client, dataset_id, files=[("ida.csv", ROUND_1)])
    invalid = _new_version(test_client, dataset_id, files=[("vuelta.csv", HEADER + "2,2024-08-22,Getafe,Betis,x,1\n")])
    # The same match in two files is caught by the validation of the whole set (#18).
    duplicated = _new_version(test_client, dataset_id, files=[("copia.csv", ROUND_1)])

    assert unchanged.status_code == 400 and "Nothing changes" in unchanged.get_data(as_text=True)
    assert invalid.status_code == 400 and "vuelta.csv" in invalid.get_data(as_text=True)
    assert duplicated.status_code == 400
    assert FootballDataSet.query.count() == 1
    # Fakenodo is left with no draft: a later new version can still be opened.
    assert _new_version(test_client, dataset_id, files=[("vuelta.csv", ROUND_2)]).status_code == 302


def test_only_the_owner_and_only_from_the_latest_version(test_client, local_fakenodo):
    _sign_up(test_client)
    first_id = _published_season(test_client)
    assert _new_version(test_client, first_id, files=[("vuelta.csv", ROUND_2)]).status_code == 302

    # The first version is no longer the latest one.
    assert _new_version(test_client, first_id, files=[("otra.csv", ROUND_2)]).status_code == 409
    assert test_client.get(f"/dataset/{first_id}/new-version").status_code == 409

    test_client.get("/logout")
    _sign_up(test_client, email="other@example.com")
    latest = FootballDataSet.query.filter(FootballDataSet.id != first_id).one()
    assert test_client.get(f"/dataset/{latest.id}/new-version").status_code == 403
    assert _new_version(test_client, latest.id, files=[("otra.csv", ROUND_2)]).status_code == 403
    assert UserRepository().get_by_email("other@example.com") is not None


def test_anonymous_visitors_are_sent_to_the_login_form(test_client):
    response = test_client.get("/dataset/1/new-version")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("failing_move", [1, 2], ids=["first-file", "after-moving-one"])
def test_a_file_that_cannot_be_written_leaves_no_version_in_the_hub(
    test_client, local_fakenodo, monkeypatch, failing_move
):
    from app.features.dataset import versioning

    _sign_up(test_client)
    first_id = _published_season(test_client)
    real_move, calls = versioning.shutil.move, []

    def move(source, target):
        calls.append(target)
        if len(calls) == failing_move:
            raise OSError(28, "No space left on device")
        return real_move(source, target)

    monkeypatch.setattr(versioning.shutil, "move", move)
    response = _new_version(test_client, first_id, files=[("vuelta.csv", ROUND_2)])
    monkeypatch.undo()

    # A controlled error that says the deposition was published, and nothing committed in the hub.
    assert response.status_code == 500
    body = response.get_data(as_text=True)
    assert "could not be stored in the hub" in body and "10.5072/fakenodo." in body
    assert [d.id for d in FootballDataSet.query.all()] == [first_id]
    first = FootballDataSet.query.get(first_id)
    assert first.is_latest_version() and first.ds_meta_data.version_label() == "v1.0"
    # The folder of the failed version is gone; the previous one keeps its files.
    user_folder = local_fakenodo / "uploads" / f"user_{first.user_id}"
    assert sorted(os.listdir(user_folder)) == [f"dataset_{first_id}"]
    assert sorted(os.listdir(_folder(local_fakenodo, first))) == ["ida.csv"]
    assert test_client.get(f"/dataset/{first_id}/new-version").status_code == 200
