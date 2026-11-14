"""LangGraph tool definitions.

T07: Implements search_documents tool for RAG retrieval.
"""
from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime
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


# Export all tools for the graph
TOOLS = [search_documents]