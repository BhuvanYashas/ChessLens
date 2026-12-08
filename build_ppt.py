"""Build ChessLens_Pitch.pptx — a premium, gradient-free dark deck.

Run:  python build_ppt.py
Requires: python-pptx
"""

from __future__ import annotations

from pathlib import Path
import sys

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# ---------------------------------------------------------------------------
# Design tokens
# ---------------------------------------------------------------------------

BG = RGBColor(0x11, 0x11, 0x11)          # #111111
SURFACE = RGBColor(0x18, 0x18, 0x1B)     # #18181b
AMBER = RGBColor(0xFB, 0xBF, 0x24)       # #fbbf24
MINT = RGBColor(0x9F, 0xD3, 0xA6)        # #9fd3a6
TEXT = RGBColor(0xF3, 0xF0, 0xE8)        # #f3f0e8
MUTED = RGBColor(0x8B, 0x9A, 0x93)       # #8b9a93

DISPLAY_FONT = "Inter Display Light"
BODY_FONT = "Inter"
SYMBOL_FONT = "Segoe UI Symbol"

SLIDE_W = 13.333
SLIDE_H = 7.5
MARGIN = 0.9
CONTENT_W = SLIDE_W - (MARGIN * 2)

OUT_PATH = Path(__file__).resolve().parent / "ChessLens_Pitch.pptx"


# ---------------------------------------------------------------------------
# Shape helpers
# ---------------------------------------------------------------------------


def add_slide(prs: Presentation):
    """Add a blank slide with a solid #111111 background."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = BG
    return slide


def _style_run(
    run,
    *,
    size: float,
    color: RGBColor,
    font: str = BODY_FONT,
    bold: bool = False,
    italic: bool = False,
    spc: int | None = None,
) -> None:
    font_obj = run.font
    font_obj.name = font
    font_obj.size = Pt(size)
    font_obj.bold = bold
    font_obj.italic = italic
    font_obj.color.rgb = color
    if spc is not None:
        # DrawingML character spacing, in hundredths of a point.
        run._r.get_or_add_rPr().set("spc", str(spc))


def add_text(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    content,
    *,
    size: float = 18,
    color: RGBColor = TEXT,
    font: str = BODY_FONT,
    bold: bool = False,
    italic: bool = False,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    line_spacing: float | None = None,
    space_after: float = 0,
    spc: int | None = None,
    name: str | None = None,
):
    """Add a text box. `content` may be a string or a list of run dicts."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name

    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = None
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    frame.vertical_anchor = anchor

    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    paragraph.space_after = Pt(space_after)
    if line_spacing is not None:
        paragraph.line_spacing = line_spacing

    runs = content if isinstance(content, list) else [{"text": content}]
    for spec in runs:
        run = paragraph.add_run()
        run.text = spec["text"]
        _style_run(
            run,
            size=spec.get("size", size),
            color=spec.get("color", color),
            font=spec.get("font", font),
            bold=spec.get("bold", bold),
            italic=spec.get("italic", italic),
            spc=spec.get("spc", spc),
        )
    return box


def add_rect(slide, x, y, w, h, *, fill: RGBColor, name: str | None = None):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    shape.shadow.inherit = False
    if name:
        shape.name = name
    return shape


def add_card(slide, x, y, w, h, *, name: str | None = None):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.adjustments[0] = 0.055
    shape.fill.solid()
    shape.fill.fore_color.rgb = SURFACE
    shape.line.fill.background()
    shape.shadow.inherit = False
    if name:
        shape.name = name
    return shape


def add_rule(slide, x, y, w, *, color: RGBColor = MUTED, width: float = 0.75, name: str | None = None):
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT,
        Inches(x),
        Inches(y),
        Inches(x + w),
        Inches(y),
    )
    line.line.color.rgb = color
    line.line.width = Pt(width)
    if name:
        line.name = name
    return line


