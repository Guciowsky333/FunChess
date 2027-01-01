import json

import pytest
from channels.testing import WebsocketCommunicator

from config.asgi import application
from config.redis_client import r


# Tests for PresenceConsumer
class TestPresenceConsumer:
    # Test connect
    @pytest.mark.asyncio
    @pytest.mark.django_db(transaction=True)
    async def test_connect(self, test_user_1_token, test_user_1):
        """
        In this test we check if our consumer correctly add user channel name into cache
        """
        communicator = WebsocketCommunicator(
            application,
            "/ws/presence/",
            headers=[(b"cookie", f"access_token={test_user_1_token}".encode())],
        )

        await communicator.connect()

        assert communicator.scope["user"] == test_user_1

        user_cache_key = f"user_{test_user_1.id}_online"
        assert r.smembers(user_cache_key)
        assert r.scard(user_cache_key) == 1
        await communicator.disconnect()

    # Test for receive
    @pytest.mark.asyncio
    @pytest.mark.django_db(transaction=True)
    async def test_receive_heartbeat(self, test_user_1_token, test_user_1):
        """
        In this test we connect our user to PresenceConsumer and manually short TTL time for his cache_key
        to 30s (This simulates that 30s past) and expect that when user will send message with type "heartbeat"
        TTL will be refreshes, and it will be again 60s.
        """

        communicator = WebsocketCommunicator(
            application,
            "/ws/presence/",
            headers=[(b"cookie", f"access_token={test_user_1_token}".encode())],
        )

        await communicator.connect()

        cache_key = f"user_{test_user_1.id}_online"

        # Manually changing TTL to 30s
        r.expire(cache_key, 30)
        assert r.ttl(cache_key) == 30

        # Sending message with heartbeat type that should refresh TTL
        await communicator.send_to(json.dumps({"type": "heartbeat"}))
        await communicator.receive_nothing()

        assert r.ttl(cache_key) == 60

        await communicator.disconnect()

    # Test for disconnect
    @pytest.mark.asyncio
    @pytest.mark.django_db(transaction=True)
    async def test_disconnect(self, test_user_1_token, test_user_1):
        """
        In this our user is connected and then he disconnects. Expected that when user disconnects his
        cache_key will be removes immediately without waiting on TTL.
        """

        communicator = WebsocketCommunicator(
            application,
            "/ws/presence/",
            headers=[(b"cookie", f"access_token={test_user_1_token}".encode())],
        )

        await communicator.connect()

        cache_key = f"user_{test_user_1.id}_online"
        assert r.smembers(cache_key)
        assert r.scard(cache_key) == 1

        await communicator.disconnect()

        # After disconnecting user's cache key should be remove form cache immediately
        assert not r.smembers(cache_key)
