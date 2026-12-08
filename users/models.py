from django.contrib.auth.models import User
from django.db import models


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    lichess_username = models.CharField(max_length=50, blank=True)
    lichess_rating = models.IntegerField(null=True, blank=True)
    lichess_total_games = models.IntegerField(null=True, blank=True)
    lichess_wins = models.IntegerField(null=True, blank=True)
    lichess_losses = models.IntegerField(null=True, blank=True)
    lichess_draws = models.IntegerField(null=True, blank=True)
    # Legacy alias kept in sync with `lichess_total_games`.
    lichess_games_played = models.PositiveIntegerField(default=0)
    lichess_stats_updated_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Profile for {self.user.username}"

    @property
    def lichess_win_rate(self):
        """Return the overall Lichess win percentage, rounded to a whole number."""
        total = self.lichess_total_games or self.lichess_games_played
        if not total:
            return 0
        wins = self.lichess_wins or 0
        return round((wins / total) * 100)
