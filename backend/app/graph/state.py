"""LangGraph state definition and context schema.

Uses MessagesState (add-messages reducer) from langgraph.
AgentContext is the per-run context passed as the compiled graph's context_schema.
"""
from __future__ import annotations

from typing import Any

from langgraph.graph import MessagesState  # noqa: F401 – re-exported
from pydantic import BaseModel, ConfigDict


class AgentContext(BaseModel):
    """Per-run context passed as the compiled graph's context_schema."""

    conversation_id: str
    anon_id: str
    pool: Any = None
    store: Any = None  # BaseStore not Pydantic-compatible; use Any

    model_config = ConfigDict(arbitrary_types_allowed=True)


# MessagesState is the state type used throughout the graph.
# It provides an 'messages' key with the add-messages reducer.