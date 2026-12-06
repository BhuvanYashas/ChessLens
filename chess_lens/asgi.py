"""
ASGI config for chess_lens project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'chess_lens.settings')

# Initialize Django ASGI application early to ensure apps are loaded before
# importing routing that references models/consumers.
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from live.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        # HTTP requests handled by Django as before.
        "http": django_asgi_app,
        # WebSocket connections routed to Django Channels consumers.
        "websocket": AuthMiddlewareStack(URLRouter(websocket_urlpatterns)),
    }
)
