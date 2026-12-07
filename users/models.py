from django.contrib.auth.models import User
from django.db import models


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    lichess_username = models.CharField(max_length=50, blank=True)
    lichess_rating = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"Profile for {self.user.username}"
