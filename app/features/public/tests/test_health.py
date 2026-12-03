"""Readiness must verify SQL and identify the revision actually serving traffic."""

from unittest.mock import patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

pytestmark = pytest.mark.integration


def test_health_checks_database_and_reports_render_commit(test_client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "a" * 40)
    response = test_client.get("/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok", "commit": "a" * 40}


def test_health_works_outside_render(test_client, monkeypatch):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    assert test_client.get("/health").json == {"status": "ok", "commit": None}


def test_health_returns_unavailable_without_sql_details(test_client):
    with (
        patch("app.features.public.routes.db.session.execute", side_effect=SQLAlchemyError("private SQL details")),
        patch("app.features.public.routes.db.session.rollback") as rollback,
    ):
        response = test_client.get("/health")
    assert response.status_code == 503
    assert response.json == {"status": "unavailable"}
    assert b"private" not in response.data
    rollback.assert_called_once()
