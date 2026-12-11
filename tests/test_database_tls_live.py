"""Opt-in real TLS trials on the isolated #52 network, never production."""

import os
import subprocess
import sys

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("MARIADB_TLS_LIVE_TESTS") != "1", reason="requires the isolated TLS test servers"),
]

QUERY = """import os
from app import app, db
from sqlalchemy import text
with app.app_context():
    cipher = db.session.execute(text("SHOW SESSION STATUS LIKE 'Ssl_cipher'")).one()[1]
    assert bool(cipher) == (os.getenv('MARIADB_TLS_MODE') == 'verify_identity')
    print('SQL query with verified TLS succeeded')
"""


def run_client(client, overrides):
    environment = dict(os.environ, **overrides)
    if client == "application":
        command = [sys.executable, "-c", QUERY]
    else:
        command = [
            "sh",
            "docker/mariadb/mariadb-tls.sh",
            "-h",
            environment["MARIADB_HOSTNAME"],
            "-u",
            environment["MARIADB_USER"],
            "-p" + environment["MARIADB_PASSWORD"],
            "-Nse",
            "SHOW SESSION STATUS LIKE 'Ssl_cipher'",
        ]
    return subprocess.run(command, env=environment, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("client", ["application", "cli"])
def test_verified_tls_reaches_sql(client):
    result = run_client(client, {})
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("client", ["application", "cli"])
@pytest.mark.parametrize("failure", ["unknown-ca", "wrong-host", "no-tls"])
def test_untrusted_or_unencrypted_connections_are_rejected(client, failure):
    overrides = {
        "unknown-ca": {"MARIADB_TLS_CA": "/etc/ssl/certs/ca-certificates.crt"},
        "wrong-host": {"MARIADB_HOSTNAME": "wrong-name"},
        "no-tls": {"MARIADB_HOSTNAME": "futbolhub52_plain"},
    }[failure]
    result = run_client(client, overrides)
    assert result.returncode != 0
    assert any(word in result.stderr.lower() for word in ("certificate", "tls", "ssl")), result.stderr


@pytest.mark.parametrize("client", ["application", "cli"])
def test_disabled_mode_keeps_local_development_compatible(client):
    result = run_client(client, {"MARIADB_TLS_MODE": "disabled", "MARIADB_HOSTNAME": "futbolhub52_plain"})
    assert result.returncode == 0, result.stderr
    if client == "cli":
        assert result.stdout.strip() == "Ssl_cipher"
