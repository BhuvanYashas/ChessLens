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
        _validate_scan_image(scan)
        side_to_move = scan.side_to_move if scan.side_to_move in ("w", "b") else "w"

        # Parse the uploaded image into a board grid (OpenCV).
        grid = parse_board(scan.image.path)
        # Build a FEN from the parsed grid.
        fen = grid_to_fen(grid)
        # Respect the side-to-move selected by the user.
        fen = _apply_side_to_move(fen, side_to_move)

        # If parsing produced no pieces, fall back to the standard starting
        # position so the UI still renders an editable board.
        if not _fen_has_pieces(fen):
            logger.warning("parse_board returned no pieces for scan %s; using default start FEN", scan_id)
            fen = _apply_side_to_move(DEFAULT_START_FEN, side_to_move)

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
        # Ensure the UI always has a usable FEN for manual editing.
        if not _fen_has_pieces(scan.fen):
            scan.fen = DEFAULT_START_FEN
        scan.status = Scan.Status.FAILED
        scan.error_message = str(exc)
        logger.exception("process_scan_task failed for scan %s", scan_id)

    scan.save()
    return {"scan_id": scan.pk, "status": scan.status, "fen": scan.fen}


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
