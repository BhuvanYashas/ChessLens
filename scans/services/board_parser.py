"""Chessboard image parsing.

`parse_board(image_path)` opens a board image with Pillow, crops it into an
8x8 grid (64 squares), and returns one dictionary per square.

Note: piece detection here assigns pieces by the **starting chess position**
(it is not a trained vision model); a dummy per-square confidence score is
generated with ``random.uniform(0.75, 0.99)``.
"""
import random

from PIL import Image

# Standard FEN letters, prefixed with color: "w" = white, "b" = black.
_FILES = ["a", "b", "c", "d", "e", "f", "g", "h"]

# Starting position piece layout, keyed by square name.
_START_POSITION = {
    # Black back rank (rank 8)
    "a8": "bR", "b8": "bN", "c8": "bB", "d8": "bQ",
    "e8": "bK", "f8": "bB", "g8": "bN", "h8": "bR",
    # White back rank (rank 1)
    "a1": "wR", "b1": "wN", "c1": "wB", "d1": "wQ",
    "e1": "wK", "f1": "wB", "g1": "wN", "h1": "wR",
}
# Black pawns on rank 7, white pawns on rank 2.
for _file in _FILES:
    _START_POSITION[f"{_file}7"] = "bP"
    _START_POSITION[f"{_file}2"] = "wP"

_GRID_SIZE = 8


def _square_name(file_index: int, rank_index: int) -> str:
    """Square name for file index 0-7 (a-h) and rank index 0-7 (1-8)."""
    return f"{_FILES[file_index]}{rank_index + 1}"


def parse_board(image_path) -> list[dict]:
    """Parse a chessboard image into a list of 64 per-square dictionaries.

    Opens ``image_path`` with Pillow, crops it into an 8x8 grid (ordered
    rank 8 -> rank 1, file a -> h per rank), and returns
    ``[{"square": "a8", "piece": "bR", "confidence": 0.95}, ...]``.
    ``piece`` is ``None`` for empty squares; pieces are assigned from the
    starting chess position. ``confidence`` is a dummy random float in
    [0.75, 0.99].
    """
    squares = []

    with Image.open(image_path) as img:
        img = img.convert("RGB")
        width, height = img.size
        square_w = max(1, width // _GRID_SIZE)
        square_h = max(1, height // _GRID_SIZE)

        # Rank 8 (top) -> rank 1 (bottom); file a (left) -> h (right).
        for rank_index in range(_GRID_SIZE - 1, -1, -1):
            top = (_GRID_SIZE - 1 - rank_index) * square_h
            bottom = top + square_h
            for file_index in range(_GRID_SIZE):
                left = file_index * square_w
                right = left + square_w
                # Crop the individual square from the board image.
                _crop = img.crop((left, top, right, bottom))

                square_name = _square_name(file_index, rank_index)
                squares.append(
                    {
                        "square": square_name,
                        "piece": _START_POSITION.get(square_name),
                        "confidence": random.uniform(0.75, 0.99),
                    }
                )

    return squares
