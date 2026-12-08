import json
import os
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import quote

import chess

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from . import views

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
RELAY_PAYLOAD = {
    "ok": True,
    "opening": {"name": "King's Pawn Game", "eco": "B00"},
    "moves": [
        {"san": "e5", "white": 510, "draws": 38, "black": 453},
        {"san": "c5", "white": 0, "draws": 0, "black": 0},
    ],
}


class PlayPageTests(TestCase):
    def test_game_over_modal_and_reset_controls_render(self):
        response = self.client.get(reverse("play"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="gameOverModal"')
        self.assertContains(response, 'id="playAgainBtn"')
        self.assertContains(response, 'id="quickReviewBtn"')
        self.assertContains(response, "New Game / Reset")
        self.assertContains(response, 'data-import-url="/scans/import-pgn/"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')


class EngineDifficultyTests(TestCase):
    def _fake_engine(self):
        engine = MagicMock()
        engine.__enter__.return_value = engine
        engine.__exit__.return_value = False
        engine.analyse.return_value = {
            "pv": [chess.Move.from_uci("e2e4")],
            "score": None,
        }
        return engine

    def _post(self, elo=None):
        body = {"fen": START_FEN}
        if elo is not None:
            body["elo"] = elo
        return self.client.post(
            reverse("engine_move_api"),
            data=json.dumps(body),
            content_type="application/json",
        )

    @patch.object(views, "_find_stockfish", return_value="/usr/games/stockfish")
    def test_selected_elo_sets_stockfish_skill_level(self, _find):
        for elo, expected_skill in views.ELO_SKILL_LEVELS.items():
            with self.subTest(elo=elo):
                engine = self._fake_engine()
                with patch.object(
                    views.chess.engine.SimpleEngine, "popen_uci", return_value=engine
                ) as popen:
                    response = self._post(elo)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["best_move"], "e2e4")
                popen.assert_called_once()
                engine.configure.assert_called_once_with({"Skill Level": expected_skill})

    @patch.object(views, "_find_stockfish", return_value="/usr/games/stockfish")
    def test_missing_elo_defaults_to_1600(self, _find):
        engine = self._fake_engine()
        with patch.object(
            views.chess.engine.SimpleEngine, "popen_uci", return_value=engine
        ):
            response = self._post()

        self.assertEqual(response.status_code, 200)
        engine.configure.assert_called_once_with(
            {"Skill Level": views.ELO_SKILL_LEVELS[views.DEFAULT_ELO]}
        )


class OpeningGuideApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def _post(self, fen=START_FEN):
        return self.client.post(
            reverse("opening_guide_api"),
            data=json.dumps({"fen": fen}),
            content_type="application/json",
        )

    def test_relay_payload_is_converted_and_cached(self):
        with patch.object(views, "_fetch_opening_json", return_value=RELAY_PAYLOAD) as fetch:
            response = self._post()
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["opening"], "King's Pawn Game")
            self.assertEqual(
                payload["top_moves"][0],
                {"san": "e5", "white_win": 50.9, "draw": 3.8, "black_win": 45.3},
            )
            self.assertEqual(
                payload["top_moves"][1],
                {"san": "c5", "white_win": 0, "draw": 0, "black_win": 0},
            )
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(fetch.call_args.args[1], "relay")

            cached = self._post()
            self.assertEqual(cached.json(), payload)
            self.assertEqual(fetch.call_count, 1)

    def test_returns_no_data_when_all_sources_fail(self):
        with patch.object(views, "_fetch_opening_json", return_value=None):
            response = self._post()
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"error": "No data"})

    def test_token_prefers_direct_and_falls_back_to_relay(self):
        with patch.dict(os.environ, {"LICHESS_EXPLORER_TOKEN": "secret"}):
            with patch.object(
                views,
                "_fetch_opening_json",
                side_effect=[None, RELAY_PAYLOAD],
            ) as fetch:
                response = self._post()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["opening"], "King's Pawn Game")
                self.assertEqual(
                    [call.args[1] for call in fetch.call_args_list],
                    ["direct", "relay"],
                )

    def test_moves_returned_when_opening_name_missing(self):
        payload = {
            "opening": None,
            "moves": [{"san": "Nf3", "white": 60, "draws": 10, "black": 30}],
        }
        with patch.object(views, "_fetch_opening_json", return_value=payload):
            response = self._post()
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertEqual(body["opening"], "")
            self.assertEqual(body["top_moves"][0]["san"], "Nf3")
            self.assertEqual(body["top_moves"][0]["white_win"], 60.0)

    def test_opening_as_string_is_parsed(self):
        payload = {
            "opening": "English Opening",
            "moves": [{"san": "e5", "white": 5, "draws": 1, "black": 4}],
        }
        with patch.object(views, "_fetch_opening_json", return_value=payload):
            response = self._post()
            self.assertEqual(response.json()["opening"], "English Opening")

    def test_masters_fallback_after_relay_failure(self):
        with patch.dict(os.environ, {"LICHESS_EXPLORER_TOKEN": ""}):
            with patch.object(
                views,
                "_fetch_opening_json",
                side_effect=[None, RELAY_PAYLOAD],
            ) as fetch:
                response = self._post()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["opening"], "King's Pawn Game")
                self.assertEqual(
                    [call.args[1] for call in fetch.call_args_list],
                    ["relay", "masters"],
                )

    def test_fetch_url_encodes_fen(self):
        mock_response = Mock(status_code=200)
        mock_response.json.return_value = RELAY_PAYLOAD
        with patch.object(views.requests, "get", return_value=mock_response) as mock_get:
            data = views._fetch_opening_json(START_FEN, "relay")
            self.assertEqual(data, RELAY_PAYLOAD)
            url = mock_get.call_args.args[0]
            self.assertIn(quote(START_FEN, safe=""), url)
            self.assertIn("%2F", url)
            self.assertNotIn(" ", url)

    def test_url_encoded_fen_in_post_is_accepted(self):
        with patch.object(views, "_fetch_opening_json", return_value=RELAY_PAYLOAD):
            response = self._post(fen=quote(START_FEN, safe=""))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["opening"], "King's Pawn Game")
