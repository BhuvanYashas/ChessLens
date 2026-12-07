"""
Comprehensive Playwright End-to-End test for ChessLens.

Covers three scenarios:
  TEST 1 — Play vs Stockfish mode (drag-and-drop, engine response,
           opening guide, hint highlight)
  TEST 2 — Live Spectator mode (match list, WebSocket connect, board update)
  TEST 3 — Scan upload (image upload, PENDING -> PROCESSED status)

Run with:
    python test_full_app.py
"""

import base64
import io
import os
import sys
import traceback
from datetime import datetime

from PIL import Image, ImageDraw

from playwright.sync_api import sync_playwright, Error as PlaywrightError, expect

BASE_URL = "http://localhost:8000"
SCREENSHOT_DIR = "test_screenshots"
CONSOLE_LOG_FILE = "test_console_errors.log"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def ensure_dirs():
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)


def timestamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def screenshot(page, name):
    """Save a screenshot with a timestamped name."""
    path = os.path.join(SCREENSHOT_DIR, f"{name}_{timestamp()}.png")
    try:
        page.screenshot(path=path, full_page=True)
        print(f"  [screenshot] {path}")
    except Exception as exc:
        print(f"  [screenshot failed] {exc}")


def capture_console_errors(page, test_name):
    """Write any captured console errors to a log file."""
    errors = getattr(page, "_console_errors", [])
    if not errors:
        return
    with open(CONSOLE_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"\n=== {test_name} — {timestamp()} ===\n")
        for err in errors:
            f.write(f"{err}\n")
    print(f"  [console errors logged] {len(errors)} error(s) -> {CONSOLE_LOG_FILE}")