def add_header(slide, eyebrow: str, number: str) -> None:
    add_rect(slide, MARGIN, 0.55, 0.26, 0.026, fill=AMBER, name=f"accent_{number}")
    add_text(
        slide,
        MARGIN + 0.38,
        0.47,
        9.2,
        0.28,
        eyebrow.upper(),
        size=9.5,
        color=MUTED,
        bold=True,
        spc=180,
        name=f"eyebrow_{number}",
    )
    add_text(
        slide,
        10.95,
        0.47,
        1.48,
        0.28,
        [
            {"text": number, "color": AMBER},
            {"text": "  /  05", "color": MUTED},
        ],
        size=9.5,
        bold=True,
        align=PP_ALIGN.RIGHT,
        spc=120,
        name=f"page_{number}",
    )


def add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


# ---------------------------------------------------------------------------
# Slides
# ---------------------------------------------------------------------------


def build_title_slide(prs: Presentation) -> None:
    slide = add_slide(prs)

    # Minimal brand tile
    tile_size = 1.12
    tile_x = (SLIDE_W - tile_size) / 2
    add_card(slide, tile_x, 0.72, tile_size, tile_size, name="s1_brand_tile")
    add_text(
        slide,
        tile_x,
        0.72,
        tile_size,
        tile_size,
        "♞",
        size=46,
        color=AMBER,
        font=SYMBOL_FONT,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
        name="s1_brand_mark",
    )

    add_text(
        slide,
        0.9,
        2.28,
        11.53,
        1.45,
        [
            {"text": "Chess Lens", "color": TEXT},
            {"text": ".", "color": AMBER},
        ],
        size=84,
        font=DISPLAY_FONT,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
        name="s1_title",
    )

    add_rect(slide, (SLIDE_W - 0.58) / 2, 3.78, 0.58, 0.035, fill=AMBER, name="s1_accent_rule")

    add_text(
        slide,
        0.9,
        4.02,
        CONTENT_W,
        0.45,
        "Bridging Physical and Digital Chess.",
        size=23,
        color=MUTED,
        align=PP_ALIGN.CENTER,
        name="s1_subtitle",
    )

    add_text(
        slide,
        0.9,
        6.5,
        CONTENT_W,
        0.25,
        "A DJANGO-POWERED CHESS ANALYSIS PLATFORM",
        size=8.5,
        color=MUTED,
        bold=True,
        spc=240,
        align=PP_ALIGN.CENTER,
        name="s1_footer",
    )

    add_notes(
        slide,
        "Open with the disconnect: chess is physical, but analysis lives on a screen. "
        "Chess Lens closes that gap. Pause after the title before advancing.",
    )


