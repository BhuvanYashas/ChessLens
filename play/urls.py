from django.urls import path

from . import views

urlpatterns = [
    path("play/", views.play_view, name="play"),
    path("api/engine-move/", views.engine_move_api, name="engine_move_api"),
    path("api/opening-guide/", views.opening_guide_api, name="opening_guide_api"),
]
