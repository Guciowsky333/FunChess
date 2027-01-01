import pytest
from rest_framework_simplejwt.tokens import RefreshToken


@pytest.fixture
def test_user_1_token(test_user_1):
    return str(RefreshToken.for_user(test_user_1).access_token)
