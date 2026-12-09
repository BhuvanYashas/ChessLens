"""Regression tests: strict ScanResult output + mutual exclusion."""
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from scans.models import Scan
from scans.scan_result import ScanResult, scan_failure, scan_success
from scans.tasks import process_scan_task

VALID_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
ENGINE_ERROR = "Stockfish exploded"
VISION_ERROR = "The uploaded image could not be read. Please upload a valid PNG or JPG board photo."


def make_pending_scan():
    return Scan.objects.create(
        image="scans/dummy-board.png",
        side_to_move="w",
        status=Scan.Status.PENDING,
        fen="",
    )


class ScanResultContractTests(TestCase):
    def test_scan_result_shapes(self):
        ok = scan_success(VALID_FEN, {"eval_cp": 25}, stage="engine")
        self.assertEqual(ok.status, "success")
        self.assertEqual(ok.fen, VALID_FEN)
        self.assertIsNone(ok.error_message)

        bad = scan_failure("engine_failed", "engine", ENGINE_ERROR)
        self.assertEqual(bad.status, "engine_failed")
        self.assertIsNone(bad.fen)
        self.assertIsNone(bad.analysis)
        self.assertEqual(bad.error_message, ENGINE_ERROR)
        self.assertEqual(bad.stage, "engine")

    def test_detail_view_uses_sanitized_scan_for_failure_not_raw(self):
        scan = Scan.objects.create(
            image="scans/dummy-board.png",
            fen=VALID_FEN,                    # inconsistent DB state
            analysis={"eval_cp": 25},
            evaluation="+0.25",
            best_move="e4",
            error_message=VISION_ERROR,
            status=Scan.Status.FAILED,
            move_history="1. e4 e5",
            eval_history=[{"move": 1, "eval": 25, "label": "Best"}],
        )
        response = self.client.get(reverse("scan_detail", kwargs={"pk": scan.pk}))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode(errors="replace")

        self.assertIn(VISION_ERROR, content)
        self.assertNotIn(VALID_FEN, content)     # no FEN + error together
        self.assertNotIn("+0.25", content)
        self.assertNotIn("1. e4 e5", content)
        # DB itself is not mutated by rendering a sanitized copy.
        scan.refresh_from_db()
        self.assertEqual(scan.fen, VALID_FEN)


class MutualExclusionRegressionTests(TestCase):
    def render_detail(self, scan):
        return self.client.get(reverse("scan_detail", kwargs={"pk": scan.pk})).content.decode(errors="replace")

    def test_vision_success_then_engine_raises_renders_only_error_not_fen(self):
        scan = make_pending_scan()
        scan_result = {}

        with mock.patch("scans.tasks._validate_scan_image", return_value=None), \
             mock.patch("scans.tasks.parse_board", return_value=[]), \
             mock.patch("scans.tasks.grid_to_fen", return_value=VALID_FEN), \
             mock.patch("scans.tasks.analyze_fen", side_effect=RuntimeError(ENGINE_ERROR)) as analyze_mock:
            process_scan_task(scan.pk)
            analyze_mock.assert_called_once()
            scan_result = analyze_mock  # keep ref for clarity

        scan.refresh_from_db()
        self.assertEqual(scan.status, Scan.Status.FAILED)
        self.assertIn(ENGINE_ERROR, scan.error_message)

        content = self.render_detail(scan)
        self.assertIn(ENGINE_ERROR, content)
        self.assertNotIn(VALID_FEN, content)
        self.assertNotIn(scan.error_message + VALID_FEN, content)

    def test_reverse_vision_failed_valid_fen_does_not_render_valid_fen_plus_error(self):
        scan = make_pending_scan()
        scan.fen = VALID_FEN              # inconsistent: valid FEN + error in DB
        scan.save(update_fields=["fen"])

        with mock.patch("scans.tasks._validate_scan_image", side_effect=ValueError(VISION_ERROR)):
            process_scan_task(scan.pk)

        scan.refresh_from_db()
        self.assertEqual(scan.status, Scan.Status.FAILED)
        self.assertIn(VISION_ERROR, scan.error_message)
        # `ScanResult` failure would have fen=None; persisted legacy FEN is masked at view.

        content = self.render_detail(scan)
        self.assertIn(VISION_ERROR, content)
        self.assertNotIn(VALID_FEN, content)

    def test_success_valid_fen_renders_fen_and_not_error(self):
        scan = make_pending_scan()
        analysis = {
            "eval_cp": 25,
            "mate_in": None,
            "best_move_san": "e4",
            "best_move": "e2e4",
            "evaluation": "+0.25",
            "legal_moves": ["e2e4"],
            "turn": "w",
        }
        with mock.patch("scans.tasks._validate_scan_image", return_value=None), \
             mock.patch("scans.tasks.parse_board", return_value=[]), \
             mock.patch("scans.tasks.grid_to_fen", return_value=VALID_FEN), \
             mock.patch("scans.tasks.analyze_fen", return_value=analysis), \
             mock.patch("scans.tasks.fetch_opening_info", return_value={"opening_name": "", "eco_code": ""}):
            process_scan_task(scan.pk)

        scan.refresh_from_db()
        self.assertEqual(scan.status, Scan.Status.PROCESSED)
        scan_result = scan_success(scan.fen, scan.analysis, stage="database")
        self.assertIsNone(scan_result.error_message)

        content = self.render_detail(scan)
        self.assertIn(VALID_FEN, content)
        self.assertNotIn(ENGINE_ERROR, content)
        self.assertNotIn(VISION_ERROR, content)
        self.assertNotIn("Scan failed:", content)


class HealthAndSecurityHeadersTests(TestCase):
    def test_health_returns_200_json(self):
        for url in ("/health", "/health/"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "ok"})

    def test_csp_and_hsts_headers_present(self):
        response = self.client.get("/health")
        self.assertIn("Content-Security-Policy", response.headers)
        self.assertTrue(response.headers["Content-Security-Policy"].strip())
        self.assertIn("Strict-Transport-Security", response.headers)
        self.assertIn("max-age=", response.headers["Strict-Transport-Security"])
