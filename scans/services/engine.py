import shutil
from pathlib import Path


def _find_stockfish() -> str | None:
    """Locate a Stockfish executable on PATH or in common local installs."""
    for name in ("stockfish", "stockfish.exe", "stockfish-windows-x86-64-universal.exe"):
        found = shutil.which(name)
        if found:
            return found
    # Common local install location used in this workspace.
    local = Path.home() / "stockfish" / "stockfish" / "stockfish.exe"
    if local.exists():
        return str(local)
    return None


def analyze_fen(fen: str) -> dict:
    """Analyze a FEN position and return engine evaluation data."""
    result = {
        "fen": fen,
        "best_move": None,
        "evaluation": None,
        "mate": None,
        "pv": [],
        "engine": None,
    }

    engine_path = _find_stockfish()
    if not engine_path:
        return result

    try:
        import chess
        import chess.engine

        with chess.engine.SimpleEngine.popen_uci(engine_path) as engine:
            board = chess.Board(fen)
            info = engine.analyse(board, chess.engine.Limit(depth=14))
            score = info.get("score")
            pv = info.get("pv", [])

            result["engine"] = Path(engine_path).name
            result["best_move"] = pv[0].uci() if pv else None
            result["pv"] = [move.uci() for move in pv[:6]]

            if score is not None:
                pov = score.white() if board.turn == chess.WHITE else score.black()
                mate = pov.mate()
                if mate is not None:
                    result["mate"] = mate
                    result["evaluation"] = f"Mate in {abs(mate)}" if mate > 0 else f"Mated in {abs(mate)}"
                else:
                    cp = pov.score()
                    if cp is not None:
                        pawns = cp / 100
                        result["evaluation"] = f"{pawns:+.2f}"
    except Exception:
        # Keep the dummy-safe contract: return a dict even if analysis fails.
        return result

    return result
