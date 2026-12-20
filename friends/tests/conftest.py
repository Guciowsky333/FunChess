import pytest

from accounts.models import CustomUser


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
