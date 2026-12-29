from config.redis_client import r
from presence.services import add_channel_name_to_cache, remove_channel_name_from_cache


# Tests for "add_channel_name_to_cache" function
def test_add_channel_name_to_cache_key_not_exist(test_user_1):
    """
    In this test we create test channel name and check if our function correctly save
    this channel name into cache inside cache_key in format "user_{user.id}_online".
    This key should contain only 1 value our test_channel_name.
    """

    test_channel_name = "test_channel_name"
    cache_key = f"user_{test_user_1.id}_online"

    add_channel_name_to_cache(test_channel_name, test_user_1)

    # Checking if our cache key exist in cache
    assert r.smembers(cache_key)

    # Checking if it contains only 1 value
    assert r.scard(cache_key) == 1

    # Checking if it contains our test_channel_name
    assert list(r.smembers(cache_key))[0] == test_channel_name


def test_add_channel_name_to_cache_key_exist(test_user_1):
    """
    In this test we also check if our function correctly save our test_channel_name but this time
    the key in format "user_{user.id}_online" already exists, and it contains 1 value. Expected
    that our function doesn't overwrite anything in our cache_key and will just add new test_channel_name
    on the end of our cache_key.
    """

    # Adding first channel_name into our cache_key
    cache_key = f"user_{test_user_1.id}_online"
    r.sadd(cache_key, "first_channel_name")

    test_channel_name = "test_channel_name_1"
    add_channel_name_to_cache(test_channel_name, test_user_1)

    # Now our cache_key should contain 2 values
    assert r.scard(cache_key) == 2

    # Values 1 or 2 should be or "test_channel_name_1"
    key_list = list(r.smembers(cache_key))
    assert key_list[0] == test_channel_name or key_list[1] == test_channel_name


# Tests for "remove_channel_name_from_cache" function
def test_remove_channel_name_from_cache(test_user_1):
    """
    In this test user's cache key contains 2 user channel names. Expected that when we provided
    channel name our function will remove it from user's cache key, and then the key should contain only 1 channel name.
    """
    user_channel_name_1 = "test_channel_name_1"
    user_channel_name_2 = "test_channel_name_2"
    cache_key = f"user_{test_user_1.id}_online"

    # Adding our channel names into cache key
    r.sadd(cache_key, user_channel_name_1)
    r.sadd(cache_key, user_channel_name_2)

    remove_channel_name_from_cache(user_channel_name_2, test_user_1)

    # Now user's key should contain only user_channel_name_1
    assert r.scard(cache_key) == 1
    assert r.smembers(cache_key) == {user_channel_name_1}


def test_remove_channel_name_from_cache_last_channel_name(test_user_1):
    """
    In this test user's cache key contains only 1 channel name. Expected that when we provided
    this channel name user's cache key shouldn't exist in cache because it is empty.
    """
    user_channel_name = "test_channel_name"
    cache_key = f"user_{test_user_1.id}_online"

    r.sadd(cache_key, user_channel_name)

    remove_channel_name_from_cache(user_channel_name, test_user_1)

    assert not r.smembers(cache_key)
