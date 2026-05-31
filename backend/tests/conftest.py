"""
Shared pytest fixtures.

The app is tested against the real Neon DB (already seeded by Phase 2 scheduler).
Playwright is stubbed so tests don't launch a browser.
The APScheduler is disabled so background jobs don't run during tests.

The client fixture is session-scoped so all tests share a single event loop,
which keeps the SQLAlchemy async engine's connection pool valid throughout.
"""

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from unittest.mock import AsyncMock, patch


@pytest_asyncio.fixture(scope="session")
async def client():
    """ASGI test client with Playwright and scheduler stubbed out."""
    with (
        patch("app.services.playwright_client.start", new_callable=AsyncMock),
        patch("app.services.playwright_client.stop", new_callable=AsyncMock),
        patch("app.scheduler.scheduler.start"),
        patch("app.scheduler.scheduler.shutdown"),
    ):
        from app.main import app

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
