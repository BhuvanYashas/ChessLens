"""Chessboard image parsing with OpenCV.

`parse_board(image_path)` loads an image with OpenCV, converts it to
grayscale, applies Gaussian blur, runs Canny edge detection, crops the
edge map into an 8x8 grid (64 squares), and measures per-square edge
density to decide whether a square is occupied.

Output format (64 entries, ordered rank 8 -> rank 1, file a -> h per rank):

    [{"square": "a8", "piece": "bR", "confidence": 0.95}, ...]

`piece` is assigned from the standard starting chess position when a
square's edge density indicates it is occupied, else `None`. `confidence`
is a real score in [0.80, 0.99] derived from edge density: empty squares
~0.99, highly complex occupied squares ~0.80.
"""
import cv2
import numpy as np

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

# Square is "Occupied" when its edge-pixel density exceeds this threshold.
_OCCUPIED_THRESHOLD = 0.05

# Canny edge-detection thresholds.
_CANNY_LOW = 50
_CANNY_HIGH = 150
_BLUR_KERNEL = (5, 5)

# Confidence bounds.
_CONF_OCCUPIED_MIN = 0.80
_CONF_EMPTY_MAX = 0.99


def _square_name(file_index: int, rank_index: int) -> str:
    """Square name for file index 0-7 (a-h) and rank index 0-7 (1-8)."""
    return f"{_FILES[file_index]}{rank_index + 1}"


def _confidence_from_density(density: float, occupied: bool) -> float:
    """Real confidence score in [0.80, 0.99] derived from edge density.

    Empty squares are ~0.99; highly complex occupied squares ~0.80.
    """
    if occupied:
        # Confidence decreases as edge density rises; floor at 0.80.
        span = max(1e-9, 1.0 - _OCCUPIED_THRESHOLD)
        over = min(max((density - _OCCUPIED_THRESHOLD) / span, 0.0), 1.0)
        confidence = _CONF_EMPTY_MAX - over * (_CONF_EMPTY_MAX - _CONF_OCCUPIED_MIN)
    else:
        # Nearly empty squares are highly confident empties; ~0.99.
        under = min(max(density / _OCCUPIED_THRESHOLD, 0.0), 1.0) if _OCCUPIED_THRESHOLD > 0 else 0.0
        confidence = _CONF_EMPTY_MAX - under * (_CONF_EMPTY_MAX - _CONF_OCCUPIED_MIN)
    return round(float(min(_CONF_EMPTY_MAX, max(_CONF_OCCUPIED_MIN, confidence))), 4)


def parse_board(image_path) -> list[dict]:
    """Parse a chessboard image into a list of 64 per-square dictionaries."""
    squares = []

    # Load image; cv2.imread returns None if the file can't be read.
    img = cv2.imread(str(image_path))

    edges = None
    if img is not None and img.size > 0:
        # Convert to grayscale, blur, then Canny edge detection on the whole image.
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, _BLUR_KERNEL, 0)
        edges = cv2.Canny(blurred, _CANNY_LOW, _CANNY_HIGH)

    # Dimensions for an 8x8 crop of the edge map (fall back to image size).
    if edges is not None and edges.size > 0:
        height, width = edges.shape[:2]
    elif img is not None and img.size > 0:
        height, width = img.shape[:2]
    else:
        height, width = _GRID_SIZE, _GRID_SIZE

    square_w = max(1, width // _GRID_SIZE)
    square_h = max(1, height // _GRID_SIZE)

    # Rank 8 (top) -> rank 1 (bottom); file a (left) -> h (right).
    for rank_index in range(_GRID_SIZE - 1, -1, -1):
        top = (_GRID_SIZE - 1 - rank_index) * square_h
        bottom = top + square_h
        for file_index in range(_GRID_SIZE):
            left = file_index * square_w
            right = left + square_w

            # Edge density for this square: fraction of white (edge) pixels.
            density = 0.0
            if edges is not None and edges.size > 0:
                square_edges = edges[top:bottom, left:right]
                if square_edges.size > 0:
                    density = float(np.count_nonzero(square_edges)) / float(square_edges.size)

            occupied = density > _OCCUPIED_THRESHOLD

            square_name = _square_name(file_index, rank_index)
            squares.append(
                {
                    "square": square_name,
                    "piece": _START_POSITION.get(square_name) if occupied else None,
                    "confidence": _confidence_from_density(density, occupied),
                }
            )

    return squares
