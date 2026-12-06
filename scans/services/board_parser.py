"""Chessboard image parsing with OpenCV.

`parse_board(image_path, occupancy_threshold=0.05)` loads an image with
OpenCV, finds the board via contour detection and **flattens it with a
perspective transform**, converts to grayscale, applies Gaussian blur,
runs Canny edge detection, crops the edge map into an 8x8 grid (64
squares), and measures per-square edge density to decide whether a square
is occupied (`density > occupancy_threshold`).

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

# =====================================================================
# TODO: PIECE CLASSIFICATION IS A PLACEHOLDER.
# We do NOT yet have a trained CNN / real piece classifier. Occupied
# squares are temporarily assigned a piece from `_START_POSITION` (the
# standard chess starting layout) purely so `grid_to_fen()` still has a
# piece to emit. On mid-game boards this assignment is WRONG.
#
# REPLACE THIS with a real per-square classifier, e.g. a YOLO object
# detector (YOLOv8/YOLO11 "chess pieces" model) or a CNN trained on
# piece crops, classifying each occupied square crop into one of
# {wP,wN,wB,wR,wQ,wK,bP,bN,bB,bR,bQ,bK} (and empty), instead of looking
# up `_START_POSITION`. The occupancy/edge-density + perspective logic
# can stay; only `_START_POSITION.get(...)` should be swapped for the
# classifier output.
# =====================================================================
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

# Canny edge-detection thresholds.
_CANNY_LOW = 50
_CANNY_HIGH = 150
_BLUR_KERNEL = (5, 5)

# approxPolyDP tolerance (fraction of contour perimeter) for 4-point match.
_APPROX_EPSILON_RATIO = 0.02

# Output size of the flattened board image.
_WARP_SIZE = 800

# Confidence bounds.
_CONF_OCCUPIED_MIN = 0.80
_CONF_EMPTY_MAX = 0.99


def _square_name(file_index: int, rank_index: int) -> str:
    """Square name for file index 0-7 (a-h) and rank index 0-7 (1-8)."""
    return f"{_FILES[file_index]}{rank_index + 1}"


def _order_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 points as top-left, top-right, bottom-right, bottom-left."""
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[s.argmin()]            # top-left: smallest x+y
    rect[2] = pts[s.argmax()]            # bottom-right: largest x+y
    d = np.diff(pts, axis=1).ravel()
    rect[1] = pts[d.argmin()]            # top-right: smallest y-x
    rect[3] = pts[d.argmax()]            # bottom-left: largest y-x
    return rect


def _find_board_corners(img: np.ndarray):
    """Find the board's 4 corners.

    Grayscale + blur + Canny, then `cv2.findContours`; take the **largest
    contour** and `cv2.approxPolyDP` it; if it has **4 points**, return
    them ordered TL/TR/BR/BL. Returns `None` if no 4-point contour found.
    """
    if img is None or img.size == 0:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, _BLUR_KERNEL, 0)
    edges = cv2.Canny(blurred, _CANNY_LOW, _CANNY_HIGH)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    # Largest contour first (the board should be the biggest 4-sided shape).
    contours = sorted(contours, key=cv2.contourArea, reverse=True)
    for contour in contours:
        perimeter = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, _APPROX_EPSILON_RATIO * perimeter, True)
        if len(approx) == 4:
            return _order_points(approx.reshape(4, 2).astype(np.float32))
    return None


def _warp_board(img: np.ndarray, size: int = _WARP_SIZE) -> np.ndarray:
    """Flatten the board to a `size`x`size` image via perspective transform.

    If no 4-point board contour is found, return the original image.
    """
    corners = _find_board_corners(img)
    if corners is None:
        return img
    dst = np.array(
        [[0, 0], [size - 1, 0], [size - 1, size - 1], [0, size - 1]],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(corners, dst)
    return cv2.warpPerspective(img, matrix, (size, size))


def _confidence_from_density(density: float, occupied: bool) -> float:
    """Real confidence score in [0.80, 0.99] derived from edge density.

    Linear map from edge density 0..1: empty squares (~0 density) are
    ~0.99 confident; a highly complex occupied square (density ~1) ~0.80.
    """
    density = min(max(float(density), 0.0), 1.0)
    confidence = _CONF_EMPTY_MAX - density * (_CONF_EMPTY_MAX - _CONF_OCCUPIED_MIN)
    return round(float(min(_CONF_EMPTY_MAX, max(_CONF_OCCUPIED_MIN, confidence))), 4)


def parse_board(image_path, occupancy_threshold: float = 0.05) -> list[dict]:
    """Parse a chessboard image into a list of 64 per-square dictionaries.

    Finds the board corners, flattens the board with a perspective
    transform, then slices it into an 8x8 grid. A square is "Occupied"
    when its Canny edge-pixel density exceeds `occupancy_threshold`.
    """
    squares = []

    # Load image; cv2.imread returns None if the file can't be read.
    img = cv2.imread(str(image_path))

    # --- Flatten the board (perspective correction) BEFORE slicing 8x8. ---
    edges = None
    if img is not None and img.size > 0:
        img = _warp_board(img)  # corner detection + cv2.warpPerspective
        # Convert to grayscale, blur, then Canny edge detection.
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

            occupied = density > occupancy_threshold

            square_name = _square_name(file_index, rank_index)
            squares.append(
                {
                    "square": square_name,
                    # TODO: replace `_START_POSITION` placeholder with a real
                    # trained classifier (e.g. YOLO) for actual piece identity.
                    "piece": _START_POSITION.get(square_name) if occupied else None,
                    "confidence": _confidence_from_density(density, occupied),
                }
            )

    return squares
