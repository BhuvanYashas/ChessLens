from django.urls import path

from .consumers import LichessConsumer

websocket_urlpatterns = [
    path("ws/live/<str:game_id>/", LichessConsumer.as_asgi()),
]
