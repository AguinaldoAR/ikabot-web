from django.apps import AppConfig


class ProxyAppConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.proxy"
    verbose_name = "Proxy"

    def ready(self):
        from .ownership import connect

        connect()                                # N-298: each proxy's history keeps itself
