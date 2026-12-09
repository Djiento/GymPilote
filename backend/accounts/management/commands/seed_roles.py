from django.core.management.base import BaseCommand

from accounts.roles import ensure_role_groups


class Command(BaseCommand):
    help = "Crée les rôles de base de GymPilote et leurs permissions."

    def handle(self, *args, **options):
        for role_code, group in ensure_role_groups(update_existing=True).items():
            self.stdout.write(
                self.style.SUCCESS(
                    f"Rôle '{role_code}' configuré : "
                    f"{group.permissions.count()} permissions."
                )
            )
