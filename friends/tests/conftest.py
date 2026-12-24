import pytest
from django.utils import timezone

from accounts.models import CustomUser
from friends.models import FriendRequest, Friendship


@pytest.fixture
def test_user_with_lower_id(db):
    """
    User with id = 10000
    """
    return CustomUser.objects.create_user(
        id=10000,
        username="test_user_with_lower_id",
        email="testuser_with_lower_id@user.com",
    )


@pytest.fixture
def test_user_with_higher_id(db):
    """
    User with id = 10001
    """
    return CustomUser.objects.create_user(
        id=10001,
        username="test_user_with_higher_id",
        email="testuser_with_higher_id@user.com",
    )


@pytest.fixture
def test_user_sent_by(db):
    return CustomUser.objects.create_user(
        username="test_user_sent_by",
        email="testuser_sent_by@user.com",
    )


@pytest.fixture
def test_user_sent_to(db):
    return CustomUser.objects.create_user(
        username="test_user_sent_to",
        email="testuser_sent_to@user.com",
    )


@pytest.fixture
def test_friend_request_test_user_1_newer(test_user_1, test_user_sent_by):
    """
    Friend request sent 1 day ago to test_user_1
    """
    return FriendRequest.objects.create(
        sent_by=test_user_sent_by,
        sent_to=test_user_1,
        created_at=timezone.now() - timezone.timedelta(days=1),
    )


@pytest.fixture
def test_friend_request_test_user_1_older(test_user_1, test_user_sent_by):
    """
    Friend request sent 2 day ago to test_user_1
    """
    return FriendRequest.objects.create(
        sent_by=test_user_sent_by,
        sent_to=test_user_1,
        created_at=timezone.now() - timezone.timedelta(days=2),
    )


@pytest.fixture
def test_friend_request(test_user_sent_by, test_user_sent_to):
    return FriendRequest.objects.create(
        sent_by=test_user_sent_by,
        sent_to=test_user_sent_to,
        status=FriendRequest.Status.WAITING,
    )


@pytest.fixture
def test_friendship_older(test_user_1, test_user_2):
    return Friendship.objects.create(
        user_1=test_user_1,
        user_2=test_user_2,
    )


@pytest.fixture
def test_friendship_newer(test_user_1, test_user_sent_to):
    return Friendship.objects.create(
        user_1=test_user_1,
        user_2=test_user_sent_to,
    )
