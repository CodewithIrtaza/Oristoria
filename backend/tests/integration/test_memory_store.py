"""T10 integration tests: Cross-conversation memory (LangGraph Store).

Test-first entry point (Docs/TASKS.md T10):
    backend/tests/integration/test_memory_store.py::test_fact_saved_in_thread_1_recalled_in_thread_2
"""
from __future__ import annotations

import uuid
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

ANON_A = "11111111-1111-1111-1111-111111111111"


@contextmanager
def _open_app() -> TestClient:
    """Each call builds a *fresh* app instance (simulates a restart)."""
    from app.main import create_app

    application = create_app()
    with TestClient(application) as client:
        yield client


def _send_message(client: TestClient, conversation_id: str, content: str) -> str:
    """POST one message, drain the SSE stream, return the assistant's reply."""
    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": content},
        headers={"X-Anon-Id": ANON_A},
    )
    assert response.status_code == 200, response.text
    assert "text/event-stream" in response.headers["content-type"]

    # Parse SSE stream and accumulate assistant content
    full_content = ""
    for line in response.iter_lines():
        if line.startswith("data: "):
            import json
            data = json.loads(line[6:])
            if "delta" in data:
                full_content += data["delta"]
    return full_content


def test_fact_saved_in_thread_1_recalled_in_thread_2():
    """Prompt thread 1 with personal fact, start new thread 2, assert response acknowledges the fact."""
    with _open_app() as client:
        # Create Conversation 1
        conv1 = client.post("/api/conversations", json={}, headers={"X-Anon-Id": ANON_A})
        assert conv1.status_code == 201
        conversation_id_1 = conv1.json()["id"]

        # Tell the assistant a personal fact in thread 1
        reply1 = _send_message(client, conversation_id_1, "My name is Alice and I'm a frontend engineer using Vue.")
        # The fact should be saved to the cross-conversation memory store

        # Create Conversation 2 (new thread, same user)
        conv2 = client.post("/api/conversations", json={}, headers={"X-Anon-Id": ANON_A})
        assert conv2.status_code == 201
        conversation_id_2 = conv2.json()["id"]

        # Ask the assistant about the fact in thread 2
        reply2 = _send_message(client, conversation_id_2, "What's my name and what do I do?")

        # The assistant should recall the fact from thread 1
        # Note: With fake LLM, this test will fail until the memory store is implemented
        # and the agent is configured to use it
        assert "Alice" in reply2, f"Expected 'Alice' in reply, got: {reply2}"
        assert "frontend" in reply2.lower(), f"Expected 'frontend' in reply, got: {reply2}"
        assert "Vue" in reply2, f"Expected 'Vue' in reply, got: {reply2}"


def test_memory_list_endpoint():
    """GET /api/memory lists memories stored for the anonymous ID."""
    with _open_app() as client:
        # This will fail until the endpoint is implemented
        response = client.get("/api/memory", headers={"X-Anon-Id": ANON_A})
        # Should return 200 with list of memories
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        # Each memory should have key, value, created_at


def test_memory_delete_endpoint():
    """DELETE /api/memory wipes all stored profile memories."""
    with _open_app() as client:
        # This will fail until the endpoint is implemented
        response = client.delete("/api/memory", headers={"X-Anon-Id": ANON_A})
        assert response.status_code == 204

        # Verify memories are gone
        response = client.get("/api/memory", headers={"X-Anon-Id": ANON_A})
        assert response.status_code == 200
        assert response.json()["items"] == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])