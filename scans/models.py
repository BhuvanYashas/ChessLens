import uuid as uuid_lib

from django.db import models


class Scan(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"

    uuid = models.UUIDField(default=uuid_lib.uuid4, editable=False, unique=True, db_index=True)
    image = models.ImageField(upload_to="scans/")
    fen = models.CharField(max_length=200, blank=True)
    side_to_move = models.CharField(max_length=1, choices=[("w", "White"), ("b", "Black")], default="w")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    best_move = models.CharField(max_length=20, blank=True)
    evaluation = models.CharField(max_length=50, blank=True)
    analysis = models.JSONField(default=dict, blank=True)
    # Structured perception/analysis output (JSON).
    confidence = models.JSONField(default=dict, blank=True)
    eval_cp = models.IntegerField(null=True, blank=True)
    mate_in = models.IntegerField(null=True, blank=True)
    best_move_san = models.CharField(max_length=20, blank=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Scan #{self.pk} ({self.status})"
