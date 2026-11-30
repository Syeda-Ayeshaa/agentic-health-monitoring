from unittest.mock import AsyncMock

import pytest

from app.clients import container
from app.core.asyncio_compat import configure_asyncio_policy
from app.settings import Settings


@pytest.mark.asyncio
async def test_managed_clients_initializes_and_closes_shared_redis(monkeypatch):
    configure_asyncio_policy()
    redis_client = AsyncMock()
    monkeypatch.setattr(container, "create_redis_client", lambda settings: redis_client)
    settings = Settings(_env_file=None, postgres_enabled=False, redis_enabled=True)

    async with container.managed_clients(settings) as clients:
        assert clients.redis is redis_client
        redis_client.ping.assert_awaited_once()

    redis_client.aclose.assert_awaited_once()
