from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    # Liveness/readiness probe (GET /health + /health/).
    path("health", views.health, name="health"),
    path("health/", views.health, name="health_slash"),
    # Upload + process a scan (form on home posts to home; this is the named route).
    path("upload/", views.upload_scan, name="upload_scan"),
    # PGN import: upload a .pgn file, analyze its final position, redirect to detail.
    # Keep the canonical route last so `reverse("import_pgn")` resolves to it
    # (Django uses the last pattern registered under a given name).
    path("import-pgn/", views.import_pgn, name="import_pgn"),
    path("scans/import-pgn/", views.import_pgn, name="import_pgn"),
    # History of scans, newest first.
    path("scans/", views.scan_list, name="scan_list"),
    path("history/", views.history, name="history"),
    # Scan detail. Integer pk kept for existing templates; UUID route exposes `detail`.
    path("scans/<int:pk>/", views.scan_detail, name="scan_detail"),
    path("scans/<uuid:uuid>/", views.detail, name="detail"),
    path("scans/<uuid:uuid>/update-fen/", views.update_fen, name="update_fen"),
    # PGN export: download a scan's position as a .pgn file (UUID or pk route).
    path("scans/<uuid:uuid>/export-pgn/", views.export_pgn, name="export_pgn"),
    path("scans/<int:pk>/export-pgn/", views.export_pgn, name="export_pgn"),
    # JSON API: re-analyze an arbitrary FEN.
    path("api/analyze-fen/", views.analyze_fen_api, name="analyze_fen_api"),
]
