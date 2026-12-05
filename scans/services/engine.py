def analyze_fen(fen) -> dict:
    """Analyze a FEN position and return engine evaluation data."""
    # TODO: implement real Stockfish analysis
    return {
        "fen": fen,
        "best_move": None,
        "evaluation": None,
        "mate": None,
        "pv": [],
    }
