"""Views for Live Spectator mode.

`match_list_api` proxies the current top live games from the Lichess TV
API (``GET https://lichess.org/api/tv/channels``) as JSON for the
spectator page. The channels endpoint returns one featured game per
channel, e.g.::

    {
      "bullet": {
        "user": {"name": "Unknown_Master459", "id": "unknown_master459"},
        "rating": 3001,
        "gameId": "JewAwffs",
        "color": "black"
      },
      ...
    }

The parser below also accepts nested/list variants of that payload
(``{"game": {"id": ..., "white": {...}, "black": {...}}}`` entries or a
plain list of games) so both players are surfaced when the upstream
payload provides them.
"""
import json
import logging
import urllib.request

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

try:
    import requests
except ImportError:  # pragma: no cover - `requests` is in requirements.txt
    requests = None

logger = logging.getLogger(__name__)

LICHESS_TV_CHANNELS_URL = "https://lichess.org/api/tv/channels"

# Return at most this many live games by default ("top 5-10").
DEFAULT_LIMIT = 10
MAX_LIMIT = 10
REQUEST_TIMEOUT_SECONDS = 10


def spectator(request):
    """Render the live Lichess spectator page."""
    return render(request, "live/spectator.html")


@require_GET
def match_list_api(request):
    """Return the top live Lichess games as JSON.

    Fetches ``LICHESS_TV_CHANNELS_URL`` with ``requests`` (falling back
    to the stdlib HTTP client if ``requests`` is unavailable), extracts
    each game's ID, player name(s) and rating(s), and returns up to
    ``limit`` (default 10, max 10) distinct games::

        {"games": [{"game_id": ..., "id": ..., "channel": ...,
                    "player_name": ..., "rating": ...,
                    "white_name": ..., "black_name": ...,
                    "white_rating": ..., "black_rating": ...,
                    "white": {...} | None, "black": {...} | None}, ...],
         "count": <int>}

    Upstream failures return ``502`` with an empty ``games`` list rather
    than raising, so the spectator page can show a graceful error.
    """
    limit = _parse_limit(request.GET.get("limit"))
    try:
        payload = _fetch_tv_channels()
    except Exception:
        logger.exception("Failed to fetch live games from Lichess TV API")
        return JsonResponse(
            {
                "error": "Failed to fetch live games from Lichess.",
                "games": [],
                "count": 0,
            },
            status=502,
        )

    games = _extract_live_games(payload, limit=limit)
    return JsonResponse({"games": games, "count": len(games)})


def _parse_limit(raw):
    """Parse/clamp the optional ``?limit=`` param to 1..MAX_LIMIT."""
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, min(limit, MAX_LIMIT))


def _fetch_tv_channels():
    """GET the Lichess TV channels payload and return decoded JSON."""
    headers = {
        "Accept": "application/json",
        "User-Agent": "ChessLens-LiveSpectator/1.0",
    }
    if requests is not None:
        response = requests.get(
            LICHESS_TV_CHANNELS_URL,
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        # Only trust an int status code; test doubles may not set one.
        status = getattr(response, "status_code", None)
        if isinstance(status, int) and not 200 <= status < 300:
            raise RuntimeError(f"Lichess TV API returned HTTP {status}")
        return response.json()

    # Fallback (no `requests` installed): stdlib HTTP client.
    req = urllib.request.Request(LICHESS_TV_CHANNELS_URL, headers=headers)
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode("utf-8"))


def _extract_live_games(payload, limit=DEFAULT_LIMIT):
    """Normalise a Lichess TV payload into up to ``limit`` game dicts."""
    games = []
    seen_ids = set()
    for channel, entry in _iter_entries(payload):
        game = _normalize_game(entry, channel=channel)
        if not game:
            continue
        game_id = game["game_id"]
        if game_id in seen_ids:
            continue
        seen_ids.add(game_id)
        games.append(game)
        if len(games) >= limit:
            break
    return games


def _iter_entries(payload):
    """Yield ``(channel, entry_dict)`` pairs from any supported shape."""
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                yield None, item
        return

    if not isinstance(payload, dict):
        return

    # Wrapped payloads: {"games": [...]} / {"channels": {...}} / etc.
    for key in ("games", "matches", "live_games", "liveGames", "topGames", "channels", "data", "results"):
        if key in payload:
            yield from _iter_entries(payload[key])
            return

    # A single game object.
    if any(key in payload for key in ("game", "gameId", "game_id", "white", "black", "players")) or (
        "id" in payload and ("user" in payload or "rating" in payload or "color" in payload)
    ):
        yield payload.get("channel"), payload
        return

    # Mapping of channel name -> featured game (the real API shape).
    for channel, entry in payload.items():
        if isinstance(entry, dict):
            yield channel, entry
        elif isinstance(entry, list):
            for item in entry:
                if isinstance(item, dict):
                    yield channel, item


