import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .models import Scan
from .tasks import _review_move_history, process_scan_task


class HomePgnImportUiTests(TestCase):
    def test_home_renders_hidden_pgn_import_form(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="imageUploadTab"')
        self.assertContains(response, "Upload Image")
        self.assertContains(response, 'id="pgnUploadTab"')
        self.assertContains(response, 'aria-controls="pgnUploadPanel"')
        self.assertContains(response, "Upload PGN File")
        self.assertContains(response, 'id="pgnUploadPanel"')
        self.assertContains(response, 'id="pgnImportForm"')
        self.assertContains(response, 'method="post"')
        self.assertContains(response, 'action="/scans/import-pgn/"')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="pgn_file"')
        self.assertContains(response, 'accept=".pgn"')
        self.assertContains(response, "Analyze PGN")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')


class ProcessScanInvalidImageTests(TestCase):
    def test_invalid_image_marks_scan_failed(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                upload = SimpleUploadedFile(
                    "game.pgn",
                    b'[Event "Accidental upload"]\n\n1. e4 e5\n',
                    content_type="application/x-chess-pgn",
                )
                scan = Scan.objects.create(
                    image=upload,
                    side_to_move="w",
                    status=Scan.Status.PENDING,
                )

                with self.assertLogs("scans.tasks", level="ERROR"):
                    result = process_scan_task(scan.pk)

                scan.refresh_from_db()

        self.assertEqual(result["status"], Scan.Status.FAILED)
        self.assertEqual(scan.status, Scan.Status.FAILED)
        self.assertIn("not a valid image", scan.error_message)
        self.assertEqual(
            scan.fen,
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        )


class ScanDetailManualSetupTests(TestCase):
    BANNER_TEXT = (
        "We couldn't automatically detect the pieces on this board. "
        "Please use the manual editor below to set up the position."
    )

    def _make_scan(self, fen):
        return Scan.objects.create(
            image="",
            fen=fen,
            status=Scan.Status.PROCESSED,
        )

    def test_missing_fen_shows_manual_setup_banner(self):
        scan = self._make_scan("")
        response = self.client.get(reverse("detail", args=[scan.uuid]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["needs_manual_setup"])
        self.assertContains(response, self.BANNER_TEXT)
        self.assertContains(response, 'class="fen-box is-empty"')

    def test_all_empty_square_fen_shows_manual_setup_banner(self):
        scan = self._make_scan("8/8/8/8/8/8/8/8 w - - 0 1")
        response = self.client.get(reverse("detail", args=[scan.uuid]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["needs_manual_setup"])
        self.assertContains(response, self.BANNER_TEXT)

    def test_detected_pieces_hide_manual_setup_banner(self):
        scan = self._make_scan("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
        response = self.client.get(reverse("detail", args=[scan.uuid]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["needs_manual_setup"])
        self.assertNotContains(response, self.BANNER_TEXT)


class PgnImportTests(TestCase):
    @mock.patch("scans.views.process_pgn_review_task.delay")
    def test_pgn_file_import_creates_scan_and_redirects(self, delay):
        pgn = (
            '[Event "ChessLens Quick Review"]\n'
            '[Result "0-1"]\n'
            "\n"
            "1. f3 e5 2. g4 Qh4# 0-1\n"
        )
        upload = SimpleUploadedFile(
            "review.pgn",
            pgn.encode("utf-8"),
            content_type="text/plain",
        )

        response = self.client.post(reverse("import_pgn"), {"pgn_file": upload})

        self.assertEqual(response.status_code, 302)
        scan = Scan.objects.latest("created_at")
        self.assertEqual(scan.status, Scan.Status.PENDING)
        self.assertEqual(scan.side_to_move, "w")
        self.assertEqual(scan.move_history, "1. f3 e5 2. g4 Qh4#")
        self.assertEqual(
            scan.fen,
            "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
        )
        self.assertTrue(response.url.endswith(f"/scans/{scan.uuid}/"))
        delay.assert_called_once_with(scan.pk)


class ReviewMoveHistoryTests(SimpleTestCase):
    @mock.patch("scans.tasks.analyze_fen")
    def test_classifies_loss_from_movers_perspective(self, analyze_fen):
        # Scores are side-to-move POV after each ply. Black is to move
        # after the first and third plies, so those scores are negated
        # when checking the mover's loss.
        analyze_fen.side_effect = [
            {"eval_cp": -20},   # after 1. e4 (Black POV)
            {"eval_cp": 0},     # after 1... e5 (White POV)
            {"eval_cp": 150},   # after 2. Nf3 (Black POV) — White lost 150 cp
            {"eval_cp": 500},   # after 2... Nc6 (White POV) — Black lost 650 cp
        ]

        history = _review_move_history("1. e4 e5 2. Nf3 Nc6", depth=1)

        self.assertEqual([item["move"] for item in history], [1, 2, 3, 4])
        self.assertEqual([item["turn"] for item in history], ["b", "w", "b", "w"])
        self.assertEqual(
            [item["label"] for item in history],
            ["Best", "Best", "Inaccuracy", "Blunder"],
        )

    def test_empty_move_history_returns_empty_list(self):
        self.assertEqual(_review_move_history(""), [])
