import re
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
    # Opening detection + move tracking.
    opening_name = models.CharField(max_length=150, blank=True)
    eco_code = models.CharField(max_length=10, blank=True)
    move_history = models.TextField(blank=True)
    eval_history = models.JSONField(default=list, blank=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Scan #{self.pk} ({self.status})"

    @property
    def move_pairs(self):
        """Group ``move_history`` into White/Black rows for display.

        ``move_history`` is stored as flat SAN text such as
        ``"1. e4 e5 2. Nf3 Nc6"``. Each returned item is a dict with the
        move ``number`` and the ``white``/``black`` SAN tokens, ready for
        a two-column notation table. Handles games that start with Black
        (``"12... e5"``) and unnumbered move text.
        """
        tokens = (self.move_history or "").split()
        rows = []
        current = None
        black_to_move = False

        for token in tokens:
            marker = re.fullmatch(r"(\d+)\.(\.\.)?", token)
            if marker:
                number = int(marker.group(1))
                if marker.group(2):
                    current = {"number": number, "white": "", "black": ""}
                    black_to_move = True
                else:
                    if current and (current["white"] or current["black"]):
                        rows.append(current)
                    current = {"number": number, "white": "", "black": ""}
                    black_to_move = False
                continue

            if current is None:
                current = {"number": len(rows) + 1, "white": "", "black": ""}
                black_to_move = False

            if not black_to_move and not current["white"]:
                current["white"] = token
            elif not current["black"]:
                current["black"] = token
                black_to_move = False
            else:
                rows.append(current)
                current = {"number": len(rows) + 1, "white": token, "black": ""}
                black_to_move = False

        if current and (current["white"] or current["black"]):
            rows.append(current)

        return rows
