from django.urls import path

from . import views

urlpatterns = [
    path("", views.spectator, name="live_spectator"),
    path("api/live-games/", views.match_list_api, name="match_list_api"),
]
