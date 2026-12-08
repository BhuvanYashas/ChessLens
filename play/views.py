"""Play vs Stockfish mode: engine-move + opening-guide APIs + page."""
import hashlib
import json
import logging
import os

from urllib.parse import quote, unquote

import chess
import chess.engine
import requests
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from scans.services.engine import _find_stockfish

logger = logging.getLogger(__name__)

# Lichess opening explorer (all-players DB). Direct requests now require a
# personal OAuth token; when none is configured we use a public relay that
# supplies its own Lichess credential.
LICHESS_OPENING_URL = "https://explorer.lichess.ovh/lichess"
LICHESS_MASTERS_URL = "https://explorer.lichess.ovh/masters"
OPENING_RELAY_URL = "https://classicchess.com/api/v1/opening-explorer/lichess/"
OPENING_SPEEDS = "blitz,rapid,classical"
OPENING_RATINGS = "2000,2200,2500"
REQUEST_TIMEOUT_SECONDS = 10
OPENING_CACHE_SECONDS = 60 * 60 * 12

# Fast shallow search for snappy web requests.
ENGINE_DEPTH = 10

# Play difficulty selector ELO -> Stockfish "Skill Level" (0-20).
ELO_SKILL_LEVELS = {
    800: 0,
    1200: 5,
    1600: 10,
    2000: 15,
    2500: 20,
}
DEFAULT_ELO = 1600


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _json_payload(request):
    """Return (payload_dict, error_response); error_response is None on success."""
    payload = None
    if request.body:
        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None, JsonResponse({"error": "Invalid JSON payload."}, status=400)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return None, JsonResponse({"error": "Invalid JSON payload."}, status=400)
    return payload, None


def _payload_from_request(request):
    """Extract + validate the request payload and its FEN.

    Returns ``(payload, board, error_response)``. On success
    ``payload["fen"]`` is the stripped, URL-decoded FEN string.
    """
    payload, err = _json_payload(request)
    if err is not None:
        return None, None, err
    fen = payload.get("fen")
    if not fen or not isinstance(fen, str):
        return None, None, JsonResponse({"error": "Missing required 'fen' string."}, status=400)
    fen = fen.strip()
    # Tolerate FENs that were URL-encoded in transit (`/`/spaces as %xx);
    # a raw FEN contains no `%`, so this is a no-op for normal requests.
    fen = unquote(fen)
    try:
        board = chess.Board(fen)
    except (ValueError, TypeError) as exc:
        return None, None, JsonResponse({"error": f"Invalid FEN: {exc}"}, status=400)
    payload["fen"] = fen
    return payload, board, None


def _skill_level_for_elo(elo):
    """Map a Play difficulty ELO to Stockfish's 0-20 Skill Level."""
    try:
        rating = int(elo)
    except (TypeError, ValueError):
        rating = DEFAULT_ELO
    nearest = min(ELO_SKILL_LEVELS, key=lambda option: abs(option - rating))
    return ELO_SKILL_LEVELS[nearest]


def _fetch_opening_json(fen, source):
    """Fetch raw explorer JSON from Lichess or the public relay; None on failure.

    The FEN is explicitly URL-encoded (``quote(..., safe="")``) in the
    query string: a FEN contains ``/`` characters and spaces, which must
    not be sent raw to the explorer.
    """
    encoded_fen = quote(fen, safe="")
    params = None
    if source == "direct":
        url = f"{LICHESS_OPENING_URL}?fen={encoded_fen}"
        params = {"speeds": OPENING_SPEEDS, "ratings": OPENING_RATINGS}
        headers = {"Accept": "application/json"}
        token = os.environ.get("LICHESS_EXPLORER_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        label = "Lichess opening explorer"
    elif source == "masters":
        url = f"{LICHESS_MASTERS_URL}?fen={encoded_fen}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "ChessLens/1.0 (opening guide)",
        }
        label = "Lichess masters explorer"
    else:
        url = f"{OPENING_RELAY_URL}?fen={encoded_fen}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "ChessLens/1.0 (opening guide)",
        }
        label = "Classic Chess opening relay"

    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.RequestException:
        logger.exception("%s request failed", label)
        return None

    if response.status_code != 200:
        logger.warning("%s returned HTTP %s", label, response.status_code)
        return None

    try:
        data = response.json()
    except ValueError:
        logger.exception("%s returned invalid JSON", label)
        return None

    return data if isinstance(data, dict) else None


def _has_opening_data(data):
    """True when explorer JSON has a named opening or any moves."""
    opening = data.get("opening")
    if isinstance(opening, dict) and opening.get("name"):
        return True
    if isinstance(opening, str) and opening:
        return True
    return bool(data.get("moves"))


