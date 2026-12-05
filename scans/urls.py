from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("scans/", views.scan_list, name="scan_list"),
    path("scans/<int:pk>/", views.scan_detail, name="scan_detail"),
]
