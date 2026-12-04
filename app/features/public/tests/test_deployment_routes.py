"""The application must not expose the retired endpoint that could deploy code (#58)."""

import pytest

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_retired_deployment_route_is_not_available(test_client, method):
    response = test_client.open(
        "/webhook/deploy", method=method, headers={"Authorization": "Bearer obsolete-deployment-token"}
    )
    assert response.status_code == 404
