from presence.exceptions import InvalidBody


def validate_presence_request(body: dict) -> None:
    """
    Method receive in PresenceConsumer is used only to sends Heartbeat messages from frontend
    to refresh user's presence in cache, so body must be in format {"type":"heartbeat"}.
    """
    if body != {"type": "heartbeat"}:
        raise InvalidBody(body)
