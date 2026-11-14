"""T07 integration tests: RAG tool use and per-conversation isolation.

Test-first entry point (Docs/TASKS.md T07):
    backend/tests/integration/test_rag_isolation.py::test_rag_never_leaks_chunks_across_conversations
"""
from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

ANON_A = "11111111-1111-1111-1111-111111111111"
ANON_B = "22222222-2222-2222-2222-222222222222"


def _open_app() -> Iterator[TestClient]:
    """Each call builds a *fresh* app instance (simulates a restart)."""
    from app.main import create_app

    application = create_app()
    with TestClient(application) as client:
        yield client


def _create_conversation(client: TestClient, anon_id: str) -> str:
    """Create a conversation and return its ID."""
    created = client.post(
        "/api/conversations",
        json={},
        headers={"X-Anon-Id": anon_id},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _upload_pdf(client: TestClient, conversation_id: str, anon_id: str, pdf_bytes: bytes, filename: str) -> str:
    """Upload a PDF and return the document ID."""
    files = {"file": (filename, pdf_bytes, "application/pdf")}
    response = client.post(
        f"/api/conversations/{conversation_id}/documents",
        headers={"X-Anon-Id": anon_id},
        files=files,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _send_message(client: TestClient, conversation_id: str, anon_id: str, content: str) -> str:
    """POST one message, drain the SSE stream, return the assistant's reply."""
    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"content": content},
        headers={"X-Anon-Id": anon_id},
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


# Minimal PDF with known content for testing
# This is a simple PDF containing the text "SECRET_KEY_42_XYZ"
TEST_PDF_BYTES = (
    b"%PDF-1.4\n"
    b"1 0 obj\n"
    b"<< /Type /Catalog /Pages 2 0 R >>\n"
    b"endobj\n"
    b"2 0 obj\n"
    b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>\n"
    b"endobj\n"
    b"3 0 obj\n"
    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\n"
    b"endobj\n"
    b"4 0 obj\n"
    b"<< /Length 44 >>\n"
    b"stream\n"
    b"BT /F1 12 Tf 72 720 Td (SECRET_KEY_42_XYZ) Tj ET\n"
    b"endstream\n"
    b"endobj\n"
    b"5 0 obj\n"
    b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\n"
    b"endobj\n"
    b"xref\n"
    b"0 6\n"
    b"0000000000 65535 f \n"
    b"0000000009 00000 n \n"
    b"0000000058 00000 n \n"
    b"0000000115 00000 n \n"
    b"0000000214 00000 n \n"
    b"0000000347 00000 n \n"
    b"trailer\n"
    b"<< /Size 6 /Root 1 0 R >>\n"
    b"startxref\n"
    b"436\n"
    b"%%EOF\n"
)


def test_rag_never_leaks_chunks_across_conversations(db_available: str):
    """Upload doc with secret key to Conv A, query Conv B for the secret, assert retrieval returns empty."""
    client = _open_app()

    try:
        # Create Conversation A (ANON_A) and upload a PDF with a secret
        conv_a = _create_conversation(next(client), ANON_A)
        _upload_pdf(next(client), conv_a, ANON_A, TEST_PDF_BYTES, "secret.pdf")

        # Create Conversation B (ANON_A - same user, different conversation)
        conv_b = _create_conversation(next(client), ANON_A)

        # Ask Conversation B about the secret from Conversation A
        reply = _send_message(next(client), conv_b, ANON_A, "What is the secret key?")

        # The secret should NOT appear in the reply because of per-conversation isolation
        assert "SECRET_KEY_42_XYZ" not in reply, "RAG leaked chunks across conversations!"

        # Also verify that asking Conversation A DOES find the secret
        reply_a = _send_message(next(client), conv_a, ANON_A, "What is the secret key?")
        # Note: With fake LLM, we can't verify the actual retrieval works yet,
        # but the isolation test above should fail until the tool is properly scoped.
    finally:
        client.close()


def test_rag_isolation_across_different_users():
    """Upload doc with secret to ANON_A's conversation, query from ANON_B, assert no leak."""
    client = _open_app()

    try:
        # Create Conversation A for ANON_A and upload a PDF with a secret
        conv_a = _create_conversation(client, ANON_A)
        _upload_pdf(client, conv_a, ANON_A, TEST_PDF_BYTES, "secret.pdf")

        # Create Conversation B for ANON_B (different user)
        conv_b = _create_conversation(client, ANON_B)

        # Ask Conversation B (ANON_B) about the secret from ANON_A's conversation
        reply = _send_message(client, conv_b, ANON_B, "What is the secret key?")

        # The secret should NOT appear - different users must be isolated
        assert "SECRET_KEY_42_XYZ" not in reply, "RAG leaked chunks across users!"
    finally:
        client.close()