from django.core.cache import cache

from accounts.models import CustomUser


def add_channel_name_to_cache(channel_name: str, user: CustomUser) -> None:
    """
    Adds channel_name to the set of the user's active PresenceConsumer connections, stored under "user_{user.id}_online",
    and resets its 60-second timeout.

    Important :Each value is one open connection (e.g. a browser tab). A missing or empty set means the user is offline.
    """

    cache_key = f"user_{user.id}_online"
    data = cache.get(cache_key)
    if data is None:
        data = set()

    data.add(channel_name)
    cache.set(cache_key, data, timeout=60)
