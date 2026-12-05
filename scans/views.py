from django.shortcuts import get_object_or_404, redirect, render

from .forms import ScanForm
from .models import Scan
from .services.board_parser import parse_board
from .services.engine import analyze_fen
from .services.fen_builder import grid_to_fen


def home(request):
    if request.method == "POST":
        form = ScanForm(request.POST, request.FILES)
        if form.is_valid():
            scan = form.save(commit=False)
            scan.status = Scan.Status.PENDING
            scan.save()

            try:
                grid = parse_board(scan.image.path)
                fen = grid_to_fen(grid)
                # respect side to move selected by user
                parts = fen.split()
                if len(parts) > 1:
                    parts[1] = scan.side_to_move
                    fen = " ".join(parts)
                scan.fen = fen
                analysis = analyze_fen(fen)
                scan.best_move = analysis.get("best_move") or ""
                evaluation = analysis.get("evaluation")
                scan.evaluation = "" if evaluation is None else str(evaluation)
                scan.analysis = analysis
                scan.status = Scan.Status.PROCESSED
                scan.save()
            except Exception as exc:
                scan.status = Scan.Status.FAILED
                scan.error_message = str(exc)
                scan.save()
            return redirect("scan_detail", pk=scan.pk)
    else:
        form = ScanForm()
    recent = Scan.objects.all()[:6]
    return render(request, "scans/home.html", {"form": form, "recent": recent})


def scan_detail(request, pk):
    scan = get_object_or_404(Scan, pk=pk)
    return render(request, "scans/detail.html", {"scan": scan})


def scan_list(request):
    scans = Scan.objects.all()
    return render(request, "scans/list.html", {"scans": scans})
