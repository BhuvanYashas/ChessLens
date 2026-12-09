"""Background tasks for scan processing (Celery)."""
import io
import json
import logging
from urllib.parse import quote

import chess
import chess.pgn
import requests
from celery import shared_task
from PIL import Image, UnidentifiedImageError

from .models import Scan
from .scan_result import ScanResult, scan_failure, scan_success
from .services.board_parser import parse_board
from .services.engine import analyze_fen
from .services.fen_builder import grid_to_fen

logger = logging.getLogger(__name__)

DEFAULT_START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
EMPTY_BOARD_FEN = "8/8/8/8/8/8/8/8 w - - 0 1"


def _fen_has_pieces(fen: str) -> bool:
    """Return True if the FEN placement contains any piece letter."""
    placement = (fen or "").strip().split()[0] if (fen or "").strip() else ""
    return any(ch.isalpha() for ch in placement)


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


def _validate_scan_image(scan):
    """Raise a friendly ``ValueError`` when a scan upload is not an image.

    ``cv2.imread`` silently returns ``None`` for non-image files, which
    previously let a PGN masquerade as an empty board and finish as a
    processed scan. Pillow validation makes that failure explicit so
    ``process_scan_task`` can persist ``Scan.Status.FAILED``.
    """
    if not scan.image:
        raise ValueError("No image file was uploaded for this scan.")

    try:
        with scan.image.open("rb") as uploaded:
            with Image.open(uploaded) as image:
                image.verify()
    except UnidentifiedImageError as exc:
        raise ValueError(
            "The uploaded file is not a valid image. "
            "Please upload a PNG or JPG board photo."
        ) from exc
    except (OSError, SyntaxError) as exc:
        raise ValueError(
            "The uploaded image could not be read. "
            "Please upload a valid PNG or JPG board photo."
        ) from exc


# Lichess opening explorer (masters database).
LICHESS_EXPLORER_MASTERS_URL = "https://explorer.lichess.ovh/masters"
LICHESS_EXPLORER_TIMEOUT = 10

_EMPTY_OPENING = {"opening_name": "", "eco_code": ""}


