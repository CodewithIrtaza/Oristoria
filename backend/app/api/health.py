"""Health check router.

`/health` is liveness-only: it never touches the database, so Neon can
scale to zero behind it (Docs/TECH_DESIGN.md §8).
`/ready` is readiness: it pings the database and reports 503 when the
pool is missing or the ping fails.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    """Liveness check. Does not touch the DB."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness check. Pings the DB; 503 when the database is unreachable."""
    pool = getattr(request.app.state, "pool", None)
    if pool is None:
        return JSONResponse({"status": "not_ready"}, status_code=503)
    try:
        async with pool.connection() as conn:
            await conn.execute("select 1")
    except Exception:
        return JSONResponse({"status": "not_ready"}, status_code=503)
    return JSONResponse({"status": "ready"})
