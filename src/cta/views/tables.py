"""Rich renderers: rankings, project ficha, security report, alerts, news."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from cta.db.models import AlertLevel
from cta.util import aware

LEVEL_STYLE = {
    AlertLevel.GOOD: "green",
    AlertLevel.INFO: "cyan",
    AlertLevel.WARN: "yellow",
    AlertLevel.CRITICAL: "red",
}


def _short(value: float | None, prefix: str = "$") -> str:
    if value is None:
        return "—"
    magnitude = abs(value)
    for div, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if magnitude >= div:
            return f"{prefix}{value / div:.2f}{suffix}"
    if magnitude < 1:
        return f"{prefix}{value:.6f}".rstrip("0").rstrip(".")
    return f"{prefix}{value:,.2f}" if prefix == "$" else f"{value:.4f}"


def _pct(value: float | None) -> str:
    if value is None:
        return "—"
    style = "green" if value >= 0 else "red"
    return Text(f"{value:+.1f}%", style=style)


def _ago(dt: datetime | None) -> str:
    dt = aware(dt)
    if dt is None:
        return "—"
    delta = (datetime.now(UTC) - dt).total_seconds()
    if delta < 3600:
        return f"{max(0, int(delta // 60))}m ago"
    if delta < 86400:
        return f"{int(delta // 3600)}h ago"
    return f"{int(delta // 86400)}d ago"


def score_cell(value: float | None) -> Text:
    if value is None:
        return Text("—", style="dim")
    style = "green" if value >= 70 else ("yellow" if value >= 45 else "red")
    return Text(f"{value:.0f}", style=f"bold {style}")


def top_table(rows: list[tuple], limit: int = 25) -> Table:
    """rows: (project, token, score) tuples."""
    table = Table(title=f"★ Top projects by risk-adjusted score (showing {min(limit, len(rows))})", expand=True)
    table.add_column("#", justify="right", style="dim")
    table.add_column("Project", style="bold")
    table.add_column("Chain", style="dim")
    table.add_column("Status", style="magenta")
    table.add_column("Alpha", justify="right")
    table.add_column("Final", justify="right")
    table.add_column("Sec", justify="right")
    table.add_column("Fund", justify="right")
    table.add_column("Mkt", justify="right")
    table.add_column("Liq", justify="right", style="dim")
    table.add_column("Conf", justify="right", style="dim")

    for i, (project, token, score) in enumerate(rows, 1):
        status_style = {
            "HIGH_CONVICTION": "bold green",
            "BLOCKED": "bold red",
            "WATCHLIST": "yellow",
        }.get(project.status, "white")
        table.add_row(
            str(i),
            Text(f"{token.symbol}", style="bold") + Text(f" ({project.name[:20]})", style="dim"),
            token.chain,
            Text(project.status, style=status_style),
            score_cell(score.alpha),
            score_cell(score.risk_adjusted),
            score_cell(score.security),
            score_cell(score.fundamental),
            score_cell(score.market),
            _short(score.features.get("liquidity_usd") if score.features else None),
            f"{score.confidence:.0f}" if score.confidence is not None else "—",
        )
    return table


def alerts_table(alerts: list[Any]) -> Table:
    table = Table(title="⚠ Alerts (latest)", expand=True)
    table.add_column("When", style="dim", justify="right")
    table.add_column("Level")
    table.add_column("Message")
    for alert in alerts:
        table.add_row(
            _ago(alert.created_at),
            Text(alert.level.upper(), style=LEVEL_STYLE.get(alert.level, "white")),
            alert.message,
        )
    return table


def news_table(items: list[Any]) -> Table:
    table = Table(title="📰 Latest news", expand=True)
    table.add_column("When", style="dim", justify="right")
    table.add_column("Source", style="cyan")
    table.add_column("Title", style="bold")
    for item in items:
        table.add_row(_ago(item.published_at), item.source or "—", item.title[:120])
    return table


def security_panel(token_symbol: str, assessment: Any) -> Panel:
    if assessment is None:
        return Panel(Text("No security assessment available yet.", style="yellow"),
                     title=f"🔒 Security — {token_symbol}")
    lines = [Text(f"Score: {assessment.score:.0f}/100", style="bold " + ("red" if assessment.veto else "green"))]
    if assessment.veto:
        lines.append(Text("HARD VETO — project blocked", style="bold red"))
    findings = assessment.findings or []
    if findings:
        lines.append(Text(""))
        for f in findings:
            style = {"critical": "bold red", "high": "red", "medium": "yellow"}.get(f.get("severity"), "white")
            lines.append(Text(f"• [{f.get('severity', '?').upper()}] {f.get('message')}", style=style))
    else:
        lines.append(Text("No risk flags detected.", style="green"))
    lines.append(Text(f"\nsource: {assessment.source} · {_ago(assessment.assessed_at)}", style="dim"))
    return Panel(Group(*lines), title=f"🔒 Security — {token_symbol}", border_style="red" if assessment.veto else "green")


def _score_line(label: str, value: float | None) -> Text:
    return Text.assemble(
        (f"{label:<14}", "dim"),
        (score_cell_plain(value), "bold"),
    )


def score_cell_plain(value: float | None) -> str:
    return f"{value:.0f}/100" if value is not None else "   n/a "


def inspect_ficha(project: Any, token: Any, score: Any, market: Any, features: dict | None) -> Panel:
    features = features or {}
    if score is not None:
        subs = Text()
        for label, key in (
            ("Fundamental", score.fundamental),
            ("Market", score.market),
            ("On-chain", score.onchain),
            ("Narrative", score.narrative),
            ("Tokenomics", score.tokenomics),
            ("Security", score.security),
            ("Developers", score.developers),
        ):
            subs.append(Text(f"{label:<14}", style="dim"))
            subs.append(Text(score_cell_plain(key), style="bold green" if (key or 0) >= 70 else "bold yellow" if (key or 0) >= 45 else "bold red"))
            subs.append("\n")

        header = Text.assemble(
            (f"{token.symbol}", "bold cyan"),
            (f"  ·  {project.name}\n", "bold"),
            (f"{token.chain} · {token.address[:10]}… · status ", "dim"),
            (project.status, "bold magenta"),
        )
        scores_block = Text.assemble(
            ("ALPHA ", "bold"), (score_cell_plain(score.alpha), "bold cyan"),
            ("   FINAL ", "bold"), (score_cell_plain(score.risk_adjusted), "bold green"),
            ("   CONFIDENCE ", "bold"), (score_cell_plain(score.confidence), "dim"),
            ("\n\n",),
        ) + subs
        body = Group(header, Text(""), scores_block)
    else:
        body = Text("Not scored yet — run `cta scan` first.", style="yellow")

    if market is not None:
        market_block = Text()
        market_block.append(Text.assemble(("MCAP ", "dim"), (_short(market.market_cap_usd or market.fdv_usd), "bold")))
        market_block.append(Text.assemble(("   LIQUIDITY ", "dim"), (_short(market.liquidity_usd), "bold")))
        market_block.append(Text.assemble(("   VOL 24H ", "dim"), (_short(market.volume_24h_usd), "bold")))
        market_block.append(Text.assemble(("   PRICE ", "dim"), (_short(market.price_usd), "bold")))
        market_block.append(Text.assemble(("   24H ", "dim"), _pct(market.price_change_24h_pct)))
        body = Group(body, Text(""), market_block)

    growth_items = [
        ("Liquidity 7d", features.get("liquidity_7d_pct")),
        ("TVL 7d", features.get("tvl_7d_pct")),
        ("TVL 30d", features.get("tvl_30d_pct")),
        ("Vol 7d", features.get("volume_7d_pct")),
        ("Price 7d", features.get("price_7d_pct")),
        ("News 7d", features.get("news_count_7d")),
        ("GitHub 30d", features.get("github_commits_30d")),
    ]
    growth_block = Text()
    any_growth = False
    for label, value in growth_items:
        if value is None:
            continue
        any_growth = True
        rendered = _pct(value) if isinstance(value, float) else Text(f"{value}", style="bold")
        growth_block.append(Text.assemble((f"{label:<14}", "dim"), rendered, ("   ",)))
    if any_growth:
        body = Group(body, Text(""), Text("GROWTH", style="bold dim"), growth_block)

    return Panel(
        body,
        title=f"📄 {token.symbol} — project ficha",
        border_style="cyan",
        subtitle=f"score {score.version} · {_ago(score.computed_at)}" if score else None,
    )


def jobs_table(runs: list[Any]) -> Table:
    table = Table(title="Recent job runs", expand=True)
    table.add_column("Job", style="bold")
    table.add_column("Started", style="dim", justify="right")
    table.add_column("Duration", justify="right")
    table.add_column("Status")
    table.add_column("Stats", style="dim")
    for run in runs:
        finished = aware(run.finished_at)
        started = aware(run.started_at)
        duration = (
            f"{(finished - started).total_seconds():.1f}s" if finished and started else "—"
        )
        status_style = {"ok": "green", "partial": "yellow", "error": "red"}.get(run.status, "white")
        table.add_row(
            run.job_name,
            _ago(run.started_at),
            duration,
            Text(run.status.upper(), style=f"bold {status_style}"),
            str(run.stats)[:80] if run.stats else (run.error or "")[:80],
        )
    return table
