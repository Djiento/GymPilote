from django.core.management.base import BaseCommand

from subscriptions.services import sync_subscription_statuses


class Command(BaseCommand):
    help = "Active les abonnements programmés et marque ceux arrivés à expiration."

    def handle(self, *args, **options):
        updated = sync_subscription_statuses()
        self.stdout.write(
            self.style.SUCCESS(
                f"{updated} souscription(s) mise(s) à jour."
            )
        )
