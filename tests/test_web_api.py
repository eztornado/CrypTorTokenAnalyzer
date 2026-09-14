"""Read-only web API: endpoints over an in-memory sqlite database.

The app gets its engine injected and the lifespan context is entered manually
(ASGITransport does not run lifespan). aiosqlite's :memory: default StaticPool
makes every session share one database, so the test session sees what the API
sees.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio

pytest.importorskip("fastapi")

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cta.config import Settings
from cta.db.base import Base
from cta.db.models import (
    Alert,
    JobRun,
    MarketSnapshot,
    NewsItem,
    Prediction,
    Project,
    ScoreRecord,
    SecurityAssessment,
    Token,
)
from cta.web.app import create_app

NOW = datetime.now(UTC)

DB_URL = "sqlite+aiosqlite://"


class Api:
    """HTTP client + a session on the same in-memory DB (seeding, asserts)."""

    def __init__(self, client: AsyncClient, session) -> None:
        self.client = client
        self.dbs = session


@asynccontextmanager
async def _api(static_dir=None):
    engine = create_async_engine(DB_URL)
    async with engine.begin() as conn:  # the daemon normally owns schema bootstrap
        await conn.run_sync(Base.metadata.create_all)
    app = create_app(
        engine=engine,
        settings=Settings(database_url=DB_URL),
        static_dir=static_dir,
    )
    async with app.router.lifespan_context(app):
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                yield Api(client, session)
    await engine.dispose()


@pytest_asyncio.fixture
async def api():
    async with _api() as api:
        yield api


# ---------------------------------------------------------------------------
# seed helpers
# ---------------------------------------------------------------------------


async def seed_basic(session) -> tuple[Project, Token]:
    """One project (WATCHLIST) with 5 market snapshots, 2 scores, security,
    news, alert, job run and a prediction."""
    project = Project(
        name="Test Project",
        slug="test",
        status="WATCHLIST",
        website="https://test.example",
        github_url="https://github.com/test/test",
        twitter="@test",
        description="A test project",
    )
    session.add(project)
    await session.flush()
    token = Token(project_id=project.id, chain="ethereum", address="0xabc123", symbol="TEST")
    session.add(token)
    await session.flush()

    for days_ago in range(4, -1, -1):
        age = 4 - days_ago  # grows with recency: oldest snapshot is smallest
        session.add(
            MarketSnapshot(
                token_id=token.id,
                observed_at=NOW - timedelta(days=days_ago),
                price_usd=1.0 + age,
                liquidity_usd=100_000.0 + age * 1_000,
                volume_24h_usd=50_000.0,
                market_cap_usd=1_000_000.0,
                fdv_usd=2_000_000.0,
                price_change_24h_pct=1.5,
            )
        )

    session.add(
        ScoreRecord(
            token_id=token.id,
            computed_at=NOW - timedelta(hours=6),
            alpha=72.0,
            risk_adjusted=65.0,
            confidence=80.0,
            fundamental=60.0,
            market=70.0,
            security=88.0,
            vetoed=False,
            components={"weights_effective": {"market": 0.5}},
            features={"liquidity_usd": 100_000.0, "price_7d_pct": 12.0},
        )
    )
    session.add(
        ScoreRecord(
            token_id=token.id,
            computed_at=NOW - timedelta(hours=1),
            alpha=75.0,
            risk_adjusted=68.0,
            confidence=82.0,
            fundamental=61.0,
            market=71.0,
            security=90.0,
            vetoed=False,
            components={"weights_effective": {"market": 0.6}},
            features={"liquidity_usd": 120_000.0},
        )
    )
    session.add(
        SecurityAssessment(
            token_id=token.id,
            score=90.0,
            veto=False,
            findings=[{"code": "FLAG_X", "severity": "medium", "message": "minor flag"}],
        )
    )
    session.add(
        NewsItem(
            project_id=project.id,
            token_id=token.id,
            guid="guid-1",
            title="Title one",
            url="https://news.example/1",
            source="outlet",
            published_at=NOW - timedelta(hours=2),
            sentiment=0.2,
        )
    )
    session.add(
        Alert(
            project_id=project.id,
            token_id=token.id,
            level="good",
            kind="liquidity_surge",
            message="Liquidity surging",
            data={"final_score": 68.0},
        )
    )
    session.add(
        JobRun(
            job_name="scoring",
            started_at=NOW - timedelta(minutes=10),
            finished_at=NOW - timedelta(minutes=9),
            status="ok",
            stats={"scored": 1},
        )
    )
    session.add(
        Prediction(
            token_id=token.id,
            predicted_at=NOW - timedelta(hours=1),
            feature_cutoff_at=NOW - timedelta(hours=1),
            horizon_days=30,
            model="heuristic_prior_v0",
            p_outperform=0.55,
        )
    )
    await session.commit()
    return project, token


async def seed_low_project(session) -> Token:
    """A second, clearly-worse project to exercise ranking order."""
    project = Project(name="Low Project", slug="low", status="DISCOVERED")
    session.add(project)
    await session.flush()
    token = Token(project_id=project.id, chain="solana", address="soladdr1", symbol="LOW")
    session.add(token)
    await session.flush()
    session.add(
        MarketSnapshot(
            token_id=token.id,
            observed_at=NOW - timedelta(hours=1),
            price_usd=0.1,
            liquidity_usd=5_000.0,
        )
    )
    session.add(
        ScoreRecord(
            token_id=token.id,
            computed_at=NOW - timedelta(hours=2),
            alpha=30.0,
            risk_adjusted=22.0,
            confidence=40.0,
            market=30.0,
            vetoed=False,
        )
    )
    await session.commit()
    return token


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------


async def test_health_and_ready(api: Api):
    r = await api.client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["version"]

    r = await api.client.get("/api/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "database": "up"}


async def test_meta_empty_universe(api: Api):
    r = await api.client.get("/api/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["totals"]["projects"] == 0
    assert body["counts"] == {}
    assert body["chains"] == []
    assert body["last_score_at"] is None


async def test_ranking_empty_db_returns_page(api: Api):
    r = await api.client.get("/api/ranking")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 25, "offset": 0}


async def test_ranking_order_filters_and_history(api: Api):
    await seed_basic(api.dbs)
    await seed_low_project(api.dbs)

    r = await api.client.get("/api/ranking")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert [item["symbol"] for item in body["items"]] == ["TEST", "LOW"]  # 68 > 22

    top = body["items"][0]
    assert top["slug"] == "test"
    assert top["chain"] == "ethereum"
    assert top["status"] == "WATCHLIST"
    assert top["score"]["alpha"] == 75.0  # latest score wins
    assert top["score"]["subscores"]["security"] == 90.0
    assert top["score"]["weights_effective"] == {"market": 0.6}
    assert top["score"]["features"]["liquidity_usd"] == 120_000.0
    assert top["market"]["mcap_usd"] == 1_000_000.0
    assert top["market"]["liquidity_usd"] == 104_000.0  # latest snapshot
    times = [p["t"] for p in top["history"]["scores"]]
    assert times == sorted(times)  # ascending series for the sparkline
    assert len(top["history"]["price"]) == 5

    r = await api.client.get("/api/ranking", params={"status": "DISCOVERED"})
    assert [i["symbol"] for i in r.json()["items"]] == ["LOW"]
    r = await api.client.get("/api/ranking", params={"chain": "solana"})
    assert [i["symbol"] for i in r.json()["items"]] == ["LOW"]
    r = await api.client.get("/api/ranking", params={"q": "low"})
    assert [i["symbol"] for i in r.json()["items"]] == ["LOW"]
    r = await api.client.get("/api/ranking", params={"sort": "alpha", "order": "asc"})
    assert [i["symbol"] for i in r.json()["items"]] == ["LOW", "TEST"]

    r = await api.client.get("/api/ranking", params={"limit": 1})
    assert r.json()["total"] == 2 and len(r.json()["items"]) == 1

    r = await api.client.get("/api/ranking", params={"include_history": "false"})
    assert r.json()["items"][0]["history"] is None


async def test_project_detail_and_404(api: Api):
    await seed_basic(api.dbs)
    r = await api.client.get("/api/projects/test")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Test Project"
    assert body["description"] == "A test project"
    assert len(body["tokens"]) == 1
    assert body["tokens"][0]["score"]["risk_adjusted"] == 68.0
    assert body["market"]["price_usd"] == 5.0  # latest snapshot (days_ago=0)
    assert body["counters"]["news"] == 1
    assert body["counters"]["alerts"] == 1
    assert body["counters"]["market_snapshots"] == 5

    r = await api.client.get("/api/projects/missing-slug")
    assert r.status_code == 404


async def test_project_news_alerts_snapshots(api: Api):
    await seed_basic(api.dbs)
    news = (await api.client.get("/api/projects/test/news")).json()
    assert len(news) == 1 and news[0]["title"] == "Title one"

    alerts = (await api.client.get("/api/projects/test/alerts")).json()
    assert len(alerts) == 1 and alerts[0]["symbol"] == "TEST"

    snapshots = (await api.client.get("/api/projects/test/snapshots")).json()
    assert snapshots["fundamental"] == [] and snapshots["github"] == []


async def test_token_detail_latest_only(api: Api):
    _project, token = await seed_basic(api.dbs)
    r = await api.client.get(f"/api/tokens/{token.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["score"]["alpha"] == 75.0  # latest of the two
    assert body["project_slug"] == "test"
    assert body["security"]["score"] == 90.0
    assert body["security"]["findings"][0]["severity"] == "medium"
    assert body["prediction"]["p_outperform"] == 0.55
    assert body["prediction"]["outcome"] is None
    assert body["market"]["liquidity_usd"] == 104_000.0

    r = await api.client.get("/api/tokens/9999")
    assert r.status_code == 404


async def test_token_series_ascending_and_utc(api: Api):
    _project, token = await seed_basic(api.dbs)

    scores = (await api.client.get(f"/api/tokens/{token.id}/scores")).json()
    times = [s["computed_at"] for s in scores]
    assert len(times) == 2 and times == sorted(times)
    for t in times:
        # naive SQLite datetimes must come out as ISO-8601 UTC (Z or +00:00)
        assert t.endswith("Z") or t.endswith("+00:00")

    markets = (await api.client.get(f"/api/tokens/{token.id}/market", params={"limit": 3})).json()
    assert len(markets) == 3
    prices = [m["price_usd"] for m in markets]
    assert prices == sorted(prices)  # seeded growing, ascending order

    security = (await api.client.get(f"/api/tokens/{token.id}/security")).json()
    assert len(security) == 1 and security[0]["veto"] is False

    predictions = (await api.client.get(f"/api/tokens/{token.id}/predictions")).json()
    assert len(predictions) == 1 and predictions[0]["horizon_days"] == 30


async def test_search_finds_token_and_project(api: Api):
    _project, token = await seed_basic(api.dbs)
    results = (await api.client.get("/api/search", params={"q": "TEST"})).json()
    assert results and results[0]["type"] == "token"
    assert results[0]["project_slug"] == "test"
    assert results[0]["risk_adjusted"] == 68.0

    # address resolution (3-stage lookup, stage 1)
    results = (await api.client.get("/api/search", params={"q": "0xabc123"})).json()
    assert results and results[0]["symbol"] == "TEST"

    # slug match surfaces the project
    results = (await api.client.get("/api/search", params={"q": "test"})).json()
    assert results and results[0]["project_slug"] == "test"

    results = (await api.client.get("/api/search", params={"q": "zzznothing"})).json()
    assert results == []


async def test_alerts_feed_filters_and_pagination(api: Api):
    project, token = await seed_basic(api.dbs)
    for i in range(3):
        api.dbs.add(
            Alert(
                project_id=project.id,
                token_id=token.id,
                level="critical",
                kind="security_veto",
                message=f"veto {i}",
            )
        )
    await api.dbs.commit()

    r = await api.client.get("/api/alerts")
    body = r.json()
    assert body["total"] == 4 and len(body["items"]) == 4
    assert body["items"][0]["project_slug"] == "test"
    assert body["items"][0]["symbol"] == "TEST"

    r = await api.client.get("/api/alerts", params={"level": "critical"})
    body = r.json()
    assert body["total"] == 3 and all(a["level"] == "critical" for a in body["items"])

    r = await api.client.get("/api/alerts", params={"limit": 2, "offset": 2})
    assert len(r.json()["items"]) == 2 and r.json()["total"] == 4

    r = await api.client.get("/api/alerts", params={"level": "info"})
    assert r.json()["items"] == []


async def test_jobs_listing(api: Api):
    await seed_basic(api.dbs)
    r = await api.client.get("/api/jobs")
    assert r.status_code == 200
    body = r.json()
    assert "scoring" in body["names"]
    assert len(body["runs"]) == 1
    assert body["runs"][0]["duration_s"] == 60.0
    assert body["runs"][0]["stats"] == {"scored": 1}
    assert "scoring" in body["last"]

    r = await api.client.get("/api/jobs", params={"name": "nonexistent"})
    assert r.json()["runs"] == []


async def test_readonly_no_writes(api: Api):
    await seed_basic(api.dbs)
    counts = {
        Project: await api.dbs.scalar(select(func.count()).select_from(Project)),
        Token: await api.dbs.scalar(select(func.count()).select_from(Token)),
        ScoreRecord: await api.dbs.scalar(select(func.count()).select_from(ScoreRecord)),
        Alert: await api.dbs.scalar(select(func.count()).select_from(Alert)),
    }
    for path in (
        "/api/meta",
        "/api/ranking",
        "/api/projects/test",
        "/api/projects/test/news",
        "/api/projects/test/alerts",
        "/api/projects/test/snapshots",
        "/api/tokens/1",
        "/api/tokens/1/scores",
        "/api/tokens/1/market",
        "/api/tokens/1/security",
        "/api/tokens/1/predictions",
        "/api/search?q=TEST",
        "/api/alerts",
        "/api/jobs",
    ):
        r = await api.client.get(path)
        assert r.status_code == 200, path
    for model, before in counts.items():
        after = await api.dbs.scalar(select(func.count()).select_from(model))
        assert after == before, f"{model.__tablename__} changed — the API wrote!"


async def test_spa_fallback_serves_shell_and_assets(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>spa-shell</body></html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")

    async with _api(static_dir=dist) as api:
        r = await api.client.get("/")
        assert r.status_code == 200 and "spa-shell" in r.text

        r = await api.client.get("/proyecto/test")  # deep link → shell
        assert r.status_code == 200 and "spa-shell" in r.text

        r = await api.client.get("/assets/app.js")  # real file → served
        assert r.status_code == 200 and "console.log" in r.text

        r = await api.client.get("/api/nope")  # unknown API route → JSON 404
        assert r.status_code == 404
        assert r.json()["detail"] == "not found"

        r = await api.client.get("/assets/missing.js")
        assert r.status_code == 404
