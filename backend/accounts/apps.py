from django.apps import AppConfig
from django.db.models.signals import post_migrate


def create_role_groups(sender, using, **_kwargs):
    if sender.label == "establishments":
        from .roles import ensure_role_groups

        ensure_role_groups(using=using)
    elif sender.label == "clients":
        from .roles import ensure_role_groups

        ensure_role_groups(using=using)
    elif sender.label == "subscriptions":
        from .roles import ensure_role_groups

        ensure_role_groups(using=using)
    elif sender.label == "finance":
        from .roles import ensure_role_groups

        ensure_role_groups(using=using)


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        post_migrate.connect(
            create_role_groups,
            dispatch_uid="accounts.create_role_groups",
            weak=False,
        )
