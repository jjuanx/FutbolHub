#!/bin/sh
# Applied to all CLI callers, including entrypoints, wait-for-db and Rosemary.
set -eu
case "${MARIADB_TLS_MODE:-disabled}" in
  disabled)
    exec /usr/bin/mariadb "$@" --skip-ssl
    ;;
  verify_identity)
    ca="${MARIADB_TLS_CA:-/etc/ssl/certs/ca-certificates.crt}"
    if [ ! -r "$ca" ]; then
      echo 'Database TLS CA is not readable' >&2
      exit 64
    fi
    exec /usr/bin/mariadb "$@" --ssl --ssl-ca="$ca" --ssl-verify-server-cert
    ;;
  *)
    echo 'MARIADB_TLS_MODE must be disabled or verify_identity' >&2
    exit 64
    ;;
esac
