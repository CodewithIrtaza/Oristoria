"""T03 integration tests: conversation persistence across app restarts.

Test-first entry point (Docs/TASKS.md T03):
    backend/tests/integration/test_persistence.py::test_conversation_survives_app_restart
"""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

ANON_A = "11111111-1111-1111-1111-111111111111"
ANON_B = "22222222-2222-2222-2222-222222222222"


@contextmanager
def _open_app() -> Iterator[TestClient]:
    """Each call builds a *fresh* app instance (simulates a restart)."""
    from app.main import create_app

    application = create_app()
    with TestClient(application) as client:
        yield client


def _send_message(client: TestClient, conversation_id: str, content: str) -> None:
    """POST one message and drain the SSE stream to completion."""
    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": content},
        headers={"X-Anon-Id": ANON_A},
    )
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]


def test_conversation_survives_app_restart():
    """Create conversation, send a message, restart the app, history intact."""
    # -- first app instance ------------------------------------------------
    with _open_app() as client:
        created = client.post(
            "/api/conversations",
            json={},
            headers={"X-Anon-Id": ANON_A},
        )
        assert created.status_code == 201, created.text
        conversation_id = created.json()["id"]

        _send_message(client, conversation_id, "Remember the word: banana")
    # leaving the context manager tears the app down: pool closed, graph dropped

    # -- app restart -------------------------------------------------------
    with _open_app() as client:
        listed = client.get(
            "/api/conversations", headers={"X-Anon-Id": ANON_A}
        )
        assert listed.status_code == 200
        assert any(item["id"] == conversation_id for item in listed.json()["items"])

        detail = client.get(
            f"/api/conversations/{conversation_id}",
            headers={"X-Anon-Id": ANON_A},
        )
        assert detail.status_code == 200, detail.text
        messages = detail.json()["messages"]
        roles = [m["role"] for m in messages]
        assert roles == ["user", "assistant"]
        assert messages[0]["content"] == "Remember the word: banana"
        assert messages[1]["content"] != ""


def test_foreign_anon_id_gets_404_not_403():
    """Another X-Anon-Id must never access a foreign conversation."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        created = client.post(
            "/api/conversations", json={}, headers={"X-Anon-Id": ANON_A}
        )
        assert created.status_code == 201
        conversation_id = created.json()["id"]

        # Foreign anon: all read paths must be 404 (never 403).
        assert (
            client.get(
                f"/api/conversations/{conversation_id}",
                headers={"X-Anon-Id": ANON_B},
            ).status_code
            == 404
        )
        listed = client.get("/api/conversations", headers={"X-Anon-Id": ANON_B})
        assert listed.status_code == 200
        assert listed.json()["items"] == []

        # Unknown id must look identical to "foreign".
        assert (
            client.get(
                f"/api/conversations/{uuid.uuid4()}",
                headers={"X-Anon-Id": ANON_A},
            ).status_code
            == 404
        )


def test_messages_post_rejects_foreign_or_missing_conversation():
    """The messages route must 404 for foreign / nonexistent threads."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        created = client.post(
            "/api/conversations", json={}, headers={"X-Anon-Id": ANON_A}
        )
        conversation_id = created.json()["id"]

        foreign = client.post(
            f"/api/conversations/{conversation_id}/messages",
            json={"content": "hi"},
            headers={"X-Anon-Id": ANON_B},
        )
        assert foreign.status_code == 404

        missing = client.post(
            f"/api/conversations/{uuid.uuid4()}/messages",
            json={"content": "hi"},
            headers={"X-Anon-Id": ANON_A},
        )
        assert missing.status_code == 404


def test_ready_reports_ready_when_the_database_is_reachable():
    """With the pool open, /api/ready pings the DB and returns 200."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/api/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}


def test_conversation_title_is_derived_from_the_first_user_message():
    """The sidebar title comes from the first message, not a bare 'New chat'."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        created = client.post(
            "/api/conversations", json={}, headers={"X-Anon-Id": ANON_A}
        )
        conversation_id = created.json()["id"]
        assert created.json()["title"] == "New chat"

        _send_message(client, conversation_id, "How do I bake bread?")

        listed = client.get("/api/conversations", headers={"X-Anon-Id": ANON_A})
        item = next(i for i in listed.json()["items"] if i["id"] == conversation_id)
        assert item["title"] == "How do I bake bread?"


def test_conversation_updated_at_moves_after_a_turn():
    """A turn bumps updated_at so the sidebar sorts by activity."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        created = client.post(
            "/api/conversations", json={}, headers={"X-Anon-Id": ANON_A}
        )
        conversation_id = created.json()["id"]
        before = created.json()["updated_at"]

        _send_message(client, conversation_id, "hello")

        detail = client.get(
            f"/api/conversations/{conversation_id}",
            headers={"X-Anon-Id": ANON_A},
        )
        assert detail.json()["conversation"]["updated_at"] >= before


def test_conversation_detail_exposes_message_ids_and_stopped_flag():
    """Messages carry stable ids and the stopped flag (TECH_DESIGN §4)."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        created = client.post(
            "/api/conversations", json={}, headers={"X-Anon-Id": ANON_A}
        )
        conversation_id = created.json()["id"]
        _send_message(client, conversation_id, "hello there")

        detail = client.get(
            f"/api/conversations/{conversation_id}",
            headers={"X-Anon-Id": ANON_A},
        )
        body = detail.json()
        assert set(body) == {"conversation", "messages", "documents"}
        assert body["documents"] == []
        for message in body["messages"]:
            assert message["id"]
            assert message["role"] in {"user", "assistant"}
            assert message["stopped"] is False
            assert message["tools"] == []
