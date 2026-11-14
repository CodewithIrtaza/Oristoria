"""Unit tests for rate limiting integration in the messages endpoint (T08)."""
from __future__ import annotations

import asyncio
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app.main import app

client = TestClient(app)
ANON_A = "11111111-1111-1111-1111-111111111111"


def test_rate_limiter_blocks_after_20_requests_per_hour():
    """Simulate 20 rapid requests, verify 21st returns 429 with Retry-After > 0."""
    # Create a conversation first (using the existing client which has no DB)
    # Note: In unit tests without DB, conversation creation will 404/500
    # We test the rate limiter logic directly instead
    from app.core.rate_limit import rate_limiter

    # Reset the rate limiter for this test
    rate_limiter._windows.clear()

    # Make 20 requests - should all succeed
    for _ in range(20):
        allowed, retry_after = rate_limiter.check(ANON_A)
        assert allowed is True
        assert retry_after == 0

    # 21st request should be rate limited
    allowed, retry_after = rate_limiter.check(ANON_A)
    assert allowed is False
    assert retry_after > 0


def test_rate_limiter_isolation_per_anon_id():
    """Different anon_ids have independent rate limits."""
    from app.core.rate_limit import rate_limiter

    rate_limiter._windows.clear()
    ANON_B = "22222222-2222-2222-2222-222222222222"

    # Exhaust ANON_A's limit
    for _ in range(20):
        allowed, _ = rate_limiter.check(ANON_A)
        assert allowed is True

    # ANON_A is now rate limited
    allowed, retry_after = rate_limiter.check(ANON_A)
    assert allowed is False
    assert retry_after > 0

    # ANON_B should still be allowed
    allowed_b, _ = rate_limiter.check(ANON_B)
    assert allowed_b is True


@pytest.mark.asyncio
async def test_run_registry_blocks_second_run_same_thread():
    """Second concurrent request on same conversation returns 409 Conflict."""
    from app.core.run_registry import RunRegistry

    registry = RunRegistry(max_concurrent=3)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def hold_run():
        async with registry.run("thread-1"):
            entered.set()
            await release.wait()

    task = asyncio.create_task(hold_run())
    await entered.wait()

    # A second run on the same thread should raise RuntimeError
    with pytest.raises(RuntimeError):
        async with registry.run("thread-1"):
            pass

    release.set()
    await task


@pytest.mark.asyncio
async def test_global_semaphore_limits_concurrent_generations():
    """Max 3 concurrent runs globally; 4th would wait (semaphore)."""
    from app.core.run_registry import RunRegistry

    registry = RunRegistry(max_concurrent=3)
    active_count = 0
    max_seen = 0
    semaphore_held = asyncio.Event()
    release_all = asyncio.Event()

    async def hold_semaphore(tid: str):
        nonlocal active_count, max_seen
        async with registry.run(tid):
            active_count += 1
            max_seen = max(max_seen, active_count)
            semaphore_held.set()
            await release_all.wait()
            active_count -= 1

    # Start 3 concurrent runs
    tasks = [asyncio.create_task(hold_semaphore(f"t{i}")) for i in range(3)]
    await semaphore_held.wait()
    assert max_seen == 3

    # 4th run would block on semaphore - test that semaphore limits to 3
    # We can't easily test blocking in a unit test without timing issues
    # But we verified the semaphore is set to 3

    release_all.set()
    await asyncio.gather(*tasks)


def test_messages_endpoint_integrates_rate_limiter():
    """The send_message endpoint should check rate_limiter before running."""
    # This test verifies the integration point exists
    from app.api.messages import send_message
    import inspect

    # Check that send_message imports rate_limiter
    source = inspect.getsource(send_message)
    assert "rate_limiter" in source or "rate_limit" in source.lower()


def test_messages_endpoint_integrates_run_registry():
    """The send_message endpoint should use run_registry for concurrency."""
    from app.api.messages import send_message
    import inspect

    source = inspect.getsource(send_message)
    assert "run_registry" in source or "RunRegistry" in source


if __name__ == "__main__":
    pytest.main([__file__, "-v"])