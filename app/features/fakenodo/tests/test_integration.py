import pytest


@pytest.mark.integration
def test_fakenodo_health(test_client):
    response = test_client.get("/fakenodo/health")

    assert response.status_code == 200
    assert response.get_json() == {"service": "fakenodo", "status": "ok"}
