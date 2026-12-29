import pytest

from presence.exceptions import InvalidBody
from presence.validations import validate_presence_request


def test_validate_presence_request_correct_body():
    body = {"type": "heartbeat"}
    validate_presence_request(body)


def test_validate_presence_request_invalid_body():
    """
    validate_presence_request should raise an InvalidBody exception if body is invalid.
    """
    body = {"invalid_body": "invalid_body"}
    with pytest.raises(InvalidBody):
        validate_presence_request(body)
