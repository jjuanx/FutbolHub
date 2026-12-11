"""Read-only TLS probe. Never prints connection coordinates, passwords or raw exceptions."""

import argparse
import getpass
import os
import ssl
import sys

import pymysql
from pymysql.constants import CLIENT


class VerifiedConnection(pymysql.Connection):
    def _request_authentication(self):
        # PyMySQL 1.1.1 may otherwise authenticate without TLS if SSL is not advertised.
        if not self.server_capabilities & CLIENT.SSL:
            raise RuntimeError("The server does not advertise TLS")
        return super()._request_authentication()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--environment", action="store_true", help="Use MARIADB_* variables without printing them")
    source.add_argument("--env-file", help="Read a private dotenv file; never print its contents")
    args = parser.parse_args()
    settings = os.environ
    if args.env_file:
        from dotenv import dotenv_values

        settings = dotenv_values(args.env_file, interpolate=False)
    if args.environment or args.env_file:
        host, user, database, password = (
            settings[key] for key in ("MARIADB_HOSTNAME", "MARIADB_USER", "MARIADB_DATABASE", "MARIADB_PASSWORD")
        )
        if not all((host, user, database, password)):
            raise ValueError("Missing connection settings")
        port = int(settings.get("MARIADB_PORT", "3306"))
    else:
        host = input("Host (solo en tu consola): ").strip()
        port = int(input("Puerto: ").strip())
        user = input("Usuario: ").strip()
        database = input("Base de datos: ").strip()
        password = getpass.getpass("Contraseña (oculta): ")
    context = ssl.create_default_context(cafile=settings.get("MARIADB_TLS_CA") or None)
    with VerifiedConnection(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        ssl=context,
        connect_timeout=10,
        read_timeout=10,
        write_timeout=10,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT VERSION()")
            version = cursor.fetchone()[0]
            status = {}
            for name in ("Ssl_cipher", "Ssl_version"):
                cursor.execute("SHOW SESSION STATUS LIKE %s", (name,))
                row = cursor.fetchone()
                status[name] = row[1] if row else ""
        if not status["Ssl_cipher"]:
            raise RuntimeError("Session is not encrypted")
        print("Certificate and server identity verified: yes")
        print("Database version:", version)
        print("TLS version:", status["Ssl_version"])
        print("Cipher:", status["Ssl_cipher"])


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("TLS probe failed:", type(error).__name__, file=sys.stderr)
        print("No connection details have been printed.", file=sys.stderr)
        sys.exit(1)
