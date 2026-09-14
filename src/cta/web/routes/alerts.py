"""Global alerts feed (port of `cta alerts`)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import Alert, Project, Token
from cta.web.deps import get_db
from cta.web.queries import count_stmt
from cta.web.schemas import AlertOut, Page

router = APIRouter()


@router.get("/alerts", response_model=Page[AlertOut])
async def alerts(
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    level: Literal["info", "good", "warn", "critical"] | None = None,
    kind: Annotated[str | None, Query(max_length=64)] = None,
    project_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[AlertOut]:
    stmt = (
        select(Alert, Project.slug, Token.symbol)
        .outerjoin(Project, Alert.project_id == Project.id)
        .outerjoin(Token, Alert.token_id == Token.id)
        .order_by(Alert.created_at.desc(), Alert.id.desc())
    )
    if level:
        stmt = stmt.where(Alert.level == level)
    if kind:
        stmt = stmt.where(Alert.kind == kind)
    if project_id:
        stmt = stmt.where(Alert.project_id == project_id)

    total = await count_stmt(db, stmt)
    rows = (await db.execute(stmt.limit(limit).offset(offset))).all()
    items = [
        AlertOut(
            created_at=alert.created_at,
            level=alert.level,
            kind=alert.kind,
            message=alert.message,
            data=alert.data,
            project_id=alert.project_id,
            project_slug=slug,
            symbol=symbol,
        )
        for alert, slug, symbol in rows
    ]
    return Page(items=items, total=total, limit=limit, offset=offset)
