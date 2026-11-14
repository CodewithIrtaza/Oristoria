"""LangGraph tool definitions.

T07: Implements search_documents tool for RAG retrieval.
T10: Implements save_memory and search_memory tools for cross-conversation memory.
"""
from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore
from langchain_core.tools import tool

from app.graph.state import AgentContext
from app.rag.retriever import retrieve_chunks


@tool
async def search_documents(
    query: str,
    runtime: Runtime[AgentContext],
) -> list[dict[str, Any]]:
    """Search uploaded PDF documents for relevant information.

    Use this tool when the user asks questions that may be answered by
    documents they've uploaded in the current conversation. The search is
    automatically scoped to the current conversation only.

    Args:
        query: The search query - use keywords from the user's question

    Returns:
        List of relevant document chunks with metadata (content, page, filename, similarity)
    """
    pool: AsyncConnectionPool | None = getattr(runtime.context, "pool", None)
    if pool is None:
        return []

    conversation_id = runtime.context.conversation_id
    chunks = await retrieve_chunks(query, conversation_id, pool, top_k=4)
    return chunks


@tool
async def save_memory(
    key: str,
    value: str,
    runtime: Runtime[AgentContext],
) -> dict[str, str]:
    """Save a fact or preference to long-term memory.

    Use this when the user explicitly states a stable fact about themselves
    (e.g., "I'm a frontend engineer", "I prefer dark mode", "My name is Alice").

    Args:
        key: A short, descriptive key for the memory (e.g., "name", "role", "preferences")
        value: The fact or preference to remember

    Returns:
        Confirmation with the saved key
    """
    store: BaseStore | None = getattr(runtime.context, "store", None)
    if store is None:
        return {"status": "error", "message": "Memory store not available"}

    anon_id = getattr(runtime.context, "anon_id", None)
    if not anon_id:
        return {"status": "error", "message": "Anonymous ID not available"}

    namespace = ("memories", anon_id)
    await store.aput(namespace, key, {"value": value})
    return {"status": "saved", "key": key, "value": value}


@tool
async def search_memory(
    query: str,
    runtime: Runtime[AgentContext],
) -> list[dict[str, Any]]:
    """Search long-term memory for relevant facts.

    Use this when the user asks about something they may have mentioned
    in a previous conversation, or when you need to recall user preferences.

    Args:
        query: Search query - use keywords from the user's question

    Returns:
        List of matching memories with keys and values
    """
    store: BaseStore | None = getattr(runtime.context, "store", None)
    if store is None:
        return []

    anon_id = getattr(runtime.context, "anon_id", None)
    if not anon_id:
        return []

    namespace = ("memories", anon_id)
    # Search by listing all keys and filtering (simple approach)
    # For production, consider using a vector store for memories too
    items = await store.alist(namespace)
    results = []
    for item in items:
        if query.lower() in item.key.lower() or query.lower() in str(item.value).lower():
            results.append({
                "key": item.key,
                "value": item.value.get("value") if isinstance(item.value, dict) else item.value,
            })
    return results


# Export all tools for the graph
TOOLS = [search_documents, save_memory, search_memory]