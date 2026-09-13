#!/usr/bin/env sh
# Container entrypoint: bootstrap the schema, then hand over to CMD.
# `cta init-db` is idempotent (create_all), and Postgres may legitimately not
# be listening yet when the platform starts the whole stack at once.
set -eu

: "${CTA_INIT_RETRIES:=60}"
: "${CTA_INIT_SLEEP:=2}"

attempt=1
until cta init-db >/tmp/init-db.log 2>&1; do
    if [ "$attempt" -ge "$CTA_INIT_RETRIES" ]; then
        echo "[entrypoint] database unreachable after $attempt attempts, last error:" >&2
        tail -n 10 /tmp/init-db.log >&2
        exit 1
    fi
    echo "[entrypoint] database not ready (attempt $attempt/$CTA_INIT_RETRIES), retrying in ${CTA_INIT_SLEEP}s"
    attempt=$((attempt + 1))
    sleep "$CTA_INIT_SLEEP"
done
echo "[entrypoint] schema ready"

exec "$@"
