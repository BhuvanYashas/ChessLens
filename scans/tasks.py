"""Background tasks for scan processing (Celery)."""
import json
import logging

import requests
from celery import shared_task

from .models import Scan
from .services.board_parser import parse_board
from .services.engine import analyze_fen
from .services.fen_builder import grid_to_fen

logger = logging.getLogger(__name__)


def _json_safe(value):
    """Return a JSON-serializable version of ``value``."""
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError):
        return json.loads(json.dumps(value, default=str))


def _apply_side_to_move(fen: str, side_to_move: str) -> str:
    """Force the side-to-move field of a FEN string ("w"/"b")."""
    if side_to_move not in ("w", "b"):
        side_to_move = "w"
    parts = fen.split()
    if len(parts) > 1:
        parts[1] = side_to_move
        return " ".join(parts)
    return fen


# Lichess opening explorer (masters database).
LICHESS_EXPLORER_MASTERS_URL = "https://explorer.lichess.ovh/masters"
LICHESS_EXPLORER_TIMEOUT = 10

_EMPTY_OPENING = {"opening_name": "", "eco_code": ""}


def fetch_opening_info(fen):
    """Query the Lichess masters opening explorer for ``fen``.

    GET ``https://explorer.lichess.ovh/masters?fen={fen}`` and extract
    ``opening.name`` / ``opening.eco`` from the JSON response.

    Returns ``{"opening_name": ..., "eco_code": ...}`` (empty strings when
    no opening is known, the request fails, or the FEN can't be queried).
    """
    fen = (fen or "").strip()
    if not fen:
        return dict(_EMPTY_OPENING)

    try:
        response = requests.get(
            f"{LICHESS_EXPLORER_MASTERS_URL}?fen={fen}",
            headers={"Accept": "application/json"},
            timeout=LICHESS_EXPLORER_TIMEOUT,
        )
    except requests.RequestException:
        logger.exception("Lichess opening explorer request failed for FEN %s", fen)
        return dict(_EMPTY_OPENING)

    if response.status_code != 200:
        logger.warning("Lichess opening explorer returned HTTP %s", response.status_code)
        return dict(_EMPTY_OPENING)

    try:
        data = response.json()
    except ValueError:
        logger.exception("Lichess opening explorer returned invalid JSON")
        return dict(_EMPTY_OPENING)

    opening = data.get("opening") or {}
    return {
        "opening_name": opening.get("name") or "",
        "eco_code": opening.get("eco") or "",
    }


@shared_task
def process_scan_task(scan_id):
    """Process an uploaded scan in the background.

    Fetch the `Scan` by id, run board parsing (OpenCV) + FEN building +
    engine analysis (Stockfish) on its uploaded image, and update the
    database: `fen`, `confidence`, `eval_cp`, `mate_in`, `best_move_san`
    (+ `analysis`, `best_move`, `evaluation`, `status`, `error_message`).
    """
    scan = Scan.objects.get(pk=scan_id)

    try:
        side_to_move = scan.side_to_move if scan.side_to_move in ("w", "b") else "w"

        # Parse the uploaded image into a board grid (OpenCV).
        grid = parse_board(scan.image.path)
        # Build a FEN from the parsed grid.
        fen = grid_to_fen(grid)
        # Respect the side-to-move selected by the user.
        fen = _apply_side_to_move(fen, side_to_move)
        # Run engine analysis (Stockfish) on the resulting position.
        analysis = analyze_fen(fen)

        # Opening detection for the resulting FEN.
        opening_info = fetch_opening_info(fen)
        scan.opening_name = opening_info.get("opening_name") or ""
        scan.eco_code = opening_info.get("eco_code") or ""

        scan.fen = fen
        scan.side_to_move = fen.split()[1] if len(fen.split()) > 1 else side_to_move
        scan.confidence = _json_safe(grid)          # confidence JSON
        scan.analysis = _json_safe(analysis)
        scan.eval_cp = analysis.get("eval_cp")
        scan.mate_in = analysis.get("mate_in")
        scan.best_move_san = analysis.get("best_move_san") or ""
        scan.best_move = scan.best_move_san or analysis.get("best_move") or ""
        evaluation = analysis.get("evaluation")
        scan.evaluation = "" if evaluation is None else str(evaluation)
        scan.status = Scan.Status.PROCESSED
        scan.error_message = ""
    except Exception as exc:
        scan.status = Scan.Status.FAILED
        scan.error_message = str(exc)
        logger.exception("process_scan_task failed for scan %s", scan_id)

    scan.save()
    return {"scan_id": scan.pk, "status": scan.status, "fen": scan.fen}
