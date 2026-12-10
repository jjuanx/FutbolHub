"""Partial publication must retain every local CSV and never invent a DOI (#57)."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset import storage
from app.features.dataset.models import FootballDataSet
from app.features.dataset.services import DataSetService

pytestmark = pytest.mark.service

HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
FILES = {
    "ida.csv": HEADER + "1,2024-08-15,A,B,1,0\n1,2024-08-16,C,D,0,0\n",
    "vuelta.csv": HEADER + "2,2024-08-22,A,C,2,1\n2,2024-08-23,B,D,1,1\n",
}
ZENODO = "app.features.zenodo.services.ZenodoService"


@pytest.fixture
def upload_case(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    temp = tmp_path / "temp"
    temp.mkdir()
    for name, content in FILES.items():
        (temp / name).write_text(content, encoding="utf-8")
    form = SimpleNamespace(
        results_files=[SimpleNamespace(filename=SimpleNamespace(data=name)) for name in FILES],
        get_dsmetadata=lambda: {"title": "Partial season", "description": "Two rounds", "tags": "football"},
        get_authors=lambda: [],
        **{
            key: SimpleNamespace(data=value)
            for key, value in {
                "competition": "Test league",
                "country": "España",
                "season": "2024-25",
                "number_of_teams": "4",
                "data_source": "Fictional results",
            }.items()
        },
    )
    with test_app.app_context():
        owner = UserRepository().create(email="sync-owner@example.com", password="testpass")
        user = SimpleNamespace(
            id=owner.id,
            profile=SimpleNamespace(name="Test", surname="Owner", affiliation=None, orcid=None),
            temp_folder=lambda: str(temp),
        )
        yield form, user, temp


@pytest.mark.parametrize("stage", ["second-file", "publish", "read-published-doi"])
def test_a_failure_after_opening_the_deposition_keeps_both_local_files_without_a_doi(upload_case, stage, caplog):
    form, user, temp = upload_case
    sentinel = "sentinel-sync-token-never-log"
    failure = RuntimeError(f"transport?access_token={sentinel}")
    with (
        patch(f"{ZENODO}.create_new_deposition", return_value={"id": 7, "conceptrecid": "6"}) as create,
        patch(f"{ZENODO}.upload_dataset_file", side_effect=[{}, failure] if stage == "second-file" else None) as upload,
        patch(f"{ZENODO}.publish_deposition", side_effect=failure if stage == "publish" else None) as publish,
        patch(f"{ZENODO}.get_deposition", side_effect=failure if stage == "read-published-doi" else None) as get,
    ):
        result = DataSetService().upload_football_dataset(form, user)

    assert result["status"] == "partial"
    dataset = FootballDataSet.query.one()
    assert result["dataset_id"] == dataset.id
    metadata = dataset.ds_meta_data
    assert (metadata.deposition_id, metadata.concept_rec_id) == (7, 6)
    assert metadata.dataset_doi is None and metadata.dataset_concept_doi is None
    assert {file.name for file in dataset.files()} == set(FILES)
    folder = storage.files_folder(dataset)
    for name, content in FILES.items():
        with open(f"{folder}/{name}", "rb") as saved:
            assert saved.read() == content.encode()
    assert not temp.exists()
    create.assert_called_once()
    assert [call.args[2] for call in upload.call_args_list] == list(FILES)
    if stage == "second-file":
        publish.assert_not_called()
        get.assert_not_called()
    elif stage == "publish":
        publish.assert_called_once_with(7)
        get.assert_not_called()
    else:
        publish.assert_called_once_with(7)
        get.assert_called_once_with(7)
    assert sentinel not in caplog.text and sentinel not in str(result)
