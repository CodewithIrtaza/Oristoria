"""Graph nodes: agent (and, later, tools).

T07: Adds tool binding, dynamic system prompts with document names,
and a tools node for RAG retrieval.
T10: Adds memory tools and cross-conversation memory support.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from langgraph.runtime import Runtime
    from psycopg_pool import AsyncConnectionPool

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, trim_messages
from langgraph.runtime import Runtime
from langgraph.prebuilt import ToolNode

from app.config import settings
from app.graph.state import AgentContext
from app.graph.tools import TOOLS
from app.llm.prompts import AGENT_SYSTEM_PROMPT


async def _get_document_names(conversation_id: str, pool: "AsyncConnectionPool | None") -> list[str]:
    """Fetch document filenames for a conversation."""
    if pool is None:
        return []
    async with pool.connection() as conn:
        rows = await conn.execute(
            "SELECT filename FROM documents WHERE conversation_id = %s ORDER BY created_at",
            (conversation_id,),
        )
        return [row[0] async for row in rows]


def make_agent_node(
    model: BaseChatModel,
    system_prompt: str | None = None,
) -> Callable[[dict[str, list[BaseMessage]], Runtime[AgentContext]], Any]:
    """Build the async agent node bound to a chat model with tools (if supported)."""

    # Bind tools to the model if supported (fake model doesn't support this)
    try:
        model_with_tools = model.bind_tools(TOOLS)
    except NotImplementedError:
        model_with_tools = model

    async def agent_node(
        state: dict[str, list[BaseMessage]], runtime: Runtime[AgentContext]
    ) -> dict:
        history = state["messages"]
        trimmed: list[BaseMessage] = trim_messages(
            history,
            token_counter=len,
            max_tokens=settings.history_token_budget,
            strategy="last",
            start_on="human",
            allow_partial=False,
            include_system=True,
        )

        # Build dynamic system prompt with document names and memory info
        conversation_id = runtime.context.conversation_id
        anon_id = runtime.context.anon_id
        pool = runtime.context.pool
        doc_names = await _get_document_names(conversation_id, pool)

        dynamic_prompt = system_prompt or AGENT_SYSTEM_PROMPT
        if doc_names:
            doc_list = "\n".join(f"- {name}" for name in doc_names)
            dynamic_prompt += f"\n\nDocuments attached to this conversation:\n{doc_list}"

        # Add memory context
        dynamic_prompt += (
            f"\n\nYou have access to long-term memory tools (save_memory, search_memory) "
            f"that persist across conversations for user {anon_id[:8]}... "
            f"Use them to remember user preferences and facts."
        )

        messages = [*trimmed]
        if dynamic_prompt:
            messages = [SystemMessage(content=dynamic_prompt), *messages]

        reply = await model_with_tools.ainvoke(
            messages,
            config={
                "configurable": {
                    "conversation_id": conversation_id,
                }
            },
        )
        return {"messages": [reply]}

    return agent_node


def make_tools_node() -> ToolNode:
    """Create the prebuilt ToolNode with our search_documents tool."""
    return ToolNode(TOOLS)


def should_continue(state: dict[str, list[BaseMessage]]) -> str:
    """Route to tools if the last message has tool calls, otherwise end."""
    last_message = state["messages"][-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return "end"


def user_message(content: str) -> HumanMessage:
    """Wrap raw input text as a HumanMessage for graph input."""
    return HumanMessage(content=content)