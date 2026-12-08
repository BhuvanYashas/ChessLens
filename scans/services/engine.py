import os
import shutil
from pathlib import Path


def _find_stockfish() -> str | None:
    """Locate a Stockfish executable.

    Honors `STOCKFISH_PATH` (explicit binary path or executable name),
    then checks PATH, then common local installs.
    """
    custom = os.environ.get("STOCKFISH_PATH", "").strip()
    if custom:
        if Path(custom).exists():
            return custom
        found = shutil.which(custom)
        if found:
            return found
        return None

    for name in ("stockfish", "stockfish.exe", "stockfish-windows-x86-64-universal.exe"):
        found = shutil.which(name)
        if found:
            return found
    # Common local install location used in this workspace.
    local = Path.home() / "stockfish" / "stockfish" / "stockfish.exe"
    if local.exists():
        return str(local)
    return None


def analyze_fen(fen: str, depth: int = 14) -> dict:
    """Analyze a FEN position and return engine evaluation data.

    ``depth`` sets the search depth (``chess.engine.Limit(depth=...)``);
    callers needing speed can request a shallow search, e.g. ``depth=10``.

    Always returns a dict. Score values are from the point of view of the
    side to move. In addition to the core keys, the result includes:
    ``eval_cp`` (centipawns, None on mate), ``mate_in`` (moves to mate,
    None when no forced mate is found), ``best_move_san`` (SAN of the
    best move), ``legal_moves`` (UCI strings), and ``turn`` ("w"/"b").
    """
    result = {
        "fen": fen,
        "best_move": None,
        "evaluation": None,
        "mate": None,
        "pv": [],
        "engine": None,
        # Structured outputs used by callers/API.
        "eval_cp": None,
        "mate_in": None,
        "best_move_san": None,
        "legal_moves": [],
        "turn": None,
    }

    # Parse the position with python-chess; board-level info does not need an engine.
    try:
        import chess

        board = chess.Board(fen)
    except Exception:
        # Keep the dummy-safe contract: return a dict even if analysis fails.
        return result

    result["turn"] = "w" if board.turn == chess.WHITE else "b"
    try:
        result["legal_moves"] = [move.uci() for move in board.legal_moves]
    except Exception:
        result["legal_moves"] = []

    engine_path = _find_stockfish()
    if not engine_path:
        return result

    try:
        import chess.engine

        with chess.engine.SimpleEngine.popen_uci(engine_path) as engine:
            info = engine.analyse(board, chess.engine.Limit(depth=depth))
            score = info.get("score")
            pv = info.get("pv", [])

            result["engine"] = Path(engine_path).name
            best_move = pv[0] if pv else None
            result["best_move"] = best_move.uci() if best_move else None
            result["pv"] = [move.uci() for move in pv[:6]]

            if best_move is not None:
                try:
                    result["best_move_san"] = board.san(best_move)
                except Exception:
                    result["best_move_san"] = best_move.uci()

            if score is not None:
                pov = score.white() if board.turn == chess.WHITE else score.black()
                mate = pov.mate()
                if mate is not None:
                    result["mate"] = mate
                    result["mate_in"] = mate
                    result["evaluation"] = f"Mate in {abs(mate)}" if mate > 0 else f"Mated in {abs(mate)}"
                else:
                    cp = pov.score()
                    if cp is not None:
                        result["eval_cp"] = cp
                        pawns = cp / 100
                        result["evaluation"] = f"{pawns:+.2f}"
    except Exception:
        # Keep the dummy-safe contract: return a dict even if analysis fails.
        return result

    return result