def fetch_opening_info(fen, moves=None):
    """Query the Lichess masters opening explorer for ``fen``.

    GET ``https://explorer.lichess.ovh/masters?fen={fen}`` and extract
    ``opening.name`` / ``opening.eco`` from the JSON response.

    ``moves`` (optional): an ordered list of UCI moves (or a ready-made
    comma-separated string) played from ``fen``. When provided, they are
    sent as Lichess's ``play=`` query parameter. The explorer returns
    ``opening=null`` for a *final*/out-of-book FEN, but correctly names
    the opening when given the **initial FEN + move list**. Querying the
    FEN alone is still supported (and used by image scans).

    Returns ``{"opening_name": ..., "eco_code": ...}`` (empty strings when
    no opening is known, the request fails, or the FEN can't be queried).
    """
    fen = (fen or "").strip()
    if not fen:
        return dict(_EMPTY_OPENING)

    try:
        # A FEN contains `/` and spaces, so it must be URL-encoded.
        url = f"{LICHESS_EXPLORER_MASTERS_URL}?fen={quote(fen, safe='')}"
        if moves:
            if isinstance(moves, str):
                play = moves.strip().strip(",")
            else:
                play = ",".join(str(m).strip() for m in moves if str(m).strip())
            if play:
                url += f"&play={quote(play, safe=',')}"
        response = requests.get(
            url,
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


def _log_stage(scan_id, stage, phase, **fields):
    """Stage-boundary logging for tracing which scan stage failed."""
    extras = " ".join(f"{key}={value}" for key, value in fields.items())
    logger.info(
        "scan stage boundary scan_id=%s stage=%s phase=%s%s",
        scan_id,
        stage,
        phase,
        (" " + extras) if extras else "",
    )


def _pipeline_failed(scan_id, status, stage, error_message):
    _log_stage(scan_id, stage, "failed", result_status=status, error=error_message)
    logger.exception(
        "scan stage failed scan_id=%s stage=%s result_status=%s error=%s",
        scan_id,
        stage,
        status,
        error_message,
    )
    return scan_failure(status=status, stage=stage, error_message=error_message)


def _run_scan_pipeline(scan) -> ScanResult:
    """Run input validation -> vision -> FEN -> engine; return `ScanResult`.

    On success, ``scan.confidence`` (saved separately, not part of
    ``ScanResult``) receives JSON-safe perception output.
    """
    scan_id = scan.pk

    # --- input validation -------------------------------------------------
    _log_stage(scan_id, "input_validation", "start")
    if not scan.image:
        return _pipeline_failed(scan_id, "invalid_input", "input_validation", "No image file was uploaded for this scan.")
    try:
        _validate_scan_image(scan)
    except Exception as exc:
        msg = str(exc) or "The uploaded image could not be read. Please upload a valid PNG or JPG board photo."
        return _pipeline_failed(scan_id, "vision_failed", "input_validation", msg)
    _log_stage(scan_id, "input_validation", "success")

    side_to_move = scan.side_to_move if scan.side_to_move in ("w", "b") else "w"

    # --- vision: image -> grid -------------------------------------------
    _log_stage(scan_id, "vision", "start")
    try:
        grid = parse_board(scan.image.path)
    except Exception as exc:
        return _pipeline_failed(scan_id, "vision_failed", "vision", str(exc) or "Board image parsing failed.")
    _log_stage(scan_id, "vision", "success", squares=len(grid) if hasattr(grid, "__len__") else None)

    # --- FEN building -----------------------------------------------------
    _log_stage(scan_id, "fen", "start")
    try:
        fen = grid_to_fen(grid)
        fen = _apply_side_to_move(fen, side_to_move)
        # If parsing produced no pieces, fall back to the standard starting
        # position so the UI still renders an editable board.
        if not _fen_has_pieces(fen):
            logger.warning("parse_board returned no pieces for scan %s; using default start FEN", scan_id)
            fen = _apply_side_to_move(DEFAULT_START_FEN, side_to_move)
    except Exception as exc:
        return _pipeline_failed(scan_id, "vision_failed", "fen", str(exc) or "FEN construction failed.")
    _log_stage(scan_id, "fen", "success", fen=fen)

    # --- engine -----------------------------------------------------------
    _log_stage(scan_id, "engine", "start", depth=14)
    try:
        analysis = analyze_fen(fen)
    except Exception as exc:
        return _pipeline_failed(scan_id, "engine_failed", "engine", str(exc) or "Engine analysis failed.")
    _log_stage(
        scan_id,
        "engine",
        "success",
        eval_cp=analysis.get("eval_cp"),
        mate_in=analysis.get("mate_in"),
        best_move_san=analysis.get("best_move_san"),
    )

    scan.confidence = _json_safe(grid)   # confidence JSON produced by vision
    return scan_success(fen=fen, analysis=analysis, stage="engine")


def _clear_scan_results(scan):
    """Clear rendered success output; keep harmless persisted FEN for editing.

    ``ScanResult`` failure output has ``fen=None``; ``_render_scan_detail``
    enforces display mutual exclusion. Repo consumers can still see a
    usable FEN in DB while ``status=failed``.
    """
    if not _fen_has_pieces(scan.fen):
        scan.fen = DEFAULT_START_FEN
    scan.analysis = {}
    scan.confidence = {}
    scan.eval_cp = None
    scan.mate_in = None
    scan.best_move_san = ""
    scan.best_move = ""
    scan.evaluation = ""
    scan.opening_name = ""
    scan.eco_code = ""
    scan.eval_history = []          # don't render stale evaluation graphs
    scan.error_message = scan.error_message or "Scan failed."
    # `move_history` in DB is harmless; failed VIEW output is sanitized.


def _apply_scan_result(scan, scan_result: ScanResult):
    """Persist `ScanResult`; success XOR error output, never both."""
    if scan_result.status != "success":
        _clear_scan_results(scan)
        scan.status = Scan.Status.FAILED
        scan.error_message = scan_result.error_message or "Scan failed."
        return

    analysis = scan_result.analysis or {}
    scan.fen = scan_result.fen or ""
    scan.side_to_move = scan.fen.split()[1] if len(scan.fen.split()) > 1 else scan.side_to_move
    scan.analysis = _json_safe(analysis)
    scan.eval_cp = analysis.get("eval_cp")
    scan.mate_in = analysis.get("mate_in")
    scan.best_move_san = analysis.get("best_move_san") or ""
    scan.best_move = scan.best_move_san or analysis.get("best_move") or ""
    evaluation = analysis.get("evaluation")
    scan.evaluation = "" if evaluation is None else str(evaluation)
    scan.status = Scan.Status.PROCESSED
    scan.error_message = ""


@shared_task
def process_scan_task(scan_id):
    """Process an uploaded scan in the background.

    `_run_scan_pipeline` returns a single `ScanResult`. `_apply_scan_result`
    checks `status` FIRST. Success persists FEN + analysis + evaluation;
    any non-success persists ONLY `error_message` + `status`, clearing FEN,
    evaluation, confidence, analysis, history, and rendered-success fields.
    """
    scan = Scan.objects.get(pk=scan_id)
    _log_stage(scan_id, "database", "start", operation="fetch")

    try:
        scan_result = _run_scan_pipeline(scan)
        _apply_scan_result(scan, scan_result)

        if scan_result.status == "success":
            # Opening detection for the resulting FEN.
            _log_stage(scan_id, "opening", "start")
            try:
                opening_info = fetch_opening_info(scan.fen)
                scan.opening_name = opening_info.get("opening_name") or ""
                scan.eco_code = opening_info.get("eco_code") or ""
                _log_stage(scan_id, "opening", "success", eco_code=scan.eco_code)
            except Exception as exc:
                # Opening detection must not turn a good scan into FEN + error.
                logger.exception("Opening detection failed for scan %s: %s", scan_id, exc)
                scan.opening_name = scan.opening_name or ""
                scan.eco_code = scan.eco_code or ""
                _log_stage(scan_id, "opening", "failed", error=str(exc))

        _log_stage(scan_id, "database", "start", operation="save")
        scan.save()
        _log_stage(scan_id, "database", "success", operation="save", result_status=scan_result.status)
        return {"scan_id": scan.pk, "status": scan.status, "fen": scan.fen, "scan_result": scan_result.__dict__}
    except Exception as exc:
        # Last-resort safety net: never leave FEN + error rendered together.
        msg = str(exc) or "Scan failed."
        scan_result = scan_failure(status="engine_failed", stage="process_scan_task", error_message=msg)
        _apply_scan_result(scan, scan_result)
        logger.exception("process_scan_task failed for scan %s", scan_id)
        _log_stage(scan_id, "database", "start", operation="save_failed_result")
        scan.save()
        _log_stage(scan_id, "database", "success", operation="save_failed_result")
        return {"scan_id": scan.pk, "status": scan.status, "fen": scan.fen, "scan_result": scan_result.__dict__}


# ---------------------------------------------------------------------------
# Game Review: per-move evaluation + move classification
# ---------------------------------------------------------------------------

REVIEW_DEPTH = 10            # shallow search per position for speed
INACCURACY_THRESHOLD_CP = 100  # centipawn swing against the player => Inaccuracy
BLUNDER_THRESHOLD_CP = 300   # centipawn swing against the player => Blunder
MATE_SCORE = 10000           # centipawn stand-in magnitude for forced mate


def _eval_value(result):
    """Scalar eval (centipawns) for one `analyze_fen` result.

    Uses `eval_cp`, or `mate_in` converted to a (signed, magnitude-
    preserving) mate score when no `eval_cp` is present; `0` otherwise.
    """
    if not isinstance(result, dict):
        return 0
    mate = result.get("mate_in")
    if mate is not None:
        try:
            mate = int(mate)
        except (TypeError, ValueError):
            mate = 0
        return (MATE_SCORE - abs(mate)) * (1 if mate > 0 else -1)
    eval_cp = result.get("eval_cp")
    if eval_cp is not None:
        try:
            return int(eval_cp)
        except (TypeError, ValueError):
            return 0
    return 0


def _review_move_history(move_history, depth=REVIEW_DEPTH):
    """Replay `move_history`, evaluate every position, classify moves.

    Rebuilds the game from flat SAN `move_history` ("1. e4 e5 ...") with
    `chess.pgn.read_game`, runs `analyze_fen(fen, depth=depth)` on the
    position after every move, and returns
    `[{"move": n, "eval": <eval_cp-or-mate-score>, "turn": "w"|"b",
    "label": "Best"|"Inaccuracy"|"Blunder"}, ...]`.

    ``eval`` is from the point of view of the side to move *after* the
    move (its ``turn``). Because that side alternates every ply, the loss
    for the player who just moved is ``previous_eval + current_eval``: the
    previous position's score is from the mover's point of view, while the
    current position's score is from the opponent's.

    A move is an **Inaccuracy** at `INACCURACY_THRESHOLD_CP` (100) and a
    **Blunder** at `BLUNDER_THRESHOLD_CP` (300) centipawns of loss.
    """
    if not move_history or not move_history.strip():
        return []

    try:
        game = chess.pgn.read_game(io.StringIO(move_history.strip()))
    except Exception:
        # Log AND re-raise so `process_pgn_review_task` marks FAILED
        # (never silently swallow a rebuild error into empty eval_history).
        logger.exception("Could not parse move_history for review")
        raise
    if game is None:
        raise ValueError("Could not rebuild game from move_history (no game found).")

    board = game.board()                 # starting position
    eval_history = []
    previous_eval = None

    moves = list(game.mainline_moves())
    if not moves:
        if move_history.strip():
            raise ValueError("Could not rebuild game from move_history (no moves parsed).")
        return []

    for move in moves:
        board.push(move)
        result = analyze_fen(board.fen(), depth=depth)
        current_eval = _eval_value(result)

        label = "Best"
        if previous_eval is not None:
            # `previous_eval` is from the mover's point of view and
            # `current_eval` is from the opponent's, so add them to get
            # the centipawn loss for the move that was just played.
            loss = previous_eval + current_eval
            if loss >= BLUNDER_THRESHOLD_CP:
                label = "Blunder"
            elif loss >= INACCURACY_THRESHOLD_CP:
                label = "Inaccuracy"

        eval_history.append(
            {
                "move": len(eval_history) + 1,
                "eval": current_eval,
                "turn": "w" if board.turn == chess.WHITE else "b",
                "label": label,
            }
        )
        previous_eval = current_eval

    return eval_history


def _opening_info_from_move_history(move_history):
    """Identify the opening from rendered move history.

    Rebuilds the game, then queries Lichess's opening explorer with the
    **initial FEN + ordered UCI move list** (``play=``), which identifies
    the opening accurately instead of asking about a final/out-of-book
    FEN. Returns ``{"opening_name","eco_code"}`` (empty on failure).
    """
    if not move_history or not move_history.strip():
        return dict(_EMPTY_OPENING)
    try:
        game = chess.pgn.read_game(io.StringIO(move_history.strip()))
    except Exception:
        logger.exception("Could not rebuild game for opening detection")
        return dict(_EMPTY_OPENING)
    if game is None:
        return dict(_EMPTY_OPENING)

    initial_fen = game.board().fen()
    play = [move.uci() for move in game.mainline_moves()]
    return fetch_opening_info(initial_fen, moves=play)


@shared_task
def process_pgn_review_task(scan_id):
    """Full game review: per-move eval history + move classification.

    Fetch `Scan`, rebuild the game from `scan.move_history`, analyze
    every move shallowly, and save `scan.eval_history`.
    """
    scan = Scan.objects.get(pk=scan_id)
    try:
        move_history = scan.move_history or ""
        eval_history = _review_move_history(move_history)
        scan.eval_history = _json_safe(eval_history)

        # Opening detection from the game's actual move list (not final FEN);
        # PGN `[ECO]` / `[Opening]` headers already on the scan are kept as
        # a fallback when Lichess has no match.
        opening_info = _opening_info_from_move_history(move_history)
        scan.opening_name = opening_info.get("opening_name") or scan.opening_name or ""
        scan.eco_code = opening_info.get("eco_code") or scan.eco_code or ""

        scan.status = Scan.Status.PROCESSED
        scan.error_message = ""
    except Exception as exc:
        scan.status = Scan.Status.FAILED
        scan.error_message = str(exc)
        logger.exception("process_pgn_review_task failed for scan %s", scan_id)

    scan.save()
    return {"scan_id": scan.pk, "status": scan.status, "eval_history": scan.eval_history}
