"""TLS policy is verified and cannot silently fall back to plaintext (#52)."""

import ssl
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pymysql
import pytest
from flask import Flask

from app.database_tls import VerifiedConnection, _verified_connector, configure_database_tls

pytestmark = pytest.mark.unit


def test_rosemary_console_uses_the_tls_policy_client(monkeypatch):
    import importlib.util
    from pathlib import Path

    from click.testing import CliRunner

    source = Path(__file__).resolve().parents[1] / "rosemary/src/rosemary/commands/db_console.py"
    spec = importlib.util.spec_from_file_location("console_tls_regression", source)
    console = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(console)
    monkeypatch.setenv("MARIADB_TLS_MODE", "verify_identity")
    for key, value in {
        "MARIADB_HOSTNAME": "db.invalid",
        "MARIADB_PORT": "3306",
        "MARIADB_USER": "demo",
        "MARIADB_PASSWORD": "demo",
        "MARIADB_DATABASE": "demo",
    }.items():
        monkeypatch.setenv(key, value)
    with patch.object(console, "load_dotenv"), patch.object(console.subprocess, "run") as run:
        result = CliRunner().invoke(console.db_console)
    assert result.exit_code == 0
    assert run.call_args.args[0].split()[0] == "mariadb"
    assert run.call_args.kwargs == {"shell": True, "check": True}
    assert console.os.environ["MARIADB_TLS_MODE"] == "verify_identity"


def test_plaintext_is_rejected_before_authentication():
    connection = object.__new__(VerifiedConnection)
    connection.server_capabilities = 0
    with patch.object(pymysql.Connection, "_request_authentication") as authenticate:
        with pytest.raises(pymysql.OperationalError, match="required TLS"):
            connection._request_authentication()
    authenticate.assert_not_called()


def test_connector_enforces_verified_context_despite_weak_driver_options():
    context = ssl.create_default_context()
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    parameters = {"host": "db.invalid", "ssl_disabled": True, "ssl_verify_cert": False}
    with patch("app.database_tls.VerifiedConnection") as connect:
        _verified_connector(context)(None, None, [], parameters)
    assert connect.call_args.kwargs == {"host": "db.invalid", "ssl": context}
    assert parameters["ssl_disabled"] is True


@pytest.mark.parametrize("mode", ["", "preferred", "require", "unsafe"])
def test_unknown_modes_fail_instead_of_weakening_tls(monkeypatch, mode):
    monkeypatch.setenv("MARIADB_TLS_MODE", mode)
    with pytest.raises(RuntimeError, match="MARIADB_TLS_MODE"):
        configure_database_tls(Flask(__name__), None)


def test_default_preserves_local_development(monkeypatch):
    monkeypatch.delenv("MARIADB_TLS_MODE", raising=False)
    configure_database_tls(None, None)


def test_each_mysql_engine_gets_a_verified_connector(monkeypatch):
    monkeypatch.setenv("MARIADB_TLS_MODE", "verify_identity")
    monkeypatch.delenv("MARIADB_TLS_CA", raising=False)
    engine = SimpleNamespace(dialect=SimpleNamespace(name="mysql", driver="pymysql"))
    sqlite = SimpleNamespace(dialect=SimpleNamespace(name="sqlite", driver="pysqlite"))
    with patch("app.database_tls.event.listen") as listen:
        configure_database_tls(Flask(__name__), SimpleNamespace(engines={None: engine, "local": sqlite}))
    assert listen.call_count == 1
    assert listen.call_args.args[:2] == (engine, "do_connect")


def test_an_unknown_ca_file_is_not_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("MARIADB_TLS_MODE", "verify_identity")
    monkeypatch.setenv("MARIADB_TLS_CA", str(tmp_path / "missing.pem"))
    with pytest.raises(FileNotFoundError):
        configure_database_tls(Flask(__name__), Mock())


def test_an_unsupported_mysql_driver_is_not_silently_accepted(monkeypatch):
    monkeypatch.setenv("MARIADB_TLS_MODE", "verify_identity")
    monkeypatch.delenv("MARIADB_TLS_CA", raising=False)
    engine = SimpleNamespace(dialect=SimpleNamespace(name="mysql", driver="other"))
    with pytest.raises(RuntimeError, match="requires the pymysql driver"):
        configure_database_tls(Flask(__name__), SimpleNamespace(engines={None: engine}))
