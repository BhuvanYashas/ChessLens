import copy
import io
import json
import logging

import chess
import chess.pgn
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import select_template
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .forms import ScanForm
from .models import Scan
from .scan_result import ScanResult
from .services.engine import analyze_fen
from .tasks import process_pgn_review_task, process_scan_task

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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


def _side_to_move_from_request(request) -> str:
    side = (request.POST.get("side_to_move") or "").strip().lower()
    return side if side in ("w", "b") else "w"


def _scan_result_from_model(scan) -> ScanResult:
    """Convert persisted Scan state into the unified pipeline result."""
    if scan.status == Scan.Status.PROCESSED:
        return ScanResult(
            status="success",
            fen=scan.fen or None,
            analysis=scan.analysis if isinstance(scan.analysis, dict) else None,
            error_message=None,
            stage="database",
        )
    if scan.status == Scan.Status.FAILED:
        return ScanResult(
            status="vision_failed",   # persisted generic failure; stage logged in worker
            fen=None,
            analysis=None,
            error_message=scan.error_message or "Scan failed.",
            stage="database",
        )
    return ScanResult(
        status="invalid_input",
        fen=None,
        analysis=None,
        error_message=scan.error_message or "Scan is not ready.",
        stage="database",
    )


def _render_scan_detail(request, scan):
    """Render detail with strict mutual exclusion: success XOR error output."""
    scan_result = _scan_result_from_model(scan)
    scan_id = scan.pk
    logger.info(
        "scan_detail scan_id=%s scan.status=%s scan.fen=%r scan.error_message=%r "
        "scan_result.status=%s rendering_sanitized=%s",
        scan_id,
        scan.status,
        scan.fen,
        scan.error_message,
        scan_result.status,
        scan_result.status != "success",
    )
    _log_view_stage(scan_id, "start", result_status=scan_result.status)

    if scan_result.status == "success":
        render_scan = scan
        grid = _fen_to_grid(scan.fen)
    else:
        # In-memory sanitized copy (DB untouched): render only the error,
        # never FEN + error or stale evaluation/move output together.
        render_scan = copy.copy(scan)
        render_scan.fen = ""
        render_scan.analysis = {}
        render_scan.confidence = {}
        render_scan.eval_cp = None
        render_scan.mate_in = None
        render_scan.best_move_san = ""
        render_scan.best_move = ""
        render_scan.evaluation = ""
        render_scan.opening_name = ""
        render_scan.eco_code = ""
        render_scan.move_history = ""
        render_scan.eval_history = []
        render_scan.status = Scan.Status.FAILED
        render_scan.error_message = scan_result.error_message or "Scan failed."
        grid = [["" for _ in range(8)] for _ in range(8)]

    context = _scan_detail_context(render_scan)
    context.update(
        {
            "scan_result": scan_result,
            "board": grid,
            "grid": grid,
            "fen_grid": grid,
            "board_grid": grid,
            "fen_board": grid,
        }
    )
    logger.info(
        "scan_detail rendered_scan scan_id=%s rendered_scan.status=%s "
        "rendered_scan.fen=%r rendered_scan.error_message=%r template=scans/detail.html",
        scan_id,
        render_scan.status,
        render_scan.fen,
        render_scan.error_message,
    )
    _log_view_stage(scan_id, "success", result_status=scan_result.status)
    return render(request, "scans/detail.html", context)


def _log_view_stage(scan_id, phase, **fields):
    extras = " ".join(f"{key}={value}" for key, value in fields.items())
    logger.info(
        "scan stage boundary scan_id=%s stage=view phase=%s%s",
        scan_id,
        phase,
        (" " + extras) if extras else "",
    )


