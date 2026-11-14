"""Memory router: list and delete cross-conversation memories.

Uses LangGraph AsyncPostgresStore with namespace ("memories", anon_id).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.core.anon_id import get_anon_id

router = APIRouter(prefix="/memory", tags=["memory"])


def _store(request: Request):
    store = getattr(request.app.state, "store", None)
    if store is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail="Memory store not available")
    return store


@router.get("", summary="List all memories for the current anon id")
async def list_memories(
    request: Request,
    anon_id: Annotated[str, Depends(get_anon_id)],
) -> dict:
    """Return all memories stored for the anonymous ID."""
    store = _store(request)
    namespace = ("memories", anon_id)
    items = await store.alist(namespace)
    return {
        "items": [
            {
                "key": item.key,
                "value": item.value.get("value") if isinstance(item.value, dict) else item.value,
                "created_at": item.created_at.isoformat() if item.created_at else None,
                "updated_at": item.updated_at.isoformat() if item.updated_at else None,
            }
            for item in items
        ]
    }


@router.delete("", status_code=204, summary="Delete all memories for the current anon id")
async def delete_memories(
    request: Request,
    anon_id: Annotated[str, Depends(get_anon_id)],
) -> None:
    """Wipe all stored profile memories for the anonymous ID."""
    store = _store(request)
    namespace = ("memories", anon_id)
    items = await store.alist(namespace)
    for item in items:
        await store.adelete(namespace, item.key)
    return None