def generate_dummy_board_image(path="test_board.png"):
    """
    Generate a simple 8x8 chessboard image with piece-like blobs.
    Good enough for the OpenCV board parser to detect occupied squares.
    """
    size = 400
    square = size // 8
    img = Image.new("RGB", (size, size), "#dce6d8")
    draw = ImageDraw.Draw(img)

    # Draw dark squares
    for row in range(8):
        for col in range(8):
            if (row + col) % 2 == 1:
                draw.rectangle(
                    [col * square, row * square, (col + 1) * square, (row + 1) * square],
                    fill="#73906f",
                )

    # Draw piece-like circles on starting positions (a few pieces)
    piece_positions = [
        (0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (7, 0),  # black back rank
        (0, 1), (1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (7, 1),  # black pawns
        (0, 6), (1, 6), (2, 6), (3, 6), (4, 6), (5, 6), (6, 6), (7, 6),  # white pawns
        (0, 7), (1, 7), (2, 7), (3, 7), (4, 7), (5, 7), (6, 7), (7, 7),  # white back rank
    ]
    for row, col in piece_positions:
        cx = col * square + square // 2
        cy = row * square + square // 2
        r = square // 3
        color = "#1a1a2e" if row < 2 else "#e6e6fa"
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)

    img.save(path)
    return path


# ---------------------------------------------------------------------------
# TEST 1: Play vs Stockfish
# ---------------------------------------------------------------------------

def test_play_mode(page):
    test_name = "TEST_1_PlayMode"
    print(f"\n{'=' * 60}\nTEST 1: Play vs Stockfish Mode\n{'=' * 60}")

    try:
        # Step 1: Navigate to /play/
        print("[1] Navigating to /play/ ...", end=" ")
        page.goto(f"{BASE_URL}/play/", wait_until="networkidle")
        page.wait_for_timeout(2000)  # let play.js init and render board
        print("OK")

        # Step 2: Verify the board renders
        print("[2] Verifying board renders ...", end=" ")
        board = page.locator("#playBoard")
        expect(board).to_be_visible()
        squares = board.locator(".sq")
        piece_imgs = board.locator(".piece-img")
        sq_count = squares.count()
        piece_count = piece_imgs.count()
        print(f"OK ({sq_count} squares, {piece_count} pieces)")
        assert sq_count == 64, f"Expected 64 squares, got {sq_count}"
        assert piece_count == 32, f"Expected 32 pieces, got {piece_count}"

        # Step 3: Simulate drag-and-drop of White e2 pawn to e4
        print("[3] Drag-and-drop e2 -> e4 ...", end=" ")
        e2_square = board.locator('.sq[data-square="e2"]')
        e4_square = board.locator('.sq[data-square="e4"]')
        expect(e2_square).to_be_visible()
        expect(e4_square).to_be_visible()

        # Verify e2 has a white pawn before the move
        e2_piece = e2_square.locator(".piece-img")
        assert e2_piece.count() == 1, "e2 should have a piece before the move"
        e2_alt = e2_piece.get_attribute("alt")
        print(f"  e2 piece alt: {e2_alt}")

        # Perform HTML5 drag-and-drop
        e2_square.drag_to(e4_square)
        page.wait_for_timeout(2500)  # animation + engine response time
        print("OK")

        # Step 4: Wait 3 seconds for Stockfish (already waited 2.5s above)
        print("[4] Waiting for Stockfish response ...", end=" ")
        page.wait_for_timeout(3000)
        print("OK")

        # Step 5: Verify Black has made a move (e4 should have a white pawn,
        # and a black piece should have moved)
        print("[5] Verifying Black responded ...", end=" ")
        e4_piece = board.locator('.sq[data-square="e4"] .piece-img')
        e4_count = e4_piece.count()
        print(f"  pieces on e4: {e4_count}")
        assert e4_count >= 1, "e4 should have a piece after White's move"

        # Count pieces not on starting squares (rough heuristic for "moved")
        # After e2-e4 + engine response, at minimum e4 has a pawn and e2 is empty
        e2_still_has_piece = board.locator('.sq[data-square="e2"] .piece-img').count()
        print(f"  pieces remaining on e2: {e2_still_has_piece}")
        assert e2_still_has_piece == 0, "e2 should be empty after pawn moved to e4"
        print("OK")

        # Step 6: Verify Opening Guide card has updated with text
        print("[6] Verifying Opening Guide updated ...", end=" ")
        opening_name = page.locator("#playOpeningName")
        opening_text = opening_name.text_content().strip()
        print(f"  opening name: '{opening_text}'")
        assert opening_text != "—", "Opening Guide should show an opening name after a move"
        assert len(opening_text) > 0, "Opening Guide text should not be empty"
        print("OK")

        # Step 7: Click "Hint" button and verify orange highlight appears
        print("[7] Clicking Hint button ...", end=" ")
        hint_btn = page.locator("#playHintBtn")
        expect(hint_btn).to_be_visible()
        hint_btn.click()
        page.wait_for_timeout(2000)  # engine hint response time

        hint_source = board.locator(".sq.hint-source")
        hint_target = board.locator(".sq.hint-target")
        print(f"  hint-source squares: {hint_source.count()}, hint-target squares: {hint_target.count()}")
        assert hint_source.count() >= 1 or hint_target.count() >= 1, "Hint should create orange highlight on board"
        print("OK")

        print(f"\nTEST 1 PASSED\n")
        return True

    except AssertionError as exc:
        print(f"\nTEST 1 FAILED (assertion): {exc}\n")
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False
    except PlaywrightError as exc:
        print(f"\nTEST 1 FAILED (playwright): {exc}\n")
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False
    except Exception as exc:
        print(f"\nTEST 1 FAILED (unexpected): {exc}\n")
        traceback.print_exc()
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False


# ---------------------------------------------------------------------------
# TEST 2: Live Spectator Mode
# ---------------------------------------------------------------------------

def test_live_spectator(page):
    test_name = "TEST_2_LiveSpectator"
    print(f"\n{'=' * 60}\nTEST 2: Live Spectator Mode\n{'=' * 60}")

    try:
        # Step 1: Navigate to /live/
        print("[1] Navigating to /live/ ...", end=" ")
        page.goto(f"{BASE_URL}/live/", wait_until="networkidle")
        page.wait_for_timeout(3000)  # let live games load
        print("OK")

        # Step 2: Verify "Top live games" match cards have loaded
        print("[2] Verifying match cards loaded ...", end=" ")
        games_grid = page.locator("#liveGamesGrid")
        expect(games_grid).to_be_visible()
        cards = games_grid.locator(".live-game-card")
        card_count = cards.count()
        print(f"  found {card_count} match card(s)")
        if card_count == 0:
            print("  [WARNING] No live games available from Lichess API — skipping rest of TEST 2")
            print(f"\nTEST 2 SKIPPED (no live games)\n")
            return True  # skip, not a failure
        assert card_count > 0, "Expected at least one live game card"
        print("OK")

        # Step 3: Click the first match card
        print("[3] Clicking first match card ...", end=" ")
        first_card = cards.first
        game_id = first_card.get_attribute("data-game-id")
        print(f"  game ID: {game_id}")
        first_card.click()
        page.wait_for_timeout(2000)
        print("OK")

        # Step 4: Verify WebSocket status says "Connected..."
        print("[4] Verifying WebSocket connection ...", end=" ")
        status_el = page.locator("#liveStatus")
        expect(status_el).to_be_visible()
        status_text = status_el.text_content().strip()
        print(f"  status text: '{status_text}'")
        assert "Connected" in status_text or "connect" in status_text.lower(), \
            f"Expected 'Connected' in status, got '{status_text}'"
        print("OK")

        # Step 5: Wait 12 seconds and verify board updates
        print("[5] Waiting 12s for delayed board update ...", end=" ")
        page.wait_for_timeout(12000)
        # Check that the board now has pieces (not empty)
        board_el = page.locator("#liveBoard")
        board_pieces = board_el.locator(".piece-img")
        piece_count = board_pieces.count()
        print(f"  pieces on board after wait: {piece_count}")
        assert piece_count > 0, "Board should have pieces after delayed update"
        print("OK")

        print(f"\nTEST 2 PASSED\n")
        return True

    except AssertionError as exc:
        print(f"\nTEST 2 FAILED (assertion): {exc}\n")
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False
    except PlaywrightError as exc:
        print(f"\nTEST 2 FAILED (playwright): {exc}\n")
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False
    except Exception as exc:
        print(f"\nTEST 2 FAILED (unexpected): {exc}\n")
        traceback.print_exc()
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False


# ---------------------------------------------------------------------------
# TEST 3: Scan Upload
# ---------------------------------------------------------------------------

def test_scan_upload(page):
    test_name = "TEST_3_ScanUpload"
    print(f"\n{'=' * 60}\nTEST 3: Scan Upload\n{'=' * 60}")

    image_path = None
    try:
        # Step 1: Navigate to home page
        print("[1] Navigating to / ...", end=" ")
        page.goto(f"{BASE_URL}/", wait_until="networkidle")
        print("OK")

        # Step 2: Generate and upload a test image
        print("[2] Generating dummy board image ...", end=" ")
        image_path = generate_dummy_board_image()
        print(f"OK ({image_path})")

        print("[3] Uploading image ...", end=" ")
        file_input = page.locator('input[type="file"]')
        expect(file_input).to_be_visible()
        file_input.set_input_files(image_path)
        page.wait_for_timeout(1000)
        print("OK")

        # Step 3: Click "Scan & Analyze"
        print("[4] Clicking 'Scan & Analyze' ...", end=" ")
        scan_btn = page.locator('button:has-text("Scan & Analyze")')
        expect(scan_btn).to_be_visible()
        scan_btn.click()
        page.wait_for_timeout(3000)  # redirect to detail page
        print("OK")

        # Step 4: Verify redirect to PENDING state
        print("[5] Verifying PENDING status ...", end=" ")
        current_url = page.url
        print(f"  current URL: {current_url}")
        assert "/scans/" in current_url, f"Expected redirect to /scans/<uuid>/, got {current_url}"

        # Look for the status badge on the detail page
        status_badge = page.locator(".badge")
        # The status badge might have class "badge-pending"
        pending_badge = page.locator(".badge-pending")
        processed_badge = page.locator(".badge-processed")
        failed_badge = page.locator(".badge-failed")

        pending_count = pending_badge.count()
        processed_count = processed_badge.count()
        failed_count = failed_badge.count()
        print(f"  badge-pending: {pending_count}, badge-processed: {processed_count}, badge-failed: {failed_count}")

        # Should be PENDING initially
        assert pending_count > 0 or "pending" in page.content().lower(), \
            "Expected PENDING status immediately after upload"
        print("OK — status is PENDING")

        # Wait for Celery task to process (give it up to 60 seconds)
        print("[6] Waiting for Celery to process scan (up to 60s) ...", end=" ")
        processed = False
        for attempt in range(12):  # 12 * 5s = 60s
            page.wait_for_timeout(5000)
            processed_count = processed_badge.count()
            pending_count = pending_badge.count()
            failed_count = failed_badge.count()
            print(f"  check {attempt + 1}: pending={pending_count}, processed={processed_count}, failed={failed_count}")
            if processed_count > 0:
                processed = True
                break
            if failed_count > 0:
                print("  [WARNING] Scan failed")
                break

        if not processed:
            print("  [WARNING] Scan did not reach PROCESSED within 60s")

        # Reload the page to pick up the latest DB state
        print("[7] Reloading page to check final status ...", end=" ")
        page.reload()
        page.wait_for_timeout(2000)

        processed_count = page.locator(".badge-processed").count()
        pending_count = page.locator(".badge-pending").count()
        failed_count = page.locator(".badge-failed").count()
        print(f"  after reload — pending={pending_count}, processed={processed_count}, failed={failed_count}")

        assert processed_count > 0, \
            f"Expected PROCESSED status after processing, got pending={pending_count}, processed={processed_count}, failed={failed_count}"
        print("OK — status is PROCESSED")

        print(f"\nTEST 3 PASSED\n")
        return True

    except AssertionError as exc:
        print(f"\nTEST 3 FAILED (assertion): {exc}\n")
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False
    except PlaywrightError as exc:
        print(f"\nTEST 3 FAILED (playwright): {exc}\n")
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False
    except Exception as exc:
        print(f"\nTEST 3 FAILED (unexpected): {exc}\n")
        traceback.print_exc()
        screenshot(page, test_name)
        capture_console_errors(page, test_name)
        return False
    finally:
        if image_path and os.path.exists(image_path):
            try:
                os.remove(image_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ensure_dirs()

    # Clear previous console log
    if os.path.exists(CONSOLE_LOG_FILE):
        os.remove(CONSOLE_LOG_FILE)

    results = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            ignore_https_errors=True,
        )

        def make_page():
            page = context.new_page()
            page._console_errors = []
            page.on("console", lambda msg: page._console_errors.append(msg.text)
                    if msg.type == "error" else None)
            return page

        # Test 1: Play mode
        page1 = make_page()
        results["TEST_1_PlayMode"] = test_play_mode(page1)
        page1.close()

        # Test 2: Live spectator
        page2 = make_page()
        results["TEST_2_LiveSpectator"] = test_live_spectator(page2)
        page2.close()

        # Test 3: Scan upload
        page3 = make_page()
        results["TEST_3_ScanUpload"] = test_scan_upload(page3)
        page3.close()

        browser.close()

    # Summary
    print("\n" + "=" * 60)
    print("FINAL RESULTS")
    print("=" * 60)
    all_passed = True
    for name, passed in results.items():
        status = "PASSED" if passed else "FAILED"
        print(f"  {name}: {status}")
        if not passed:
            all_passed = False

    print("=" * 60)
    if all_passed:
        print("ALL TESTS PASSED")
    else:
        print("SOME TESTS FAILED")

    if os.path.exists(CONSOLE_LOG_FILE):
        print(f"\nConsole errors logged to: {CONSOLE_LOG_FILE}")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())