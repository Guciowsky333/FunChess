from django.utils import timezone

from accounts.models import CustomUser
from config.redis_client import r


def add_channel_name_to_cache(channel_name: str, user: CustomUser) -> None:
    """
    If key in format "user_{user.id}_online" already exists in cache (Means that user is already online from other channel)
    function adds channel_name as another value in this key if not creates this key in cache and adds our channel_name to it.

    Important: To prevent race condition in connection and disconnection from PresenceConsumer uses redis commands
    """

    cache_key = f"user_{user.id}_online"

    # Sending 2 redis commends at once
    with r.pipeline() as pipe:
        pipe.sadd(cache_key, channel_name)
        pipe.expire(cache_key, 60)
        pipe.execute()


def update_last_seen(user: CustomUser) -> None:
    now = timezone.now()
    user.last_seen = now
    user.save()


def remove_channel_name_from_cache(channel_name: str, user: CustomUser) -> None:
    """
    If user disconnected from PresenceConsumer this function will immediately remove his channel_name from
    his cache_key in format "user_{user.id}_online" and because of if user disconnected his last connection
    with PresenceConsumer his cache_key will be immediately empty instead of waiting 60s for TTL.
    """

    cache_key = f"user_{user.id}_online"

    r.srem(cache_key, channel_name)
