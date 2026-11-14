"""Graph builder: compile the LangGraph StateGraph.

T07: Adds tools node and conditional edges for RAG tool use.
T10: Adds memory store for cross-conversation memory.
"""
from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore

from app.graph.nodes import AgentContext, make_agent_node, make_tools_node, should_continue
from app.graph.state import MessagesState
from app.llm.providers import get_chat_model


def build_graph() -> StateGraph:
    """Assemble the agent graph (uncompiled) with tools support."""
    model = get_chat_model()
    graph = StateGraph(MessagesState, context_schema=AgentContext)
    graph.add_node("agent", make_agent_node(model))
    graph.add_node("tools", make_tools_node())
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, {"tools": "tools", "end": END})
    graph.add_edge("tools", "agent")
    return graph


def compile_graph(checkpointer: BaseCheckpointSaver | None = None, store: BaseStore | None = None):
    """Compile the graph. A Postgres checkpointer arrives with Task 3, store with Task 10."""
    return build_graph().compile(checkpointer=checkpointer, store=store)