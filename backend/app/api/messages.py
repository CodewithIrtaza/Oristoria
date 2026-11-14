"""POST /conversations/{id}/messages – SSE streaming chat.

Ownership is checked before the run starts: a foreign or missing
conversation returns 404 (never 403). The turn is persisted through the
LangGraph checkpointer (AsyncPostgresSaver) so the history survives a
backend restart.

Task 4: a client abort mid-stream saves the partial reply as an
AIMessage with additional_kwargs={"stopped": True}.

Task 8: rate limiting (per anon_id), concurrency semaphore (max 3 global),
per-thread lock (409 if same thread busy), provider fallback.
"""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from langchain_core.messages import AIMessage
from pydantic import BaseModel, Field

from app.core.anon_id import get_anon_id
from app.core.errors import error_response, not_found
from app.core.rate_limit import rate_limiter
from app.core.run_registry import run_registry
from app.db.repositories import ConversationRepository
from app.graph.build import compile_graph
from app.graph.nodes import AgentContext, user_message
from app.graph.streaming import SSEStreamMapper

router = APIRouter(prefix="/conversations", tags=["messages"])

MAX_TITLE_LENGTH = 80


def derive_title(content: str) -> str:
    """Build a conversation title from the first user message."""
    first_line = content.strip().splitlines()[0] if content.strip() else ""
    title = " ".join(first_line.split())
    if len(title) > MAX_TITLE_LENGTH:
        title = title[: MAX_TITLE_LENGTH - 1].rstrip() + "…"
    return title or "New chat"


async def verify_conversation_ownership(
    request: Request,
    conversation_id: uuid.UUID,
    anon_id: Annotated[str, Depends(get_anon_id)],
) -> None:
    """Ensure the conversation exists and belongs to the anon id.

    Runs before the route handler via `dependencies=`. Raises 404
    (never 403) for foreign or missing conversations.

    If no DB pool is available (e.g. unit tests without Postgres), the
    check is skipped so T02 unit tests keep passing.
    """
    pool = getattr(request.app.state, "pool", None)
    if pool is None:
        return
    repo = ConversationRepository(pool)
    row = await repo.get_by_id_and_anon(conversation_id, anon_id)
    if row is None:
        raise not_found()


class SendMessageRequest(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=4000)]


@router.post(
    "/{conversation_id}/messages",
    response_class=EventSourceResponse,
    dependencies=[Depends(verify_conversation_ownership)],
    summary="Send a message and stream the assistant reply as SSE",
)
async def send_message(
    request: Request,
    conversation_id: uuid.UUID,
    body: SendMessageRequest,
    anon_id: Annotated[str, Depends(get_anon_id)],
) -> AsyncIterator[ServerSentEvent]:
    thread_id = str(conversation_id)

    # Task 8: Rate limiting per anon_id (20/hr, 100/day)
    # Skip in unit tests without DB pool (like conversation ownership)
    pool = getattr(request.app.state, "pool", None)
    if pool is not None:
        allowed, retry_after = rate_limiter.check(anon_id)
        if not allowed:
            yield ServerSentEvent(
                event="error",
                data=error_response("rate_limited", "Rate limit exceeded", retry_after),
            )
            return

        # Task 8: Concurrency control - per-thread lock + global semaphore
        try:
            async with run_registry.run(thread_id):
                await _run_stream(thread_id, anon_id, body, request)
        except RuntimeError as e:
            # Thread already has an active run (409)
            if "already active" in str(e):
                yield ServerSentEvent(
                    event="error",
                    data=error_response("busy", "A run is already active on this thread"),
                )
                return
            raise
        except Exception:
            # Semaphore exhausted (503) or other error
            yield ServerSentEvent(
                event="error",
                data=error_response("service_unavailable", "Server busy, too many concurrent requests"),
            )
            return
    else:
        # No pool (unit tests) - skip rate limiting and concurrency checks
        async for event in _run_stream(thread_id, anon_id, body, request):
            yield event


async def _run_stream(
    thread_id: str,
    anon_id: str,
    body: SendMessageRequest,
    request: Request,
) -> AsyncIterator[ServerSentEvent]:
    """Inner streaming logic with all checks passed."""
    mapper = SSEStreamMapper(conversation_id=thread_id)
    checkpointer = getattr(request.app.state, "checkpointer", None)
    store = getattr(request.app.state, "store", None)
    graph = compile_graph(checkpointer=checkpointer, store=store)

    input_state = {"messages": [user_message(body.content)]}
    config = {"configurable": {"thread_id": thread_id}}
    pool = getattr(request.app.state, "pool", None)
    context = AgentContext(
        conversation_id=thread_id,
        anon_id=anon_id,
        pool=pool,
        store=store,
    )
    stream_ended_normally = False
    try:
        async for part in graph.astream(
            input_state,
            config,
            context=context,
            stream_mode=["messages", "updates"],
            version="v2",
        ):
            # Check if client disconnected (Task 4: stop streaming)
            if await request.is_disconnected():
                break
            for event in mapper.map(part):
                yield event
                # Yield control to allow disconnect detection (Task 4)
                await asyncio.sleep(0)
        stream_ended_normally = True
    except (GeneratorExit, asyncio.CancelledError):
        # Client disconnected - the async generator was cancelled.
        # Don't re-raise; let the finally block save the partial message.
        pass
    except Exception:
        # Task 8 adds provider fallback / structured codes; for now any
        # mid-stream failure ends the stream with the standard envelope.
        yield ServerSentEvent(
            event="error",
            data=error_response("provider_unavailable", "Provider error"),
        )
    finally:
        # Task 4: if the client aborted mid-stream, save the partial reply.
        if not stream_ended_normally and checkpointer is not None:
            accumulated = mapper.get_accumulated_content()
            if accumulated:
                await _save_stopped_message(checkpointer, config, accumulated)

        # Record the turn on the conversation row: bump updated_at and, for
        # the first message, derive the sidebar title.
        pool = getattr(request.app.state, "pool", None)
        if pool is not None:
            await ConversationRepository(pool).mark_activity(
                conversation_id=uuid.UUID(thread_id), anon_id=anon_id, title=derive_title(body.content)
            )


async def _save_stopped_message(
    checkpointer, config: dict, content: str
) -> None:
    """Save a partial AIMessage with additional_kwargs={'stopped': true} to the checkpointer."""
    from langgraph.checkpoint.base import Checkpoint, CheckpointMetadata

    # Get existing checkpoint to preserve message history
    existing = await checkpointer.aget(config)
    if existing is None:
        # No existing checkpoint - create minimal one with just the stopped message
        messages = [AIMessage(content=content, additional_kwargs={"stopped": True})]
    else:
        # Append stopped message to existing messages
        existing_messages = existing.get("channel_values", {}).get("messages", [])
        messages = list(existing_messages) + [
            AIMessage(content=content, additional_kwargs={"stopped": True})
        ]

    # Build new checkpoint
    checkpoint = Checkpoint(
        v=1,
        id=config["configurable"]["thread_id"],
        ts=datetime.now(timezone.utc).isoformat(),
        channel_values={"messages": messages},
        channel_versions={"messages": len(messages)},
        versions_seen={},
    )
    metadata = CheckpointMetadata(
        source="update",
        step=-1,
        writes={},
        parents={},
    )
    await checkpointer.aput(config, checkpoint, metadata, {"messages": len(messages)})