from datetime import timedelta
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .automation import delivery_is_allowed
from .communications import send_configured_message
from .models import ExternalProvider, Notification, NotificationDelivery


def create_internal_notification(*, organization, recipient, title, message, category="OTHER", link="", object_type="", object_id=None, deduplication_key=""):
    if deduplication_key:
        existing = Notification.objects.select_for_update().filter(
            recipient=recipient,
            deduplication_key=deduplication_key,
        ).first()
        if existing:
            return existing
    try:
        with transaction.atomic():
            return Notification.objects.create(
                organization=organization,
                recipient=recipient,
                title=title,
                message=message,
                category=category,
                link=link,
                object_type=object_type,
                object_id=object_id,
                deduplication_key=deduplication_key,
            )
    except IntegrityError:
        # The unique database constraint resolves the race where no row existed
        # yet when two callers checked the same deduplication key.
        if deduplication_key:
            existing = Notification.objects.filter(
                recipient=recipient,
                deduplication_key=deduplication_key,
            ).first()
            if existing:
                return existing
        raise


def process_notification_delivery(delivery_id):
    # Claim the outbox row in a short transaction. Network I/O happens after
    # releasing the database lock so a slow provider cannot block other work.
    with transaction.atomic():
        delivery = NotificationDelivery.objects.select_for_update(of=("self",)).select_related(
            "provider",
            "template",
            "client",
            "establishment",
        ).get(pk=delivery_id)
        if delivery.status not in {NotificationDelivery.Status.PENDING, NotificationDelivery.Status.FAILED}:
            return delivery
        if delivery.next_attempt_at and delivery.next_attempt_at > timezone.now():
            return delivery
        if delivery.attempts >= delivery.max_attempts:
            delivery.status = NotificationDelivery.Status.FAILED
            delivery.save(update_fields=["status", "updated_at"])
            return delivery
        if not delivery_is_allowed(delivery):
            delivery.status = NotificationDelivery.Status.CANCELLED
            delivery.lease_token = None
            delivery.last_error = "La règle ou les préférences du client ne permettent plus cet envoi."
            delivery.save(update_fields=["status", "lease_token", "last_error", "updated_at"])
            return delivery
        lease_token = uuid.uuid4()
        delivery.status = NotificationDelivery.Status.PROCESSING
        delivery.attempts += 1
        delivery.lease_token = lease_token
        delivery.save(update_fields=["status", "attempts", "lease_token", "updated_at"])

    adapter = delivery.provider.adapter
    try:
        if (
            delivery.provider.organization_id != delivery.organization_id
            or delivery.template.organization_id != delivery.organization_id
            or delivery.provider.channel != delivery.channel
            or delivery.template.channel != delivery.channel
        ):
            raise RuntimeError(
                "La livraison ne correspond pas à l'organisation ou au canal du fournisseur."
            )
        if not delivery.provider.is_active:
            raise RuntimeError("Fournisseur désactivé.")
        if adapter in {"console", "local", "simulation"}:
            provider_reference = f"SIM-{delivery.pk.hex}"
        elif adapter == "twilio_sms" and delivery.channel == ExternalProvider.Channel.SMS:
            provider_reference = _send_twilio_sms(delivery)
        elif adapter == "whatsapp_cloud" and delivery.channel == ExternalProvider.Channel.WHATSAPP:
            provider_reference = _send_whatsapp_cloud(delivery)
        elif adapter == "smtp" and delivery.channel == ExternalProvider.Channel.EMAIL:
            provider_reference = _send_smtp_email(delivery)
        else:
            raise RuntimeError("Adaptateur externe non configuré ou canal incompatible.")
        status = NotificationDelivery.Status.ACCEPTED
        last_error = ""
    except Exception as exc:
        provider_reference = ""
        status = NotificationDelivery.Status.FAILED
        last_error = str(exc)[:500]

    with transaction.atomic():
        delivery = NotificationDelivery.objects.select_for_update().get(pk=delivery_id)
        # A concurrently cancelled delivery must remain cancelled.
        if (
            delivery.status != NotificationDelivery.Status.PROCESSING
            or delivery.lease_token != lease_token
        ):
            return delivery
        delivery.status = status
        delivery.provider_reference = provider_reference
        delivery.last_error = last_error
        delivery.accepted_at = timezone.now() if status == NotificationDelivery.Status.ACCEPTED else None
        delivery.lease_token = None
        delivery.next_attempt_at = (
            timezone.now() + timedelta(minutes=min(5 * delivery.attempts, 60))
            if status == NotificationDelivery.Status.FAILED and delivery.attempts < delivery.max_attempts
            else None
        )
        delivery.save(update_fields=["status", "provider_reference", "accepted_at", "last_error", "next_attempt_at", "lease_token", "updated_at"])
        return delivery


def _send_twilio_sms(delivery):
    body = str(delivery.payload.get("body") or delivery.template.body)
    return send_configured_message(
        delivery.provider,
        delivery.destination,
        body=body,
        allow_environment_fallback=True,
    )


def _send_whatsapp_cloud(delivery):
    locale = str(delivery.payload.get("language") or "fr")
    components = delivery.payload.get("components", [])
    return send_configured_message(
        delivery.provider,
        delivery.destination,
        template_name=delivery.payload.get("template_name") or delivery.template.code,
        language=locale,
        components=components,
        allow_environment_fallback=True,
    )


def _send_smtp_email(delivery):
    return send_configured_message(
        delivery.provider,
        delivery.destination,
        subject=str(delivery.payload.get("subject") or delivery.template.subject),
        body=str(delivery.payload.get("body") or delivery.template.body),
    )
