from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_permission_registry(sender, **kwargs):
    from apps.rbac.services import sync_permission_registry

    sync_permission_registry()


class RbacConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.rbac"
    label = "rbac"

    def ready(self):
        post_migrate.connect(_sync_permission_registry, sender=self)
