from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .models import Scan
from .tasks import _review_move_history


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
