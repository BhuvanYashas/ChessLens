import json
import sys
import traceback

from playwright.sync_api import sync_playwright


URL = "http://localhost:8000/live/"
GAME_ID = "abcd1234"
SCREENSHOT_PATH = "live_ui_test.png"


def main() -> int:
    console_errors = []
    page_errors = []
    console_messages = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1400, "height": 1000})
        page = context.new_page()

        def on_console(msg):
            entry = f"[{msg.type}]{msg.text}"
            console_messages.append(entry)
            if msg.type in ("error", "warning"):
                console_errors.append(entry)

        def on_page_error(err):
            page_errors.append(str(err))

        page.on("console", on_console)
        page.on("pageerror", on_page_error)

        try:
            print(f"Navigating to {URL} ...")
            response = page.goto(URL, wait_until="networkidle", timeout=30000)
            print(f"Navigation status: {response.status if response else 'no response'}")

            # Basic page checks
            title = page.title()
            print(f"Page title: {title}")

            input_locator = page.locator("#gameIdInput")
            button_locator = page.locator("#watchLiveBtn")
            status_locator = page.locator("#liveStatus")

            print(f"Input visible: {input_locator.is_visible()}")
            print(f"Watch Live button visible: {button_locator.is_visible()}")
            print(f"Initial status: {status_locator.inner_text().strip()}")

            # Enter game ID and click Watch Live
            input_locator.fill(GAME_ID)
            button_locator.click()
            print(f"Clicked Watch Live with game ID: {GAME_ID}")

            # Wait for 12 seconds (10s anti-cheat delay + connection time)
            print("Waiting 12 seconds for connection/stream...")
            page.wait_for_timeout(12000)

            # Gather DOM state
            status_text = status_locator.inner_text().strip()
            status_classes = status_locator.get_attribute("class") or ""
            eval_text = page.locator("#liveEval").inner_text().strip()
            best_move_text = page.locator("#liveBestMove").inner_text().strip()
            turn_text = page.locator("#liveTurn").inner_text().strip()
            fen_text = page.locator("#liveFen").inner_text().strip()
            game_text = page.locator("#liveGameId").inner_text().strip()
            eval_label = page.locator("#liveEvalLabel").inner_text().strip()
            white_pct = page.locator("#evalBarTrack").get_attribute("style") or ""
            board_squares = page.locator("#liveBoard .sq").count()
            board_imgs = page.locator("#liveBoard img.piece-img").count()

            has_error = "is-error" in status_classes
            has_live = "is-live" in status_classes
            ws_connected = (not has_error) and (
                has_live
                or "connected" in status_text.lower()
                or "waiting" in status_text.lower()
            )

            print("\n--- DOM STATE ---")
            print(f"Status text: {status_text}")
            print(f"Status classes: {status_classes}")
            print(f"Has error class: {has_error}")
            print(f"Has live/connected status: {ws_connected}")
            print(f"Game ID: {game_text}")
            print(f"Eval: {eval_text}")
            print(f"Best move: {best_move_text}")
            print(f"Turn: {turn_text}")
            print(f"Eval label: {eval_label}")
            print(f"Eval bar style: {white_pct}")
            print(f"FEN: {fen_text}")
            print(f"Board squares rendered: {board_squares}")
            print(f"Board piece images: {board_imgs}")

            # Screenshot
            page.screenshot(path=SCREENSHOT_PATH, full_page=True)
            print(f"\nScreenshot saved: {SCREENSHOT_PATH}")

            # Console output
            print("\n--- BROWSER CONSOLE ERRORS/WARNINGS ---")
            if console_errors:
                for e in console_errors:
                    print(e)
            else:
                print("(none)")

            print("\n--- PAGE ERRORS ---")
            if page_errors:
                for e in page_errors:
                    print(e)
            else:
                print("(none)")

            print("\n--- ALL CONSOLE MESSAGES ---")
            if console_messages:
                for m in console_messages:
                    print(m)
            else:
                print("(none)")

            # Summary
            print("\n--- RESULT ---")
            js_ok = len(page_errors) == 0 and not any("[error]" in e.lower() for e in console_errors)
            print(f"JS/page errors: {'NONE' if js_ok else 'FOUND'}")
            print(f"WebSocket/UI connection status: {'OK' if ws_connected else 'FAILED/ERROR'}")
            if ws_connected and js_ok:
                print("OVERALL: PASS (UI loaded, WS connected, no JS errors)")
                return 0
            if ws_connected and not js_ok:
                print("OVERALL: PARTIAL (WS connected but console errors present)")
                return 2
            print("OVERALL: FAIL")
            return 1

        except Exception:
            traceback.print_exc()
            try:
                page.screenshot(path=SCREENSHOT_PATH, full_page=True)
                print(f"Screenshot saved (after error): {SCREENSHOT_PATH}")
            except Exception:
                pass
            return 3
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
