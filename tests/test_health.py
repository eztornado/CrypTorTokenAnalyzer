"""Health endpoint behaviour (threaded stdlib server used by container probes)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from cta.health import HealthServer


def _get(url: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:  # non-2xx still carries a JSON body
        return exc.code, json.loads(exc.read())


@pytest.fixture
def running_server(settings) -> HealthServer:
    server = HealthServer(settings, host="127.0.0.1", port=0)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def test_liveness_always_ok(running_server: HealthServer) -> None:
    status, body = _get(f"http://127.0.0.1:{running_server.port}/health")
    assert status == 200
    assert body["status"] == "ok"


def test_liveness_aliases(running_server: HealthServer) -> None:
    base = f"http://127.0.0.1:{running_server.port}"
    assert _get(f"{base}/healthz")[0] == 200
    assert _get(f"{base}/")[0] == 200


def test_readiness_up_with_working_db(running_server: HealthServer) -> None:
    # conftest settings point at in-memory sqlite — answering SELECT 1 is enough.
    status, body = _get(f"http://127.0.0.1:{running_server.port}/ready")
    assert status == 200
    assert body == {"status": "ready", "database": "up"}


def test_readiness_503_when_database_unreachable(tmp_path) -> None:
    # Parent "directory" is a file, so opening the database must fail.
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("")
    from cta.config import ScoringConfig, Settings

    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{blocker}/cta.db",
        scoring=ScoringConfig(),
    )
    server = HealthServer(settings, host="127.0.0.1", port=0)
    server.start()
    try:
        status, body = _get(f"http://127.0.0.1:{server.port}/ready")
        assert status == 503
        assert body["database"] == "down"
    finally:
        server.stop()


def test_unknown_path_is_404(running_server: HealthServer) -> None:
    status, body = _get(f"http://127.0.0.1:{running_server.port}/nope")
    assert status == 404
    assert body == {"error": "not found"}
