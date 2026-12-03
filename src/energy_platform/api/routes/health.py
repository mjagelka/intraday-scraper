"""Liveness and readiness endpoints (Kubernetes probes)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from energy_platform.api.routes.deps import get_session

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness: the process is up and serving."""
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "Database unavailable"}})
async def ready(session: Annotated[AsyncSession, Depends(get_session)]) -> dict[str, str]:
    """Readiness: the database is reachable."""
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ready"}
