import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import UserProfile

LICHESS_USER_API_URL = "https://lichess.org/api/user/{username}"
LICHESS_REQUEST_TIMEOUT = 10

# Preferred rating order; fall back to the next available perf.
_RATING_MODES = ("blitz", "bullet", "rapid")


def _extract_rating(lichess_data: dict):
    """Pull a rating from `perfs`: prefer `blitz`, then `bullet`, then `rapid`."""
    perfs = lichess_data.get("perfs") or {}
    for mode in _RATING_MODES:
        rating = (perfs.get(mode) or {}).get("rating")
        if rating is not None:
            return rating
    return None


def _extract_stats(lichess_data: dict):
    """Extract overall game counts from the Lichess user payload."""
    count = lichess_data.get("count") or {}

    def _non_negative_int(value):
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return 0

    wins = _non_negative_int(count.get("win"))
    losses = _non_negative_int(count.get("loss"))
    draws = _non_negative_int(count.get("draw"))
    games = _non_negative_int(count.get("all"))

    # Older/partial payloads may omit `all`; fall back to the result counts.
    if not games:
        games = wins + losses + draws

    return {
        "games_played": games,
        "wins": wins,
        "losses": losses,
        "draws": draws,
    }


def _apply_lichess_data(profile, lichess_data):
    """Copy rating and overall results from a Lichess payload onto a profile."""
    stats = _extract_stats(lichess_data)
    profile.lichess_rating = _extract_rating(lichess_data)
    profile.lichess_total_games = stats["games_played"]
    profile.lichess_games_played = stats["games_played"]   # legacy alias
    profile.lichess_wins = stats["wins"]
    profile.lichess_losses = stats["losses"]
    profile.lichess_draws = stats["draws"]
    profile.lichess_stats_updated_at = timezone.now()


def _fetch_lichess_user(username):
    """Return (payload, status); payload is None when the request failed."""
    try:
        response = requests.get(
            LICHESS_USER_API_URL.format(username=username),
            headers={"Accept": "application/json"},
            timeout=LICHESS_REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        return None, None

    if response.status_code != 200:
        return None, response.status_code

    try:
        data = response.json()
    except ValueError:
        data = {}
    return data, 200


@login_required
def profile_view(request):
    """Render the profile page and handle Lichess account linking."""
    # Fetch or safely create the current user's profile.
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        username = (request.POST.get("lichess_username") or "").strip()

        if not username:
            return render(
                request,
                "users/profile.html",
                {
                    "user": request.user,
                    "profile": profile,
                    "error": "Please enter a Lichess username.",
                },
            )

        # Ping the Lichess user API.
        data, status = _fetch_lichess_user(username)

        if data is None:
            if status is None:
                error = "Could not reach Lichess. Please try again."
            elif status == 404:
                error = "Lichess user not found."
            else:
                error = f"Lichess API error (HTTP {status})."
            return render(
                request,
                "users/profile.html",
                {
                    "user": request.user,
                    "profile": profile,
                    "error": error,
                },
            )

        # Save username + fetched rating and overall results.
        profile.lichess_username = username
        _apply_lichess_data(profile, data)
        profile.save()

        rating = profile.lichess_rating
        messages.success(
            request,
            f"Linked Lichess account '{username}'"
            + (f" (rating {rating})." if rating is not None else "."),
        )
        return redirect("profile")

    # Existing linked profiles created before stats were stored get a one-time
    # backfill. Failures are silent so the profile page still renders.
    if (
        profile.lichess_username
        and profile.lichess_stats_updated_at is None
        and not (profile.lichess_total_games or profile.lichess_games_played)
    ):
        data, _ = _fetch_lichess_user(profile.lichess_username)
        if data is not None:
            _apply_lichess_data(profile, data)
            profile.save(
                update_fields=[
                    "lichess_rating",
                    "lichess_total_games",
                    "lichess_games_played",
                    "lichess_wins",
                    "lichess_losses",
                    "lichess_draws",
                    "lichess_stats_updated_at",
                ]
            )

    return render(
        request,
        "users/profile.html",
        {"user": request.user, "profile": profile},
    )
