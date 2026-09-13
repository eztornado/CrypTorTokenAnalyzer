"""Minimal HTTP health endpoints for container platforms (Coolify / Docker / K8s).

- ``GET /health`` (or ``/healthz``) — liveness: the process is up.
- ``GET /ready`` (or ``/readyz``)   — readiness: the configured database answers ``SELECT 1``.

Pure stdlib, served from a daemon thread so the scheduler's asyncio loop is
never blocked. Off by default; enable with ``CTA_HEALTH_PORT`` (e.g. 8000).
"""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sqlalchemy import text

from cta.config import Settings
from cta.db.session import make_engine
from cta.logging_setup import get_logger

log = get_logger("health")

_LIVENESS_PATHS = ("/", "/health", "/healthz")
_READINESS_PATHS = ("/ready", "/readyz")


def _database_ready(database_url: str) -> bool:
    """Ping the database from the request thread with a throwaway engine.

    The daemon's shared engine belongs to the main event loop; using it from
    the HTTP thread would not be loop-safe, so readiness opens its own
    short-lived connection per check (checks are infrequent, ~every 30s).
    """

    async def _ping() -> None:
        engine = make_engine(database_url)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        finally:
            await engine.dispose()

    try:
        asyncio.run(_ping())
    except Exception:
        return False
    return True


def _make_handler(settings: Settings) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
            if self.path in _LIVENESS_PATHS:
                self._respond(200, {"status": "ok", "version": _version()})
            elif self.path in _READINESS_PATHS:
                up = _database_ready(settings.database_url)
                self._respond(
                    200 if up else 503,
                    {"status": "ready" if up else "unavailable", "database": "up" if up else "down"},
                )
            else:
                self._respond(404, {"error": "not found"})

        def _respond(self, code: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args) -> None:  # noqa: A002 (stdlib signature)
            log.debug("health %s", format % args)

    return Handler


def _version() -> str:
    from cta.cli.app import VERSION

    return VERSION


class HealthServer:
    """Threaded HTTP server exposing liveness/readiness probes."""

    def __init__(self, settings: Settings, *, host: str | None = None, port: int | None = None) -> None:
        self._settings = settings
        self._host = host if host is not None else settings.health_host
        self._port = port if port is not None else settings.health_port
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        """Bound port (useful when constructed with port=0 for tests)."""
        return self._server.server_address[1] if self._server is not None else self._port

    def start(self) -> None:
        if self._server is not None:
            return
        self._server = ThreadingHTTPServer((self._host, self._port), _make_handler(self._settings))
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, name="cta-health", daemon=True)
        self._thread.start()
        log.info("health server on %s:%s (GET /health · GET /ready)", self._host, self.port)

    def stop(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._server = None
        self._thread = None
