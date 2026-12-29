"""
ASGI config for config project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

import games.routing  # noqa: E402
import matchmaking.routing  # noqa: E402
import presence.routing  # noqa: E402
from config.middlewares import JWTAuthMiddleware  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": JWTAuthMiddleware(
            URLRouter(
                games.routing.websocket_urlpatterns
                + matchmaking.routing.websocket_urlpatterns
                + presence.routing.websocket_urlpatterns
            )
        ),
    }
)
