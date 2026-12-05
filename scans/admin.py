from django.contrib import admin

from .models import Scan


@admin.register(Scan)
class ScanAdmin(admin.ModelAdmin):
    list_display = ("id", "status", "side_to_move", "fen", "best_move", "evaluation", "created_at")
    list_filter = ("status", "side_to_move", "created_at")
    search_fields = ("fen", "best_move", "error_message")