def _fen_to_grid(fen: str, size: int = 8) -> list[list[str]]:
    """Convert a FEN string into an 8x8 grid array for the frontend.

    Rows are ordered from rank 8 (top) to rank 1 (bottom); each cell holds
    the piece symbol (FEN letter, uppercase = white) or "" for an empty
    square. Returns an empty grid if the FEN cannot be parsed.
    """
    empty = [["" for _ in range(size)] for _ in range(size)]
    if not fen:
        return empty
    try:
        board = chess.Board(fen)
    except (ValueError, TypeError):
        return empty
    grid = []
    for rank in range(size - 1, -1, -1):
        row = []
        for file in range(size):
            piece = board.piece_at(chess.square(file, rank))
            row.append(piece.symbol() if piece else "")
        grid.append(row)
    return grid


def _render_named(request, template_names, context, status=200):
    """Render the first available template from ``template_names``."""
    template = select_template(template_names)
    return render(request, template.template.name, context, status=status)


def _scan_detail_context(scan):
    """Build the shared context for a scan's detail page."""
    grid = _fen_to_grid(scan.fen)
    image_name = (scan.image.name or "").lower() if scan.image else ""
    # PGN imports have no board photo. Older imports stored the .pgn filename
    # in `image`, while current imports leave it empty and populate the move
    # record immediately, so use both signals.
    is_pgn_upload = image_name.endswith(".pgn") or (
        not image_name and bool(scan.move_history or scan.eval_history)
    )
    return {
        "scan": scan,
        "is_pgn_upload": is_pgn_upload,
        # 8x8 grid array for the frontend (aliases for convenience).
        "board": grid,
        "grid": grid,
        "fen_grid": grid,
        "board_grid": grid,
        "fen_board": grid,
        # True when parsing produced no position at all. The board still
        # renders as an editable empty grid so the user can set it up.
        "needs_manual_setup": not any(cell for row in grid for cell in row),
    }


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

def upload_scan(request):
    """Handle image upload; heavy processing runs in a background Celery task.

    Save the image, mark the scan PENDING, trigger `process_scan_task`,
    and immediately redirect to the detail page.
    """
    if request.method == "POST":
        image = request.FILES.get("image")
        if image is None:
            return _render_named(
                request,
                ["scans/upload.html", "scans/home.html"],
                {
                    "form": ScanForm(),
                    "recent": Scan.objects.all()[:6],
                    "error": "Please provide an image file.",
                },
                status=400,
            )

        side_to_move = _side_to_move_from_request(request)

        scan = Scan(image=image, side_to_move=side_to_move, status=Scan.Status.PENDING)
        scan.save()  # persist first so the uploaded file has a path on disk

        # Offload heavy image processing + engine analysis to Celery.
        process_scan_task.delay(scan.pk)

        return redirect("detail", uuid=scan.uuid)

    # GET: render an upload form if a template exists, otherwise the home form.
    return _render_named(
        request,
        ["scans/upload.html", "scans/home.html"],
        {"form": ScanForm(), "recent": Scan.objects.all()[:6]},
    )


def health(request):
    """Lightweight liveness probe for Railway / monitoring."""
    return JsonResponse({"status": "ok"})


def home(request):
    if request.method == "POST":
        # The home page form posts here; reuse the upload pipeline.
        return upload_scan(request)
    form = ScanForm()
    recent = Scan.objects.all()[:6]
    return render(request, "scans/home.html", {"form": form, "recent": recent})


def detail(request, uuid):
    """Render the detail page for a scan, keyed by its UUID."""
    scan = get_object_or_404(Scan, uuid=uuid)
    return _render_scan_detail(request, scan)


def scan_detail(request, pk):
    scan = get_object_or_404(Scan, pk=pk)
    return _render_scan_detail(request, scan)


def history(request):
    """List all scans, newest first."""
    scans = Scan.objects.all().order_by("-created_at")
    return _render_named(
        request,
        ["scans/history.html", "scans/list.html"],
        {"scans": scans},
    )


def scan_list(request):
    scans = Scan.objects.all().order_by("-created_at")
    return render(request, "scans/list.html", {"scans": scans})