def _opening_payload(fen):
    """Return {"opening": name, "top_moves": [...]}, cached; None when absent.

    Sources are tried in order: direct Lichess (only with a configured
    token, as the lichess DB now returns 401 without one), the public
    relay, then the Lichess masters DB (no token required). A position
    with popular moves but no named opening (``opening`` is null in the
    explorer JSON) still returns its moves, with ``opening == ""``.
    """
    cache_key = "play:opening:" + hashlib.sha1(fen.encode("utf-8")).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    sources = []
    if os.environ.get("LICHESS_EXPLORER_TOKEN", "").strip():
        sources.append("direct")
    sources += ["relay", "masters"]

    data = None
    for source in sources:
        fetched = _fetch_opening_json(fen, source)
        if not fetched:
            continue
        data = fetched
        if _has_opening_data(fetched):
            break
    if not data:
        return None

    opening = data.get("opening")
    if isinstance(opening, dict):
        opening_name = opening.get("name") or ""
    elif isinstance(opening, str):
        opening_name = opening
    else:
        opening_name = ""

    def _count(value):
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    top_moves = []
    for move in data.get("moves") or []:
        if not isinstance(move, dict):
            continue
        san = move.get("san") or move.get("name")
        if not san:
            continue
        white = _count(move.get("white"))
        draws = _count(move.get("draws", move.get("draw", 0)))
        black = _count(move.get("black"))
        total = white + draws + black
        top_moves.append(
            {
                "san": san,
                "white_win": round(100 * white / total, 1) if total else 0,
                "draw": round(100 * draws / total, 1) if total else 0,
                "black_win": round(100 * black / total, 1) if total else 0,
            }
        )

    if not opening_name and not top_moves:
        return None

    payload = {"opening": opening_name, "top_moves": top_moves}
    cache.set(cache_key, payload, OPENING_CACHE_SECONDS)
    return payload


# ---------------------------------------------------------------------------
# API: engine move
# ---------------------------------------------------------------------------

@csrf_exempt
@require_POST
def engine_move_api(request):
    """Return Stockfish's best move for a FEN.

    POST ``{"fen": "...", "elo": 1600}``. ``elo`` selects the difficulty
    via Stockfish's Skill Level; missing values default to 1600 and other
    ratings snap to the nearest configured difficulty.
    Returns ``{"best_move": "e2e4", "best_move_san": "e4", "eval_cp": 25}``.
    Checkmate / stalemate / other game-over positions are handled
    gracefully (no engine call, `None` move fields + status).
    """
    payload, board, err = _payload_from_request(request)
    if err is not None:
        return err
    skill_level = _skill_level_for_elo(payload.get("elo"))

    # --- Game already over: no legal moves; don't call the engine. ---
    if board.is_checkmate():
        return JsonResponse(
            {
                "best_move": None,
                "best_move_san": None,
                "eval_cp": None,
                "mate_in": 0,
                "game_over": True,
                "status": "checkmate",
                "result": board.result(),
                "message": "Checkmate — no legal moves.",
            }
        )
    if board.is_stalemate():
        return JsonResponse(
            {
                "best_move": None,
                "best_move_san": None,
                "eval_cp": 0,
                "mate_in": None,
                "game_over": True,
                "status": "stalemate",
                "result": board.result(),
                "message": "Stalemate — no legal moves.",
            }
        )
    if board.is_game_over():
        return JsonResponse(
            {
                "best_move": None,
                "best_move_san": None,
                "eval_cp": 0,
                "mate_in": None,
                "game_over": True,
                "status": "game_over",
                "result": board.result(),
                "message": f"Game over ({board.result()}).",
            }
        )

    engine_path = _find_stockfish()
    if not engine_path:
        return JsonResponse({"error": "Stockfish engine not found."}, status=503)

    try:
        with chess.engine.SimpleEngine.popen_uci(engine_path) as engine:
            engine.configure({"Skill Level": skill_level})
            info = engine.analyse(board, chess.engine.Limit(depth=ENGINE_DEPTH))
    except Exception as exc:
        logger.exception("Stockfish analysis failed")
        return JsonResponse({"error": f"Engine error: {exc}"}, status=503)

    pv = info.get("pv", []) or []
    best_move = pv[0] if pv else None
    if best_move is None:
        return JsonResponse(
            {
                "best_move": None,
                "best_move_san": None,
                "eval_cp": None,
                "game_over": True,
                "status": "no_legal_moves",
                "message": "No legal moves.",
            }
        )

    # SAN must be rendered against the position before the move.
    try:
        best_move_san = board.san(best_move)
    except Exception:
        best_move_san = best_move.uci()

    eval_cp = None
    mate_in = None
    score = info.get("score")
    if score is not None:
        pov = score.white() if board.turn == chess.WHITE else score.black()
        mate_in = pov.mate()
        if mate_in is None:
            eval_cp = pov.score()

    return JsonResponse(
        {
            "best_move": best_move.uci(),
            "best_move_san": best_move_san,
            "eval_cp": eval_cp,
            "mate_in": mate_in,
        }
    )


# ---------------------------------------------------------------------------
# API: opening guide
# ---------------------------------------------------------------------------

@csrf_exempt
@require_POST
def opening_guide_api(request):
    """Return the opening name + top moves (win stats) for a FEN.

    POST ``{"fen": "..."}``. Queries the Lichess opening explorer directly
    when ``LICHESS_EXPLORER_TOKEN`` is set, otherwise a public relay that
    provides its own Lichess credential, falling back to the Lichess
    masters explorer. Returns ``{"opening": "Sicilian Defense",
    "top_moves": [{"san": ..., "white_win": ..., "draw": ...,
    "black_win": ...}, ...]}``; ``opening`` is ``""`` for unnamed
    positions that still have popular moves.
    No known opening or any API failure -> ``{"error": "No data"}``.
    """
    payload, _board, err = _payload_from_request(request)
    if err is not None:
        return JsonResponse({"error": "No data"})

    opening_data = _opening_payload(payload["fen"])
    if opening_data is None:
        return JsonResponse({"error": "No data"})
    return JsonResponse(opening_data)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

def play_view(request):
    """Render the Play vs Stockfish page."""
    return render(request, "play/index.html")
