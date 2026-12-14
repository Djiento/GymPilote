import logging
import time
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from notifications.models import NotificationDelivery
from notifications.automation import delivery_quarantine_reason, schedule_due_automations
from notifications.services import process_notification_delivery, quarantine_delivery_locked


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Traite les notifications différées; --loop active le worker périodique."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Répète le traitement jusqu'à l'arrêt du processus.")
        parser.add_argument("--interval", type=float, default=30, help="Pause entre les passages, en secondes.")
        parser.add_argument("--batch-size", type=int, default=100, help="Nombre maximal de livraisons par passage.")
        parser.add_argument("--lease-seconds", type=int, default=120, help="Délai avant reprise d'une livraison bloquée en PROCESSING.")

    def handle(self, *args, **options):
        if options["interval"] <= 0 or options["batch_size"] <= 0 or options["lease_seconds"] <= 0:
            self.stderr.write(self.style.ERROR("interval, batch-size et lease-seconds doivent être strictement positifs."))
            return
        while True:
            count = self._process_batch(options["batch_size"], options["lease_seconds"])
            self.stdout.write(self.style.SUCCESS(f"{count} livraison(s) traitée(s)."))
            if not options["loop"]:
                return
            time.sleep(options["interval"])

    def _process_batch(self, batch_size, lease_seconds):
        scheduled = schedule_due_automations()
        now = timezone.now()
        stale_before = now - timedelta(seconds=lease_seconds)
        with transaction.atomic():
            stale = NotificationDelivery.objects.select_for_update(skip_locked=True).filter(
                status=NotificationDelivery.Status.PROCESSING,
                updated_at__lte=stale_before,
                quarantined_at__isnull=True,
            )
            for delivery in stale:
                quarantine_reason = delivery_quarantine_reason(delivery)
                if quarantine_reason:
                    quarantine_delivery_locked(delivery, quarantine_reason)
                    continue
                delivery.status = NotificationDelivery.Status.FAILED
                delivery.lease_token = None
                delivery.last_error = "Traitement interrompu; reprise automatique par le worker."
                delivery.next_attempt_at = (
                    now + timedelta(minutes=min(5 * delivery.attempts, 60))
                    if delivery.attempts < delivery.max_attempts
                    else None
                )
                delivery.save(update_fields=["status", "lease_token", "last_error", "next_attempt_at", "updated_at"])

        due = NotificationDelivery.objects.filter(
            status__in=[NotificationDelivery.Status.PENDING, NotificationDelivery.Status.FAILED],
            attempts__lt=models.F("max_attempts"),
            quarantined_at__isnull=True,
        ).filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=timezone.now()))
        delivery_ids = list(due.order_by("created_at").values_list("pk", flat=True)[:batch_size])
        for delivery_id in delivery_ids:
            try:
                process_notification_delivery(delivery_id)
            except Exception:
                logger.exception("Échec inattendu du traitement de la livraison %s", delivery_id)
        if scheduled:
            self.stdout.write(f"{scheduled} automatisation(s) ajoutée(s) à la file.")
        return len(delivery_ids)
