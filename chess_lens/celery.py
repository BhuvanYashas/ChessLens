"""Celery application configuration for ChessLens."""
import os

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'chess_lens.settings')

# Celery app shared across the project.
app = Celery('chess_lens')

# Load settings from Django settings.py, reading keys prefixed with `CELERY_`.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Auto-discover `tasks.py` in every installed Django app.
app.autodiscover_tasks()
