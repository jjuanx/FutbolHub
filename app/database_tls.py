"""Opt-in, verified MariaDB TLS; local Docker stays compatible without TLS (#52)."""

import os
import ssl

import pymysql
from pymysql.constants import CLIENT
from sqlalchemy import event


class VerifiedConnection(pymysql.Connection):
    def _request_authentication(self):
        # PyMySQL 1.1.1 otherwise falls back to plaintext when SSL is not advertised.
        if not self.server_capabilities & CLIENT.SSL:
            raise pymysql.OperationalError(2026, "Database server does not support required TLS")
        return super()._request_authentication()


def configure_database_tls(app, db):
    """Install before the first query, including Flask migrations and application queries."""
    mode = os.getenv("MARIADB_TLS_MODE", "disabled")
    if mode not in {"disabled", "verify_identity"}:
        raise RuntimeError("MARIADB_TLS_MODE must be disabled or verify_identity")
    if mode == "disabled":
        return
    context = ssl.create_default_context(cafile=os.getenv("MARIADB_TLS_CA") or None)
    with app.app_context():
        for engine in db.engines.values():
            if engine.dialect.name not in {"mysql", "mariadb"}:
                continue
            if engine.dialect.driver != "pymysql":
                raise RuntimeError("Verified database TLS requires the pymysql driver")
            event.listen(engine, "do_connect", _verified_connector(context))


def _verified_connector(context):
    def connect(dialect, connection_record, args, parameters):
        options = dict(parameters)
        for key in ("ssl", "ssl_ca", "ssl_cert", "ssl_key", "ssl_disabled", "ssl_verify_cert", "ssl_verify_identity"):
            options.pop(key, None)
        options["ssl"] = context
        return VerifiedConnection(*args, **options)

    return connect
