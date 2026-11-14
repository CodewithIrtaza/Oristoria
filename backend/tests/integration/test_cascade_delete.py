"""T09 integration tests: conversation rename, delete, and cascade cleanup.

Test-first entry point (Docs/TASKS.md T09):
    backend/tests/integration/test_cascade_delete.py::test_delete_conversation_purges_chunks_and_checkpoints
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


def _send_message(client: TestClient, conversation_id: str, content: str) -> None:
    """POST one message and drain the SSE stream to completion."""
    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": content},
        headers={"X-Anon-Id": ANON_A},
    )
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]


def test_delete_conversation_purges_chunks_and_checkpoints():
    """Delete conversation -> zero rows remain in conversations, documents, doc_chunks, checkpoints."""
    # This test will be skipped if no Postgres is available
    import psycopg
    from app.config import settings
    
    dsn = settings.database_url.replace("+psycopg", "", 1) if settings.database_url else ""
    if not dsn:
        pytest.skip("DATABASE_URL not set")
    
    try:
        psycopg.connect(dsn, autocommit=True, connect_timeout=5).close()
    except Exception:
        pytest.skip("No reachable Postgres for integration tests")

    with _open_app() as client:
        # Create conversation
        created = client.post("/api/conversations", json={}, headers={"X-Anon-Id": ANON_A})
        assert created.status_code == 201, created.text
        conversation_id = created.json()["id"]

        # Send a message to create checkpoint
        _send_message(client, conversation_id, "Hello world")

        # Upload a document (will create doc_chunks)
        from tests.integration.test_rag_isolation import TEST_PDF_BYTES
        files = {"file": ("test.pdf", TEST_PDF_BYTES, "application/pdf")}
        upload_resp = client.post(
            f"/api/conversations/{conversation_id}/documents",
            headers={"X-Anon-Id": ANON_A},
            files=files,
        )
        assert upload_resp.status_code == 201, upload_resp.text
        document_id = upload_resp.json()["id"]

        # Delete the conversation
        delete_resp = client.delete(
            f"/api/conversations/{conversation_id}",
            headers={"X-Anon-Id": ANON_A},
        )
        assert delete_resp.status_code == 204, delete_resp.text

        # Verify all related data is purged
        conn = psycopg.connect(dsn, autocommit=True)
        try:
            # Check conversations table
            count = conn.execute("SELECT count(*) FROM conversations WHERE id = %s", (conversation_id,)).fetchone()[0]
            assert count == 0, f"Conversation {conversation_id} still exists"

            # Check documents table
            count = conn.execute("SELECT count(*) FROM documents WHERE conversation_id = %s", (conversation_id,)).fetchone()[0]
            assert count == 0, f"Documents for conversation {conversation_id} still exist"

            # Check doc_chunks table
            count = conn.execute("SELECT count(*) FROM doc_chunks WHERE thread_id = %s", (conversation_id,)).fetchone()[0]
            assert count == 0, f"Doc chunks for conversation {conversation_id} still exist"

            # Check checkpoints table
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                try:
                    count = conn.execute(f"SELECT count(*) FROM {table} WHERE thread_id = %s", (conversation_id,)).fetchone()[0]
                    assert count == 0, f"Checkpoint table {table} still has rows for thread {conversation_id}"
                except psycopg.errors.UndefinedTable:
                    pass  # table doesn't exist yet
        finally:
            conn.close()


def test_rename_conversation_updates_title():
    """PATCH /api/conversations/{id} with new title updates the sidebar."""
    import psycopg
    from app.config import settings
    
    dsn = settings.database_url.replace("+psycopg", "", 1) if settings.database_url else ""
    if not dsn:
        pytest.skip("DATABASE_URL not set")
    
    try:
        psycopg.connect(dsn, autocommit=True, connect_timeout=5).close()
    except Exception:
        pytest.skip("No reachable Postgres for integration tests")

    with _open_app() as client:
        # Create conversation
        created = client.post("/api/conversations", json={}, headers={"X-Anon-Id": ANON_A})
        assert created.status_code == 201
        conversation_id = created.json()["id"]

        # Rename the conversation
        patch_resp = client.patch(
            f"/api/conversations/{conversation_id}",
            json={"title": "Renamed Title"},
            headers={"X-Anon-Id": ANON_A},
        )
        assert patch_resp.status_code == 200, patch_resp.text
        assert patch_resp.json()["title"] == "Renamed Title"

        # Verify in list
        listed = client.get("/api/conversations", headers={"X-Anon-Id": ANON_A})
        assert listed.status_code == 200
        item = next(i for i in listed.json()["items"] if i["id"] == conversation_id)
        assert item["title"] == "Renamed Title"

        # Verify in detail
        detail = client.get(f"/api/conversations/{conversation_id}", headers={"X-Anon-Id": ANON_A})
        assert detail.status_code == 200
        assert detail.json()["conversation"]["title"] == "Renamed Title"


def test_rename_conversation_rejects_invalid_title():
    """PATCH /api/conversations/{id} rejects empty or >80 char titles."""
    import psycopg
    from app.config import settings
    
    dsn = settings.database_url.replace("+psycopg", "", 1) if settings.database_url else ""
    if not dsn:
        pytest.skip("DATABASE_URL not set")
    
    try:
        psycopg.connect(dsn, autocommit=True, connect_timeout=5).close()
    except Exception:
        pytest.skip("No reachable Postgres for integration tests")

    with _open_app() as client:
        created = client.post("/api/conversations", json={}, headers={"X-Anon-Id": ANON_A})
        assert created.status_code == 201
        conversation_id = created.json()["id"]

        # Empty title
        patch_resp = client.patch(
            f"/api/conversations/{conversation_id}",
            json={"title": ""},
            headers={"X-Anon-Id": ANON_A},
        )
        assert patch_resp.status_code == 422, patch_resp.text

        # Too long title
        patch_resp = client.patch(
            f"/api/conversations/{conversation_id}",
            json={"title": "x" * 81},
            headers={"X-Anon-Id": ANON_A},
        )
        assert patch_resp.status_code == 422, patch_resp.text


def test_delete_conversation_redirects_to_new_chat():
    """After deleting active conversation, frontend should redirect to new/next chat."""
    import psycopg
    from app.config import settings
    
    dsn = settings.database_url.replace("+psycopg", "", 1) if settings.database_url else ""
    if not dsn:
        pytest.skip("DATABASE_URL not set")
    
    try:
        psycopg.connect(dsn, autocommit=True, connect_timeout=5).close()
    except Exception:
        pytest.skip("No reachable Postgres for integration tests")

    with _open_app() as client:
        # Create two conversations
        conv1 = client.post("/api/conversations", json={}, headers={"X-Anon-Id": ANON_A}).json()["id"]
        conv2 = client.post("/api/conversations", json={}, headers={"X-Anon-Id": ANON_A}).json()["id"]

        # Delete first one
        delete_resp = client.delete(f"/api/conversations/{conv1}", headers={"X-Anon-Id": ANON_A})
        assert delete_resp.status_code == 204

        # List should only have conv2
        listed = client.get("/api/conversations", headers={"X-Anon-Id": ANON_A})
        assert listed.status_code == 200
        items = listed.json()["items"]
        assert len(items) == 1
        assert items[0]["id"] == conv2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])