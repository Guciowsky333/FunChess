from django.core.cache import cache

from presence.services import add_channel_name_to_cache


# Tests for "add_channel_name_to_cache" function
def test_add_channel_name_to_cache_key_not_exist(test_user_1):
    """
    In this test we create test channel name and check if our function correctly save
    this channel name into cache inside cache_key in format "user_{user.id}_online".
    This key should contain only 1 value our test_channel_name.
    """
    test_channel_name = "test_channel_name"
    add_channel_name_to_cache(test_channel_name, test_user_1)

    cache_key = f"user_{test_user_1.id}_online"

    # Checking if our cache key exist in cache
    assert cache.get(cache_key)

    # Checking if it contains only 1 value
    assert len(cache.get(cache_key)) == 1

    # Checking if it contains our test_channel_name
    assert list(cache.get(cache_key))[0] == test_channel_name


def test_add_channel_name_to_cache_key_exist(test_user_1):
    """
    In this test we also check if our function correctly save our test_channel_name but this time
    the key in format "user_{user.id}_online" already exists, and it contains 1 value. Expected
    that our function doesn't overwrite anything in our cache_key and will just add new test_channel_name
    on the end of our cache_key.
    """

    # Adding first channel_name into our cache_key
    cache_key = f"user_{test_user_1.id}_online"
    cache.set(cache_key, {"first_channel_name"})

    test_channel_name = "test_channel_name_1"
    add_channel_name_to_cache(test_channel_name, test_user_1)

    # Now our cache_key should contain 2 values
    assert len(cache.get(cache_key)) == 2

    # Values 1 or 2 should be or "test_channel_name_1"
    assert list(cache.get(cache_key))[0] == test_channel_name or list(cache.get(cache_key))[1] == test_channel_name