def build_problem_solution_slide(prs: Presentation) -> None:
    slide = add_slide(prs)
    add_header(slide, "The problem · The solution", "02")

    add_text(
        slide,
        MARGIN,
        1.02,
        CONTENT_W,
        0.75,
        "Physical chess, digitally blind.",
        size=40,
        font=DISPLAY_FONT,
        name="s2_title",
    )
    add_text(
        slide,
        MARGIN,
        1.74,
        CONTENT_W,
        0.35,
        "The position is on the board. The analysis is somewhere else.",
        size=15,
        color=MUTED,
        name="s2_subtitle",
    )

    card_y, card_w, card_h = 2.32, 5.65, 3.6
    left_x, right_x = MARGIN, MARGIN + card_w + 0.23

    add_card(slide, left_x, card_y, card_w, card_h, name="s2_problem_card")
    add_rect(slide, left_x + 0.38, card_y + 0.36, 0.28, 0.03, fill=AMBER, name="s2_problem_rule")
    add_text(
        slide,
        left_x + 0.38,
        card_y + 0.49,
        card_w - 0.76,
        0.28,
        "01  —  THE PROBLEM",
        size=9.5,
        color=AMBER,
        bold=True,
        spc=160,
        name="s2_problem_eyebrow",
    )
    add_text(
        slide,
        left_x + 0.38,
        card_y + 0.88,
        card_w - 0.76,
        0.85,
        "Disconnected by default.",
        size=25,
        font=DISPLAY_FONT,
        name="s2_problem_heading",
    )
    add_text(
        slide,
        left_x + 0.38,
        card_y + 1.62,
        card_w - 0.76,
        1.15,
        "A real position has no FEN, no engine line, and no move history. "
        "Rebuilding it by hand is slow, error-prone, and breaks the study flow.",
        size=14.5,
        color=MUTED,
        line_spacing=1.18,
        name="s2_problem_body",
    )
    add_text(
        slide,
        left_x + 0.38,
        card_y + 3.04,
        card_w - 0.76,
        0.25,
        "THE SETUP IS THE BOTTLENECK.",
        size=9,
        color=AMBER,
        bold=True,
        spc=140,
        name="s2_problem_tag",
    )

    add_card(slide, right_x, card_y, card_w, card_h, name="s2_solution_card")
    add_rect(slide, right_x + 0.38, card_y + 0.36, 0.28, 0.03, fill=MINT, name="s2_solution_rule")
    add_text(
        slide,
        right_x + 0.38,
        card_y + 0.49,
        card_w - 0.76,
        0.28,
        "02  —  THE SOLUTION",
        size=9.5,
        color=MINT,
        bold=True,
        spc=160,
        name="s2_solution_eyebrow",
    )
    add_text(
        slide,
        right_x + 0.38,
        card_y + 0.88,
        card_w - 0.76,
        0.85,
        "The board becomes the input.",
        size=25,
        font=DISPLAY_FONT,
        name="s2_solution_heading",
    )
    add_text(
        slide,
        right_x + 0.38,
        card_y + 1.62,
        card_w - 0.76,
        1.15,
        "Point a camera at the board. Chess Lens reads it with OpenCV, "
        "validates the position, and runs a complete Stockfish review.",
        size=14.5,
        color=MUTED,
        line_spacing=1.18,
        name="s2_solution_body",
    )
    add_text(
        slide,
        right_x + 0.38,
        card_y + 3.04,
        card_w - 0.76,
        0.25,
        "ONE PHOTO. ONE POSITION. FULL ANALYSIS.",
        size=9,
        color=MINT,
        bold=True,
        spc=140,
        name="s2_solution_tag",
    )

    add_rect(slide, MARGIN, 6.28, 0.3, 0.026, fill=AMBER, name="s2_bottom_rule")
    add_text(
        slide,
        MARGIN + 0.44,
        6.12,
        CONTENT_W - 0.44,
        0.55,
        [
            {"text": "FEN", "color": AMBER, "bold": True},
            {"text": "  —  Forsyth–Edwards Notation: ", "color": TEXT},
            {
                "text": "a text string that records every piece, the side to move, and castling rights.",
                "color": MUTED,
            },
        ],
        size=11.5,
        line_spacing=1.15,
        name="s2_fen_definition",
    )

    add_notes(
        slide,
        "Problem: manual reconstruction kills the study flow. Solution: the board itself "
        "becomes the input — camera, OpenCV, validated FEN, Stockfish.",
    )


