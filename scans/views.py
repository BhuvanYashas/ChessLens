import json

import chess
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import select_template
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .forms import ScanForm
from .models import Scan
from .services.board_parser import parse_board
from .services.engine import analyze_fen
from .services.fen_builder import grid_to_fen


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


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

def upload_scan(request):
    """Handle image upload, board parsing, engine analysis, and persistence."""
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

        try:
            # Parse the uploaded image into a board grid.
            grid = parse_board(scan.image.path)
            # Build a FEN from the parsed grid.
            fen = grid_to_fen(grid)
            # Respect the side-to-move selected by the user.
            fen = _apply_side_to_move(fen, side_to_move)
            # Run engine analysis on the resulting position.
            analysis = analyze_fen(fen)

            scan.fen = fen
            scan.side_to_move = fen.split()[1] if len(fen.split()) > 1 else side_to_move
            # Confidence JSON produced by the board parser (raw, JSON-safe).
            scan.confidence = _json_safe(grid)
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

    # GET: render an upload form if a template exists, otherwise the home form.
    return _render_named(
        request,
        ["scans/upload.html", "scans/home.html"],
        {"form": ScanForm(), "recent": Scan.objects.all()[:6]},
    )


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
    grid = _fen_to_grid(scan.fen)
    context = {
        "scan": scan,
        # 8x8 grid array for the frontend (aliases for convenience).
        "board": grid,
        "grid": grid,
        "fen_grid": grid,
        "board_grid": grid,
        "fen_board": grid,
    }
    return render(request, "scans/detail.html", context)


def scan_detail(request, pk):
    scan = get_object_or_404(Scan, pk=pk)
    grid = _fen_to_grid(scan.fen)
    context = {
        "scan": scan,
        "board": grid,
        "grid": grid,
        "fen_grid": grid,
        "board_grid": grid,
        "fen_board": grid,
    }
    return render(request, "scans/detail.html", context)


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
