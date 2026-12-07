import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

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
        try:
            response = requests.get(
                LICHESS_USER_API_URL.format(username=username),
                headers={"Accept": "application/json"},
                timeout=LICHESS_REQUEST_TIMEOUT,
            )
        except requests.RequestException:
            return render(
                request,
                "users/profile.html",
                {
                    "user": request.user,
                    "profile": profile,
                    "error": "Could not reach Lichess. Please try again.",
                },
            )

        if response.status_code == 200:
            try:
                data = response.json()
            except ValueError:
                data = {}
            rating = _extract_rating(data)

            # Save username + fetched rating.
            profile.lichess_username = username
            profile.lichess_rating = rating
            profile.save()

            messages.success(
                request,
                f"Linked Lichess account '{username}'"
                + (f" (rating {rating})." if rating is not None else "."),
            )
            return redirect("profile")

        if response.status_code == 404:
            return render(
                request,
                "users/profile.html",
                {
                    "user": request.user,
                    "profile": profile,
                    "error": "Lichess user not found.",
                },
            )

        # Other non-200 statuses.
        return render(
            request,
            "users/profile.html",
            {
                "user": request.user,
                "profile": profile,
                "error": f"Lichess API error (HTTP {response.status_code}).",
            },
        )

    return render(
        request,
        "users/profile.html",
        {"user": request.user, "profile": profile},
    )