@require_POST
def update_fen(request, uuid):
    """No-JS fallback: update a scan's FEN, re-run analysis, and redirect."""
    scan = get_object_or_404(Scan, uuid=uuid)
    fen = (request.POST.get("fen") or "").strip()
    if not fen:
        scan.error_message = "Please provide a FEN string."
        scan.status = Scan.Status.FAILED
        scan.save(update_fields=["error_message", "status", "updated_at"])
        return redirect("detail", uuid=scan.uuid)

    try:
        board = chess.Board(fen)
    except (ValueError, TypeError) as exc:
        scan.error_message = f"Invalid FEN: {exc}"
        scan.status = Scan.Status.FAILED
        scan.save(update_fields=["error_message", "status", "updated_at"])
        return redirect("detail", uuid=scan.uuid)

    if not board.is_valid():
        scan.error_message = "Invalid FEN: position is not legal."
        scan.status = Scan.Status.FAILED
        scan.save(update_fields=["error_message", "status", "updated_at"])
        return redirect("detail", uuid=scan.uuid)

    fen = board.fen()
    scan.fen = fen
    scan.side_to_move = fen.split()[1] if len(fen.split()) > 1 else scan.side_to_move
    scan.error_message = ""

    try:
        analysis = analyze_fen(fen)
        scan.analysis = _json_safe(analysis)
        scan.eval_cp = analysis.get("eval_cp")
        scan.mate_in = analysis.get("mate_in")
        scan.best_move_san = analysis.get("best_move_san") or ""
        scan.best_move = scan.best_move_san or analysis.get("best_move") or ""
        evaluation = analysis.get("evaluation")
        scan.evaluation = "" if evaluation is None else str(evaluation)
        scan.status = Scan.Status.PROCESSED
    except Exception as exc:
        scan.status = Scan.Status.FAILED
        scan.error_message = str(exc)

    scan.save()
    return redirect("detail", uuid=scan.uuid)


@csrf_exempt
@require_POST
def analyze_fen_api(request):
    """Analyze an arbitrary FEN sent as JSON and return engine output."""
    # Parse JSON body (fall back to form-encoded data).
    payload = None
    if request.body:
        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"error": "Invalid JSON payload."}, status=400)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid JSON payload."}, status=400)

    fen = payload.get("fen")
    if fen is None and request.POST:
        fen = request.POST.get("fen")
    if not fen or not isinstance(fen, str):
        return JsonResponse({"error": "Missing required 'fen' string."}, status=400)

    fen = fen.strip()

    # Validate the FEN before analysis; invalid input -> HTTP 400.
    try:
        board = chess.Board(fen)
    except (ValueError, TypeError) as exc:
        return JsonResponse({"error": f"Invalid FEN: {exc}"}, status=400)
    if not board.is_valid():
        return JsonResponse({"error": "Invalid FEN: position is not legal."}, status=400)

    try:
        analysis = analyze_fen(fen)
    except Exception as exc:
        return JsonResponse({"error": f"Analysis failed: {exc}"}, status=400)

    return JsonResponse(
        {
            "eval_cp": analysis.get("eval_cp"),
            "mate_in": analysis.get("mate_in"),
            "best_move_san": analysis.get("best_move_san"),
            "legal_moves": analysis.get("legal_moves", []),
            "turn": analysis.get("turn"),
        }
    )


# ---------------------------------------------------------------------------
# PGN import / export
# ---------------------------------------------------------------------------

def _pgn_text_from_request(request):
    """Return PGN text from the uploaded file in ``request``.

    Accepts the usual file field names (``pgn``, ``file``, ``pgn_file``,
    ``upload``) and falls back to any other uploaded file, then to PGN
    text posted directly as a form field or request body.
    """
    uploaded = None
    for field in ("pgn", "file", "pgn_file", "upload"):
        uploaded = request.FILES.get(field)
        if uploaded is not None:
            break
    if uploaded is None and request.FILES:
        uploaded = next(iter(request.FILES.values()))

    if uploaded is not None:
        content = uploaded.read()
        if isinstance(content, bytes):
            return content.decode("utf-8", errors="replace")
        return str(content)

    for field in ("pgn", "pgn_file", "file"):
        value = request.POST.get(field)
        if value:
            return str(value)
    try:
        body = request.body
    except Exception:
        # `request.body` is unavailable once form data has been read.
        body = b""
    if body:
        return body.decode("utf-8", errors="replace")
    return None


