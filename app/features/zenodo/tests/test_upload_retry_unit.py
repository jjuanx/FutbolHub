"""Explicit transport retries reuse a file; they do not retry an entire dataset upload (#57)."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("failure", ["http-error", "connection-lost"])
def test_an_explicit_file_retry_sends_the_same_bytes_and_closes_both_file_handles(tmp_path, failure):
    path = tmp_path / "round.csv"
    original = b"jornada,fecha\n1,2024-08-15\n"
    path.write_bytes(original)
    # No Flask context, repository or MariaDB: this method only needs the endpoint and parameters.
    service = object.__new__(ZenodoService)
    service.ZENODO_API_URL = "http://fakenodo.invalid/api/deposit/depositions"
    service.params = {"access_token": None}
    calls = []

    def post(url, **kwargs):
        handle = kwargs["files"]["file"]
        calls.append((url, kwargs["data"]["name"], handle.read(), handle))
        if len(calls) == 1:
            if failure == "connection-lost":
                raise requests.ConnectionError("connection lost before acceptance")
            return SimpleNamespace(status_code=503)
        return SimpleNamespace(status_code=201, json=lambda: {"id": 7, "filename": "round.csv"})

    with patch("app.features.zenodo.services.requests.post", side_effect=post):
        message = "connection lost before acceptance" if failure == "connection-lost" else "Failed to upload"
        with pytest.raises(Exception, match=message):
            service.upload_dataset_file(3, str(path), "round.csv")
        assert len(calls) == 1  # no hidden automatic retry on a mutating POST
        assert calls[0][3].closed
        assert service.upload_dataset_file(3, str(path), "round.csv")["filename"] == "round.csv"

    assert [(url, name, data) for url, name, data, _ in calls] == [
        (f"{service.ZENODO_API_URL}/3/files", "round.csv", original)
    ] * 2
    assert all(handle.closed for _, _, _, handle in calls)
    assert path.read_bytes() == original
