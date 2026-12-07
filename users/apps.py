from django.apps import AppConfig


class UsersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'users'

    def ready(self):
        # Register signal receivers (auto-create UserProfile on User creation).
        import users.signals  # noqa: F401
