"""CryptorTokenAnalyzer CLI — `cta`.

Research terminal for discovering, scoring and vetting new crypto projects.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from cta.collectors.coingecko import CoinGeckoCollector
from cta.collectors.cryptopanic import CryptoPanicCollector
from cta.collectors.dexscreener import DexScreenerCollector
from cta.collectors.gdelt import GdeltCollector
from cta.collectors.goplus import GoPlusCollector
from cta.config import Settings, load_settings
from cta.db.models import (
    Alert,
    JobRun,
    MarketSnapshot,
    NewsItem,
    Project,
    ScoreRecord,
    SecurityAssessment,
    Token,
)
from cta.db.session import init_db, make_engine, session_scope
from cta.logging_setup import configure_logging, get_logger

app = typer.Typer(
    name="cta",
    help="CryptorTokenAnalyzer — Crypto Intelligence Terminal",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
log = get_logger("cli")

VERSION = "0.1.0"


# ---------------------------------------------------------------------------
# shared plumbing
# ---------------------------------------------------------------------------


def _settings() -> Settings:
    settings = load_settings()
    configure_logging(settings.log_level)
    return settings


@asynccontextmanager
async def _resources(settings: Settings) -> AsyncIterator[tuple[AsyncEngine, httpx.AsyncClient]]:
    engine = make_engine(settings.database_url)
    async with httpx.AsyncClient(
        timeout=settings.request_timeout,
        follow_redirects=True,
        headers={"User-Agent": settings.user_agent},
        limits=httpx.Limits(max_connections=settings.max_concurrency),
    ) as http:
        yield engine, http


def _run(coro_factory) -> None:
    """Run an async command factory with fresh settings/engine/http."""
    asyncio.run(coro_factory())


def _latest_scores_stmt():
    # IN (SELECT max(id) GROUP BY token_id): the previous scalar-subquery
    # comparison returned a single row on SQLite and would fail on Postgres.
    latest_id = select(func.max(ScoreRecord.id)).group_by(ScoreRecord.token_id)
    return (
        select(ScoreRecord, Token, Project)
        .join(Token, ScoreRecord.token_id == Token.id)
        .join(Project, Token.project_id == Project.id)
        .where(ScoreRecord.id.in_(latest_id))
    )


async def _find_token(db: AsyncSession, query: str) -> tuple[Token, Project] | None:
    q = query.strip()
    token: Token | None = None
    if q.startswith("0x") or len(q) in (43, 44):  # EVM address / Solana pubkey-ish
        token = (
            await db.scalars(
                select(Token).where(Token.address.ilike(q)).order_by(Token.first_seen_at.asc()).limit(1)
            )
        ).first()
    if token is None:
        # most recently scored token with this symbol
        token = (
            await db.scalars(
                select(Token)
                .join(ScoreRecord, ScoreRecord.token_id == Token.id)
                .where(Token.symbol.ilike(q))
                .order_by(ScoreRecord.computed_at.desc())
                .limit(1)
            )
        ).first()
    if token is None:
        token = (
            await db.scalars(select(Token).where(Token.symbol.ilike(q)).limit(1))
        ).first()
    if token is None:
        return None
    project = await db.get(Project, token.project_id)
    return token, project


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------


@app.command()
def version() -> None:
    console.print(f"CryptorTokenAnalyzer v{VERSION}")


@app.command("init-db")
def init_db_cmd() -> None:
    """Create the database schema."""
    settings = _settings()

    async def _impl():
        engine = make_engine(settings.database_url)
        await init_db(engine)
        await engine.dispose()

    _run(_impl)
    console.print(f"[green]✓[/green] schema ready at {settings.database_url}")


@app.command()
def health() -> None:
    """Check connectivity and quota health of every data source."""
    settings = _settings()

    async def _impl():
        results: list[tuple[str, bool, str]] = []

        async def check(name: str, coro) -> None:
            try:
                await coro
                results.append((name, True, "ok"))
            except Exception as exc:
                results.append((name, False, str(exc)[:60]))

        async with _resources(settings) as (engine, http):
            await init_db(engine)  # collectors store raw payloads; ensure schema
            async with session_scope(engine) as db:
                await check("dexscreener", DexScreenerCollector(db, http, settings).latest_token_profiles())
                await check("coingecko", CoinGeckoCollector(db, http, settings).simple_price("bitcoin"))
                await check("defillama", http.get("https://api.llama.fi/chains"))
                await check(
                    "goplus",
                    GoPlusCollector(db, http, settings).token_security(
                        "ethereum", "0xdAC17F958D2ee523a2206206994597C13D831ec7"
                    ),
                )
                await check("gdelt", GdeltCollector(db, http, settings).articles("bitcoin", max_records=1))
                gh_headers = (
                    {"Authorization": f"Bearer {settings.github_token}"} if settings.github_token else {}
                )
                await check("github", http.get("https://api.github.com/rate_limit", headers=gh_headers))
                if settings.cryptopanic_api_key:
                    await check("cryptopanic", CryptoPanicCollector(db, http, settings).posts(limit=1))
                else:
                    results.append(("cryptopanic", True, "no API key (skipped)"))
            await engine.dispose()

        table = Table(title="Data source health")
        table.add_column("Source", style="bold")
        table.add_column("Status")
        table.add_column("Detail", style="dim")
        for name, ok, detail in results:
            table.add_row(name, "[green]✓ OK[/green]" if ok else "[red]✗ FAIL[/red]", detail)
        console.print(table)

    _run(_impl)


@app.command()
def scan(
    skip_security: bool = typer.Option(False, help="Skip the GoPlus security pass"),
) -> None:
    """Full one-shot pipeline: discovery → market → entities → fundamentals → security → scoring."""
    from cta.scheduler import jobs as jobs_module
    from cta.scoring.engine import run_scoring
    from cta.security.pipeline import run_security_scan

    settings = _settings()

    async def _impl():
        pipeline = [
            ("discovery", jobs_module.job_discovery),
            ("market_refresh", jobs_module.job_market_refresh),
            ("resolve_entities", jobs_module.job_resolve_entities),
            ("fundamentals", jobs_module.job_fundamentals),
            ("enrich_projects", jobs_module.job_enrich_projects),
            ("github", jobs_module.job_github),
            ("news", jobs_module.job_news),
        ]
        if not skip_security:
            pipeline.append(("security", run_security_scan))
        pipeline.append(("scoring", None))  # scoring takes no http client

        async with _resources(settings) as (engine, http):
            results = []
            for name, func in pipeline:
                console.print(f"[dim]→ running[/dim] [bold]{name}[/bold]")
                try:
                    async with session_scope(engine) as db:
                        if func is None:
                            stats = await run_scoring(db, settings)
                        else:
                            stats = await func(db, http, settings)
                    results.append((name, "ok", stats))
                except Exception as exc:
                    log.exception("job %s failed", name)
                    results.append((name, "error", {"error": str(exc)[:100]}))
            await engine.dispose()

        table = Table(title="Scan complete")
        table.add_column("Stage", style="bold")
        table.add_column("Status")
        table.add_column("Stats", style="dim")
        for name, status, stats in results:
            table.add_row(
                name,
                "[green]ok[/green]" if status == "ok" else "[red]error[/red]",
                str(stats)[:100],
            )
        console.print(table)
        console.print("[dim]Run `cta top` to see the ranking.[/dim]")

    _run(_impl)


@app.command("run-job")
def run_job_cmd(name: str = typer.Argument(..., help="Job name (see `cta jobs --list`)")) -> None:
    """Run a single scheduler job once."""
    from cta.scheduler.daemon import available_jobs, run_job

    settings = _settings()
    if name not in available_jobs():
        console.print(f"[red]Unknown job '{name}'. Available: {', '.join(available_jobs())}[/red]")
        raise typer.Exit(1)

    async def _impl():
        engine = make_engine(settings.database_url)
        try:
            stats = await run_job(engine, settings, name)
            console.print(f"[green]✓ {name}[/green] {stats}")
        finally:
            await engine.dispose()

    _run(_impl)


@app.command()
def daemon(
    poll: int = typer.Option(20, help="Seconds between scheduler checks"),
) -> None:
    """Run the terminal as a long-lived daemon executing all jobs on schedule."""
    from cta.scheduler.daemon import daemon_loop

    settings = _settings()

    async def _impl():
        engine = make_engine(settings.database_url)
        try:
            await daemon_loop(engine, settings, poll_seconds=poll)
        finally:
            await engine.dispose()

    console.print("[bold cyan]Starting daemon — Ctrl+C to stop.[/bold cyan]")
    _run(_impl)


@app.command("top")
def top(
    limit: int = typer.Option(25, "--limit", "-n"),
    status: str | None = typer.Option(None, help="Filter by project status (e.g. HIGH_CONVICTION)"),
) -> None:
    """Ranking of tracked projects by risk-adjusted score."""
    settings = _settings()

    async def _impl():
        async with _resources(settings) as (engine, _http):
            async with session_scope(engine) as db:
                stmt = _latest_scores_stmt()
                if status:
                    stmt = stmt.where(Project.status == status)
                rows = (await db.execute(stmt.order_by(ScoreRecord.risk_adjusted.desc()).limit(limit))).all()
                await engine.dispose()
        if not rows:
            console.print("[yellow]No scores yet — run `cta scan` first.[/yellow]")
            return
        from cta.views.tables import top_table

        console.print(top_table([(p, t, s) for s, t, p in rows], limit=limit))

    _run(_impl)


@app.command()
def inspect(query: str = typer.Argument(..., help="Symbol or contract address")) -> None:
    """Full research ficha for one project."""
    settings = _settings()

    async def _impl():
        async with _resources(settings) as (engine, _http):
            from cta.db.session import session_scope

            async with session_scope(engine) as db:
                found = await _find_token(db, query)
                if found is None:
                    console.print(f"[red]No token matching '{query}'[/red]")
                    return
                token, project = found
                score = (
                    await db.scalars(
                        select(ScoreRecord)
                        .where(ScoreRecord.token_id == token.id)
                        .order_by(ScoreRecord.computed_at.desc())
                        .limit(1)
                    )
                ).first()
                market = (
                    await db.scalars(
                        select(MarketSnapshot)
                        .where(MarketSnapshot.token_id == token.id)
                        .order_by(MarketSnapshot.observed_at.desc())
                        .limit(1)
                    )
                ).first()
                await engine.dispose()

        from cta.views.tables import inspect_ficha

        console.print(inspect_ficha(project, token, score, market, score.features if score else None))
        if project.description:
            console.print(Panel(project.description[:600], title="Description", border_style="dim"))
        if project.website or project.github_url or project.twitter:
            console.print(f"[dim]web {project.website or '—'} · gh {project.github_url or '—'} · tw {project.twitter or '—'}[/dim]")

    _run(_impl)


@app.command()
def security(query: str = typer.Argument(..., help="Symbol or contract address")) -> None:
    """Security report for one token."""
    settings = _settings()

    async def _impl():
        async with _resources(settings) as (engine, _http):
            from cta.db.session import session_scope

            async with session_scope(engine) as db:
                found = await _find_token(db, query)
                if found is None:
                    console.print(f"[red]No token matching '{query}'[/red]")
                    return
                token, _project = found
                assessment = (
                    await db.scalars(
                        select(SecurityAssessment)
                        .where(SecurityAssessment.token_id == token.id)
                        .order_by(SecurityAssessment.assessed_at.desc())
                        .limit(1)
                    )
                ).first()
                await engine.dispose()

        from cta.views.tables import security_panel

        console.print(security_panel(token.symbol, assessment))

    _run(_impl)


@app.command()
def news(query: str = typer.Argument(..., help="Symbol or contract address")) -> None:
    """Recent news for one project."""
    settings = _settings()

    async def _impl():
        async with _resources(settings) as (engine, _http):
            from cta.db.session import session_scope

            async with session_scope(engine) as db:
                found = await _find_token(db, query)
                if found is None:
                    console.print(f"[red]No token matching '{query}'[/red]")
                    return
                token, project = found
                items = (
                    await db.scalars(
                        select(NewsItem)
                        .where(NewsItem.project_id == project.id)
                        .order_by(NewsItem.published_at.desc())
                        .limit(20)
                    )
                ).all()
                await engine.dispose()

        from cta.views.tables import news_table

        if items:
            console.print(news_table(items))
        else:
            console.print("[yellow]No news stored for this project yet.[/yellow]")

    _run(_impl)


@app.command("alerts")
def alerts_cmd(
    level: str | None = typer.Option(None, help="good|info|warn|critical"),
    limit: int = typer.Option(30),
) -> None:
    """Latest alerts across the tracked universe."""
    settings = _settings()

    async def _impl():
        async with _resources(settings) as (engine, _http):
            from cta.db.session import session_scope

            async with session_scope(engine) as db:
                stmt = select(Alert).order_by(Alert.created_at.desc()).limit(limit)
                if level:
                    stmt = stmt.where(Alert.level == level)
                items = (await db.scalars(stmt)).all()
                await engine.dispose()

        from cta.views.tables import alerts_table

        if items:
            console.print(alerts_table(items))
        else:
            console.print("[yellow]No alerts yet.[/yellow]")

    _run(_impl)


@app.command()
def forecast(query: str = typer.Argument(..., help="Symbol or contract address")) -> None:
    """Experimental 30d probability for one token (heuristic prior until a
    model is trained on enough labelled history)."""
    from cta.forecasting.baseline import predict_for_token

    settings = _settings()

    async def _impl():
        async with _resources(settings) as (engine, _http):
            from cta.db.session import session_scope

            async with session_scope(engine) as db:
                found = await _find_token(db, query)
                if found is None:
                    console.print(f"[red]No token matching '{query}'[/red]")
                    return
                token, _project = found
                prediction = await predict_for_token(db, token.id, horizon_days=30)
                latest = (
                    await db.scalars(
                        select(ScoreRecord)
                        .where(ScoreRecord.token_id == token.id)
                        .order_by(ScoreRecord.computed_at.desc())
                        .limit(1)
                    )
                ).first()
                await engine.dispose()

        if prediction is None:
            console.print("[yellow]Cannot forecast: no score, or the token is security-blocked.[/yellow]")
            return
        console.print(
            Panel(
                f"[bold]P(30d positive return):[/bold] [cyan]{prediction.p_outperform * 100:.0f}%[/cyan]\n"
                f"[dim]model: {prediction.model} · horizon: {prediction.horizon_days}d · "
                f"alpha: {latest.alpha if latest else '—'} · "
                f"confidence: {latest.confidence if latest else '—'}[/dim]\n\n"
                "[yellow]⚠ Heuristic prior, not a trained model. Not investment advice.[/yellow]",
                title=f"🔮 Forecast — {token.symbol}",
                border_style="magenta",
            )
        )

    _run(_impl)


@app.command()
def backtest() -> None:
    """Dataset status and walk-forward evaluation of the forecasting baseline."""
    from cta.forecasting.baseline import NotEnoughData, train_logistic
    from cta.forecasting.labels import build_labelled_dataset

    settings = _settings()

    async def _impl():
        async with _resources(settings) as (engine, _http):
            from cta.db.session import session_scope

            async with session_scope(engine) as db:
                scores = (await db.scalars(select(ScoreRecord))).all()
                prices = (
                    await db.scalars(select(MarketSnapshot).order_by(MarketSnapshot.observed_at.asc()))
                ).all()
                await engine.dispose()

        prices_by_token: dict[int, list] = {}
        for row in prices:
            prices_by_token.setdefault(row.token_id, []).append(row)
        dataset = build_labelled_dataset(scores, prices_by_token, horizon_days=30)
        console.print(f"Labelled rows available (30d matured): [bold]{len(dataset)}[/bold]")
        if not dataset:
            console.print("[yellow]Keep collecting snapshots — labels need ~30d of history.[/yellow]")
            return
        ups = sum(d["price_up"] for d in dataset)
        console.print(f"Positive-return rate: {ups / len(dataset) * 100:.0f}%")
        try:
            metrics = train_logistic(dataset)
            console.print(metrics)
        except NotEnoughData as exc:
            console.print(f"[yellow]{exc}[/yellow]")

    _run(_impl)


@app.command("jobs")
def jobs_cmd(
    list_names: bool = typer.Option(False, "--list", help="List available job names"),
    limit: int = typer.Option(20),
) -> None:
    """Recent job run history."""
    settings = _settings()

    if list_names:
        from cta.scheduler.daemon import available_jobs

        console.print(", ".join(available_jobs()))
        return

    async def _impl():
        async with _resources(settings) as (engine, _http):
            from cta.db.session import session_scope

            async with session_scope(engine) as db:
                runs = (
                    await db.scalars(select(JobRun).order_by(JobRun.started_at.desc()).limit(limit))
                ).all()
                await engine.dispose()

        from cta.views.tables import jobs_table

        if runs:
            console.print(jobs_table(runs))
        else:
            console.print("[yellow]No jobs have run yet — try `cta scan`.[/yellow]")

    _run(_impl)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