def _game_move_history(game):
    """Render a PGN game's moves as SAN with move numbers.

    e.g. ``"1. e4 e5 2. Nf3 Nc6"``. Uses ``game.mainline_moves()``.
    """
    board = game.board()          # starting position
    tokens = []
    for move in game.mainline_moves():
        if board.turn == chess.WHITE:
            tokens.append(f"{board.fullmove_number}.")
        elif not tokens:
            tokens.append(f"{board.fullmove_number}...")
        tokens.append(board.san(move))
        board.push(move)
    return " ".join(tokens)


def _game_final_fen(game):
    """Return the FEN of a parsed PGN game's final position.

    ``game.board()`` is the board at the root node (the starting
    position), so the final position is taken from the end node;
    game-like objects that only expose ``board()`` are used as a
    fallback.
    """
    fen = None
    end = getattr(game, "end", None)
    if callable(end):
        try:
            fen = end().board().fen()
        except Exception:
            fen = None
    if not isinstance(fen, str):
        try:
            fen = game.board().fen()
        except Exception:
            fen = None
    if fen is None:
        raise ValueError("Could not determine the final position from the PGN file.")
    return fen if isinstance(fen, str) else str(fen)


@require_POST
def import_pgn(request):
    """Import the first game from an uploaded ``.pgn`` file.

    Parses the game with ``chess.pgn.read_game()``, extracts the final
    position's FEN, runs ``analyze_fen()``, saves the FEN and analysis
    to a new ``Scan``, and redirects to that scan's detail page.
    """
    pgn_text = _pgn_text_from_request(request)
    if not pgn_text or not pgn_text.strip():
        return HttpResponseBadRequest("Please provide a .pgn file.")

    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except Exception as exc:
        return HttpResponseBadRequest(f"Invalid PGN file: {exc}")
    if game is None:
        return HttpResponseBadRequest("Invalid PGN file: no game found.")

    try:
        fen = _game_final_fen(game)
    except Exception as exc:
        return HttpResponseBadRequest(f"Invalid PGN file: {exc}")

    parts = fen.split()
    side_to_move = parts[1] if len(parts) > 1 and parts[1] in ("w", "b") else "w"

    scan = Scan(
        fen=fen,
        side_to_move=side_to_move,
        status=Scan.Status.PENDING,
        move_history=_game_move_history(game),
        # PGN headers `[ECO]` / `[Opening]`, if present; Lichess detection
        # in `process_pgn_review_task` refines/falls back to these.
        eco_code=(game.headers.get("ECO") or "").strip(),
        opening_name=(game.headers.get("Opening") or "").strip(),
    )
    scan.save()

    # Game review: analyze every move in a background Celery task.
    process_pgn_review_task.delay(scan.pk)
    return redirect("detail", uuid=scan.uuid)


def export_pgn(request, uuid=None, pk=None):
    """Export a scan's FEN position as a downloadable ``.pgn`` file."""
    if isinstance(pk, Scan):
        scan = pk
    elif isinstance(uuid, Scan):
        scan = uuid
    elif pk is not None:
        scan = get_object_or_404(Scan, pk=pk)
    elif isinstance(uuid, int):
        # A primary key passed positionally (instead of a UUID).
        scan = get_object_or_404(Scan, pk=uuid)
    else:
        scan = get_object_or_404(Scan, uuid=uuid)

    fen = (scan.fen or "").strip()
    try:
        board = chess.Board(fen) if fen else chess.Board()
    except (ValueError, TypeError):
        # Legacy scans may have a blank/invalid FEN; export the start position.
        board = chess.Board()

    pgn_game = chess.pgn.Game.from_board(board)
    response = HttpResponse(str(pgn_game), content_type="application/x-chess-pgn")
    response["Content-Disposition"] = 'attachment; filename="game.pgn"'
    return response