def build_features_slide(prs: Presentation) -> None:
    slide = add_slide(prs)
    add_header(slide, "What it does", "03")

    add_text(
        slide,
        MARGIN,
        1.02,
        CONTENT_W,
        0.8,
        "Core Features",
        size=44,
        font=DISPLAY_FONT,
        name="s3_title",
    )
    add_text(
        slide,
        MARGIN,
        1.85,
        CONTENT_W,
        0.35,
        "One pipeline, four ways to use it.",
        size=15,
        color=MUTED,
        name="s3_subtitle",
    )

    card_w, card_h = 5.64, 2.05
    x_positions = [MARGIN, MARGIN + card_w + 0.25]
    y_positions = [2.42, 2.42 + card_h + 0.25]

    features = [
        (
            "01",
            "Image to FEN",
            "Photograph any position and get a validated FEN in seconds.",
            "s3_card_image",
        ),
        (
            "02",
            "Game Review",
            "Move-by-move accuracy, blunder detection, and an engine graph.",
            "s3_card_review",
        ),
        (
            "03",
            "Live Spectator",
            "Follow Lichess games with a delayed Stockfish evaluation.",
            "s3_card_live",
        ),
        (
            "04",
            "Play vs Bot",
            "Test your ideas against the engine at adjustable strength.",
            "s3_card_bot",
        ),
    ]

    for index, (number, title, description, base_name) in enumerate(features):
        x = x_positions[index % 2]
        y = y_positions[index // 2]
        add_card(slide, x, y, card_w, card_h, name=base_name)
        add_text(
            slide,
            x + 0.36,
            y + 0.27,
            1.0,
            0.25,
            number,
            size=10,
            color=AMBER,
            bold=True,
            spc=140,
            name=f"{base_name}_number",
        )
        add_text(
            slide,
            x + 0.36,
            y + 0.62,
            card_w - 0.72,
            0.5,
            title,
            size=21,
            font=DISPLAY_FONT,
            name=f"{base_name}_title",
        )
        add_text(
            slide,
            x + 0.36,
            y + 1.16,
            card_w - 0.72,
            0.7,
            description,
            size=13,
            color=MUTED,
            line_spacing=1.15,
            name=f"{base_name}_body",
        )

    add_notes(
        slide,
        "Introduce each capability as its own beat: capture, review, watch, play. "
        "If animating, reveal the four cards one at a time.",
    )


def build_architecture_slide(prs: Presentation) -> None:
    slide = add_slide(prs)
    add_header(slide, "Under the hood", "04")

    add_text(
        slide,
        MARGIN,
        1.02,
        CONTENT_W,
        0.8,
        "Architecture",
        size=44,
        font=DISPLAY_FONT,
        name="s4_title",
    )
    add_text(
        slide,
        MARGIN,
        1.85,
        CONTENT_W,
        0.35,
        "Real-time updates, asynchronous analysis, one reproducible stack.",
        size=15,
        color=MUTED,
        name="s4_subtitle",
    )

    rows = [
        ("01", "Django Channels", "WebSocket updates for live games and analysis state."),
        ("02", "Celery", "Queues board processing and engine work off the request path."),
        ("03", "OpenCV", "Board detection, perspective correction, and piece recognition."),
        ("04", "Docker", "Reproducible local and production environments."),
        ("05", "Railway", "Managed deployment for web, worker, and Redis services."),
    ]

    start_y = 2.45
    row_h = 0.81
    for index, (number, name, detail) in enumerate(rows):
        y = start_y + (index * row_h)
        add_text(
            slide,
            MARGIN,
            y + 0.13,
            0.55,
            0.25,
            number,
            size=9.5,
            color=AMBER,
            bold=True,
            spc=140,
            name=f"s4_num_{index + 1}",
        )
        add_text(
            slide,
            1.55,
            y + 0.05,
            3.3,
            0.4,
            name,
            size=18,
            font=DISPLAY_FONT,
            name=f"s4_name_{index + 1}",
        )
        add_text(
            slide,
            5.0,
            y + 0.11,
            7.4,
            0.35,
            detail,
            size=13,
            color=MUTED,
            name=f"s4_detail_{index + 1}",
        )
        if index < len(rows) - 1:
            add_rule(
                slide,
                MARGIN,
                y + row_h - 0.035,
                CONTENT_W,
                color=MUTED,
                width=0.5,
                name=f"s4_sep_{index + 1}",
            )

    add_notes(
        slide,
        "Keep this high-level: Channels for real-time, Celery for async work, OpenCV for "
        "vision, Docker for reproducibility, Railway for deployment.",
    )


def build_conclusion_slide(prs: Presentation) -> None:
    slide = add_slide(prs)
    add_header(slide, "The close", "05")

    add_text(
        slide,
        0.9,
        2.05,
        11.53,
        1.2,
        [
            {"text": "Ready for ", "color": TEXT},
            {"text": "Production", "color": MINT},
            {"text": ".", "color": MINT},
        ],
        size=58,
        font=DISPLAY_FONT,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
        name="s5_title",
    )
    add_text(
        slide,
        0.9,
        3.32,
        CONTENT_W,
        0.4,
        "A complete pipeline from physical board to engine-backed insight.",
        size=18,
        color=MUTED,
        align=PP_ALIGN.CENTER,
        name="s5_subtitle",
    )

    add_rect(slide, (SLIDE_W - 0.58) / 2, 4.05, 0.58, 0.035, fill=AMBER, name="s5_accent_rule")

    add_text(
        slide,
        0.9,
        6.52,
        CONTENT_W,
        0.25,
        "Chess Lens — Bridging Physical and Digital Chess.",
        size=9,
        color=MUTED,
        align=PP_ALIGN.CENTER,
        name="s5_footer",
    )

    add_notes(
        slide,
        "Land on 'Ready for Production.' Pause, then close with the tagline: "
        "Bridging physical and digital chess.",
    )


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def build_presentation() -> Path:
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)

    build_title_slide(prs)
    build_problem_solution_slide(prs)
    build_features_slide(prs)
    build_architecture_slide(prs)
    build_conclusion_slide(prs)

    prs.core_properties.title = "Chess Lens — Bridging Physical and Digital Chess"
    prs.core_properties.author = "Chess Lens"
    prs.core_properties.subject = "Django chess analysis platform pitch"
    prs.core_properties.keywords = "Django, OpenCV, Stockfish, Chess, Presentation"

    prs.save(OUT_PATH)
    return OUT_PATH


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def _iter_shapes(shapes):
    """Yield every shape, including shapes nested inside groups."""
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_shapes(shape.shapes)


