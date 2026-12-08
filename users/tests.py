from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import UserProfile
from .views import _extract_stats


class LichessStatsParsingTests(SimpleTestCase):
    def test_extract_stats_reads_overall_counts(self):
        stats = _extract_stats(
            {
                "count": {
                    "all": 100,
                    "win": 52,
                    "loss": 40,
                    "draw": 8,
                }
            }
        )

        self.assertEqual(
            stats,
            {"games_played": 100, "wins": 52, "losses": 40, "draws": 8},
        )

    def test_extract_stats_falls_back_to_result_sum(self):
        stats = _extract_stats({"count": {"win": 5, "loss": 3, "draw": 2}})

        self.assertEqual(stats["games_played"], 10)

    def test_win_rate_is_zero_without_games(self):
        profile = UserProfile()

        self.assertEqual(profile.lichess_win_rate, 0)


class ProfilePerformanceUiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="profile-user",
            email="profile@example.com",
            password="test-password",
        )
        self.client.force_login(self.user)

    def test_renders_performance_card_with_stats_and_win_rate(self):
        profile = UserProfile.objects.get(user=self.user)
        profile.lichess_username = "WildDracula"
        profile.lichess_rating = 1500
        profile.lichess_games_played = 10460
        profile.lichess_wins = 5439
        profile.lichess_losses = 2409
        profile.lichess_draws = 834
        profile.lichess_stats_updated_at = timezone.now()
        profile.save()

        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lichess Performance")
        self.assertContains(response, "Games Played")
        self.assertContains(response, "Wins")
        self.assertContains(response, "Losses")
        self.assertContains(response, "Draws")
        self.assertContains(response, "10,460")
        self.assertContains(response, "5,439")
        self.assertContains(response, "52%")
        self.assertContains(response, 'class="performance-stat"', count=4)
        self.assertContains(response, 'aria-valuenow="52"')
        self.assertContains(response, "performance-bar-fill")

    def test_unlinked_profile_shows_performance_prompt(self):
        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lichess Performance")
        self.assertContains(response, "Link your Lichess account above")
        self.assertNotContains(response, "performance-stat")


class LichessLinkingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="link-user",
            password="test-password",
        )
        self.client.force_login(self.user)

    @mock.patch("users.views.requests.get")
    def test_linking_saves_rating_and_stats(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "perfs": {"blitz": {"rating": 2100}},
            "count": {"all": 100, "win": 52, "loss": 40, "draw": 8},
        }

        response = self.client.post(
            reverse("profile"),
            {"lichess_username": "test-lichess-user"},
        )

        self.assertRedirects(response, reverse("profile"))
        profile = UserProfile.objects.get(user=self.user)
        self.assertEqual(profile.lichess_username, "test-lichess-user")
        self.assertEqual(profile.lichess_rating, 2100)
        self.assertEqual(profile.lichess_games_played, 100)
        self.assertEqual(profile.lichess_wins, 52)
        self.assertEqual(profile.lichess_losses, 40)
        self.assertEqual(profile.lichess_draws, 8)
        self.assertEqual(profile.lichess_win_rate, 52)
        self.assertIsNotNone(profile.lichess_stats_updated_at)

    @mock.patch("users.views.requests.get")
    def test_existing_linked_profile_backfills_missing_stats(self, mock_get):
        profile = UserProfile.objects.get(user=self.user)
        profile.lichess_username = "old-link"
        profile.save()
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "perfs": {"blitz": {"rating": 1800}},
            "count": {"all": 20, "win": 9, "loss": 8, "draw": 3},
        }

        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, 200)
        profile.refresh_from_db()
        self.assertEqual(profile.lichess_rating, 1800)
        self.assertEqual(profile.lichess_games_played, 20)
        self.assertEqual(profile.lichess_wins, 9)
        self.assertIsNotNone(profile.lichess_stats_updated_at)
