from django.apps import AppConfig

class SchoolConfig(AppConfig):
    name = "school"

    def ready(self):
        from . import audit  # noqa: F401  connects the sign-in signals