def verify_presentation(path: Path) -> None:
    """Fail if the deck contains gradients, empty text boxes, or wrong slide count."""
    presentation = Presentation(str(path))
    problems: list[str] = []
    shape_count = 0
    textbox_count = 0

    if len(presentation.slides) != 5:
        problems.append(f"Expected 5 slides, found {len(presentation.slides)}.")

    for slide_index, slide in enumerate(presentation.slides, start=1):
        # Catches gradient fills on the slide background as well as on shapes.
        if "gradFill" in slide._element.xml:
            problems.append(f"Slide {slide_index}: slide XML contains a gradient fill.")

        for shape in _iter_shapes(slide.shapes):
            shape_count += 1
            label = f"Slide {slide_index} / {shape.name}"

            if "gradFill" in shape._element.xml:
                problems.append(f"{label}: contains a Gradient Fill element.")

            fill = getattr(shape, "fill", None)
            if fill is not None:
                try:
                    if fill.type == MSO_FILL.GRADIENT:
                        problems.append(f"{label}: fill type is gradient.")
                except (NotImplementedError, ValueError):
                    pass

            if shape.shape_type == MSO_SHAPE_TYPE.TEXT_BOX:
                textbox_count += 1
                if not shape.text_frame.text.strip():
                    problems.append(f"{label}: text box is empty.")

    if problems:
        print("VERIFICATION FAILED")
        for problem in problems:
            print(f"  - {problem}")
        raise SystemExit(1)

    print(
        "VERIFICATION PASSED: "
        f"{len(presentation.slides)} slides, {shape_count} shapes, "
        f"{textbox_count} non-empty text boxes, 0 gradient fills."
    )


if __name__ == "__main__":
    output = build_presentation()
    print(f"Saved: {output}")
    verify_presentation(output)
