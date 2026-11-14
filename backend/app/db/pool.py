"""psycopg 3 async connection pool.

Opened in app lifespan; closed on shutdown. Uses autocommit=True and
dict_row as required by AsyncPostgresSaver (Docs/AGENTS.md).

The pool is owned by the application instance (`app.state.pool`) rather
than a module global, so two app instances (integration tests simulate a
restart) never close each other's connections.
"""
from __future__ import annotations

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool


def _normalise_dsn(dsn: str) -> str:
    """psycopg does not understand SQLAlchemy-style "+psycopg" suffixes."""
    return dsn.replace("+psycopg", "", 1)


async def open_pool(dsn: str) -> AsyncConnectionPool:
    """Open an async connection pool (autocommit + dict_row)."""
    pool = AsyncConnectionPool(
        _normalise_dsn(dsn),
        kwargs={"autocommit": True, "row_factory": dict_row},
        open=False,
    )
    await pool.open()
    return pool


async def close_pool(pool: AsyncConnectionPool | None) -> None:
    """Close an async connection pool, ignoring an already-closed pool."""
    if pool is not None:
        await pool.close()
