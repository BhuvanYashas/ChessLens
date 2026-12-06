from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from django.urls import reverse

from . import views

# Shape returned by https://lichess.org/api/tv/channels
CHANNELS_PAYLOAD = {
    "bullet": {
        "user": {"name": "Unknown_Master459", "id": "unknown_master459"},
        "rating": 3001,
        "gameId": "JewAwffs",
        "color": "black",
    },
    "blitz": {
        "user": {"name": "Crew12", "title": "FM", "id": "crew12"},
        "rating": 2700,
        "gameId": "IWWWQ84a",
        "color": "black",
    },
    "best": {
        "user": {"name": "AtalikS", "title": "GM", "id": "ataliks"},
        "rating": 2629,
        "gameId": "4vtGZjbO",
        "color": "white",
    },
}


def _mock_response(payload, status_code=200):
    response = Mock(status_code=status_code)
    response.json.return_value = payload
    return response


class MatchListApiTests(SimpleTestCase):
    def setUp(self):
        if views.requests is None:
            self.skipTest("requests is not installed")

    def test_url_reverses_to_live_games_path(self):
        self.assertEqual(reverse("match_list_api"), "/live/api/live-games/")

    @patch("live.views.requests.get")
    def test_returns_games_from_tv_channels(self, mock_get):
        mock_get.return_value = _mock_response(CHANNELS_PAYLOAD)

        response = self.client.get("/live/api/live-games/")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["count"], 3)
        self.assertEqual(len(data["games"]), 3)

        first = data["games"][0]
        self.assertEqual(first["game_id"], "JewAwffs")
        self.assertEqual(first["id"], "JewAwffs")
        self.assertEqual(first["player_name"], "Unknown_Master459")
        self.assertEqual(first["rating"], 3001)
        self.assertEqual(first["channel"], "bullet")
        self.assertEqual(first["color"], "black")
        self.assertEqual(first["black_name"], "Unknown_Master459")
        self.assertEqual(first["black_rating"], 3001)

        # The Lichess URL was fetched with requests.
        mock_get.assert_called_once()
        self.assertIn("api/tv/channels", mock_get.call_args.args[0])

    @patch("live.views.requests.get")
    def test_parses_nested_white_black_shape_and_limits_to_10(self, mock_get):
        payload = {
            f"ch{i}": {
                "game": {
                    "id": f"game{i:02d}",
                    "white": {"name": f"White{i}", "rating": 2000 + i},
                    "black": {"name": f"Black{i}", "rating": 1900 + i},
                }
            }
            for i in range(12)
        }
        mock_get.return_value = _mock_response(payload)

        response = self.client.get("/live/api/live-games/")

        self.assertEqual(response.status_code, 200)
        games = response.json()["games"]
        self.assertEqual(len(games), 10)
        self.assertEqual(games[0]["game_id"], "game00")
        self.assertEqual(games[0]["white_name"], "White0")
        self.assertEqual(games[0]["black_name"], "Black0")
        self.assertEqual(games[0]["white_rating"], 2000)
        self.assertEqual(games[0]["black_rating"], 1900)

    @patch("live.views.requests.get", side_effect=Exception("network down"))
    def test_upstream_failure_returns_502_with_empty_games(self, mock_get):
        response = self.client.get("/live/api/live-games/")

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["games"], [])