def _player_info(raw):
    """Normalise a player object to ``{name, rating, id, title}``."""
    if isinstance(raw, str):
        return {"name": raw, "rating": None, "id": None, "title": None}
    if not isinstance(raw, dict):
        return None

    user = raw.get("user") if isinstance(raw.get("user"), dict) else {}
    name = (
        raw.get("name")
        or user.get("name")
        or raw.get("player_name")
        or raw.get("username")
        or user.get("id")
        or raw.get("id")
    )
    rating = raw.get("rating")
    if rating is None:
        rating = raw.get("elo", user.get("rating"))
    return {
        "name": name,
        "rating": rating,
        "id": user.get("id") or raw.get("id") or raw.get("user_id"),
        "title": user.get("title") or raw.get("title"),
    }


def _normalize_game(entry, channel=None):
    """Extract game ID, player names and ratings from one entry."""
    if not isinstance(entry, dict):
        return None

    game = entry.get("game") if isinstance(entry.get("game"), dict) else {}

    game_id = (
        entry.get("gameId")
        or entry.get("game_id")
        or entry.get("id")
        or game.get("gameId")
        or game.get("game_id")
        or game.get("id")
    )
    if not game_id:
        return None
    game_id = str(game_id)

    # --- White / black players (when the payload provides both) ---
    players = {}
    for source in (entry, game):
        raw_players = source.get("players")
        if isinstance(raw_players, dict):
            players.update(raw_players)
        elif isinstance(raw_players, list):
            for raw_player in raw_players:
                if isinstance(raw_player, dict) and raw_player.get("color") in ("white", "black"):
                    players[raw_player["color"]] = raw_player

    white = _player_info(
        players.get("white")
        or entry.get("white")
        or game.get("white")
        or entry.get("white_player")
    )
    black = _player_info(
        players.get("black")
        or entry.get("black")
        or game.get("black")
        or entry.get("black_player")
    )
    # Flat mocked/serialised fields, e.g. {"white_name": ..., "white_rating": ...}.
    if white is None and entry.get("white_name"):
        white = {"name": entry["white_name"], "rating": entry.get("white_rating"), "id": None, "title": None}
    if black is None and entry.get("black_name"):
        black = {"name": entry["black_name"], "rating": entry.get("black_rating"), "id": None, "title": None}
    if white is not None and white["rating"] is None and entry.get("white_rating") is not None:
        white = {**white, "rating": entry["white_rating"]}
    if black is not None and black["rating"] is None and entry.get("black_rating") is not None:
        black = {**black, "rating": entry["black_rating"]}

    # --- Featured player (the real /api/tv/channels shape) ---
    featured_raw = entry.get("user") or entry.get("player") or game.get("user")
    featured = _player_info(featured_raw)
    color = entry.get("color") or game.get("color")
    color = color.lower() if isinstance(color, str) else None

    entry_rating = entry.get("rating")
    if featured is not None:
        if featured["rating"] is None:
            featured = {**featured, "rating": entry_rating}
        # Slot the featured player into white/black according to `color`.
        if color == "white" and white is None:
            white = featured
        elif color == "black" and black is None:
            black = featured

    player_name = None
    rating = None
    if featured is not None:
        player_name, rating = featured["name"], featured["rating"]
    if player_name is None:
        player_name = entry.get("player_name")
    if rating is None:
        rating = entry_rating
    if player_name is None and white is not None:
        player_name = white["name"]
    if player_name is None and black is not None:
        player_name = black["name"]
    if player_name is None:
        player_name = entry.get("name")
    if rating is None and white is not None:
        rating = white["rating"]
    if rating is None and black is not None:
        rating = black["rating"]

    return {
        "game_id": game_id,
        "id": game_id,
        # Alias matching the upstream Lichess field name.
        "gameId": game_id,
        "channel": entry.get("channel") or game.get("channel") or entry.get("speed") or channel,
        "color": color,
        "player_name": player_name,
        # Alias matching the upstream Lichess field name.
        "name": player_name,
        "rating": rating,
        "white_name": white["name"] if white else None,
        "black_name": black["name"] if black else None,
        "white_rating": white["rating"] if white else None,
        "black_rating": black["rating"] if black else None,
        "white": white,
        "black": black,
        "players": {"white": white, "black": black},
    }
