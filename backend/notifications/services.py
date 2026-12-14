from datetime import timedelta
import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone

from .automation import delivery_is_allowed, delivery_quarantine_reason
from .communications import send_configured_message
from .models import (
    ExternalProvider,
    Notification,
    NotificationDelivery,
    NotificationEventType,
)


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


def quarantine_delivery_locked(delivery, reason):
    delivery.quarantined_at = timezone.now()
    delivery.quarantine_reason = reason
    delivery.lease_token = None
    delivery.save(
        update_fields=[
            "quarantined_at",
            "quarantine_reason",
            "lease_token",
            "updated_at",
        ]
    )


def _send_delivery(delivery):
    adapter = delivery.provider.adapter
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
        return f"SIM-{delivery.pk.hex}"
    if adapter == "twilio_sms" and delivery.channel == ExternalProvider.Channel.SMS:
        return _send_twilio_sms(delivery)
    if adapter == "whatsapp_cloud" and delivery.channel == ExternalProvider.Channel.WHATSAPP:
        return _send_whatsapp_cloud(delivery)
    if adapter == "smtp" and delivery.channel == ExternalProvider.Channel.EMAIL:
        return _send_smtp_email(delivery)
    raise RuntimeError("Adaptateur externe non configuré ou canal incompatible.")


def _process_booking_reminder_delivery(delivery_id):
    from training.models import SessionRegistration, TrainingSession

    reference = NotificationDelivery.objects.filter(pk=delivery_id).values(
        "booking_registration_id",
    ).get()
    registration_id = reference["booking_registration_id"]
    if not registration_id:
        with transaction.atomic():
            delivery = NotificationDelivery.objects.select_for_update(of=("self",)).get(
                pk=delivery_id
            )
            if delivery.status not in {
                NotificationDelivery.Status.PENDING,
                NotificationDelivery.Status.FAILED,
                NotificationDelivery.Status.PROCESSING,
            }:
                return delivery
            reason = delivery_quarantine_reason(delivery)
            if reason and not delivery.quarantined_at:
                quarantine_delivery_locked(delivery, reason)
            return delivery

    session_id = SessionRegistration.objects.filter(pk=registration_id).values_list(
        "session_id",
        flat=True,
    ).first()
    if not session_id:
        with transaction.atomic():
            delivery = NotificationDelivery.objects.select_for_update(of=("self",)).get(
                pk=delivery_id
            )
            if (
                delivery.status in {
                    NotificationDelivery.Status.PENDING,
                    NotificationDelivery.Status.FAILED,
                    NotificationDelivery.Status.PROCESSING,
                }
                and not delivery.quarantined_at
            ):
                quarantine_delivery_locked(
                    delivery,
                    "La séance liée au rappel n'existe plus.",
                )
            return delivery

    with transaction.atomic():
        session = TrainingSession.objects.select_for_update().get(pk=session_id)
        registration = SessionRegistration.objects.select_for_update(of=("self",)).select_related(
            "client",
            "session",
            "session__establishment",
        ).get(pk=registration_id)
        delivery = NotificationDelivery.objects.select_for_update(of=("self",)).select_related(
            "provider",
            "template",
            "client",
            "establishment",
            "booking_registration",
        ).get(pk=delivery_id)
        if delivery.quarantined_at:
            return delivery
        if delivery.status not in {
            NotificationDelivery.Status.PENDING,
            NotificationDelivery.Status.FAILED,
        }:
            return delivery
        reason = delivery_quarantine_reason(delivery)
        if reason:
            quarantine_delivery_locked(delivery, reason)
            return delivery
        now = timezone.now()
        if delivery.next_attempt_at and delivery.next_attempt_at > now:
            return delivery
        if (
            registration.status != SessionRegistration.Status.BOOKED
            or session.status != TrainingSession.Status.SCHEDULED
            or registration.session_id != session.pk
            or delivery.booking_registered_at != registration.registered_at
            or delivery.booking_session_starts_at != session.starts_at
            or session.starts_at <= now
        ):
            delivery.status = NotificationDelivery.Status.CANCELLED
            delivery.lease_token = None
            delivery.next_attempt_at = None
            delivery.save(
                update_fields=[
                    "status",
                    "lease_token",
                    "next_attempt_at",
                    "updated_at",
                ]
            )
            return delivery
        if delivery.attempts >= delivery.max_attempts:
            delivery.status = NotificationDelivery.Status.FAILED
            delivery.save(update_fields=["status", "updated_at"])
            return delivery
        if not delivery_is_allowed(delivery):
            delivery.status = NotificationDelivery.Status.CANCELLED
            delivery.lease_token = None
            delivery.next_attempt_at = None
            delivery.last_error = "La règle ou les préférences du client ne permettent plus cet envoi."
            delivery.save(
                update_fields=[
                    "status",
                    "lease_token",
                    "next_attempt_at",
                    "last_error",
                    "updated_at",
                ]
            )
            return delivery

        delivery.status = NotificationDelivery.Status.PROCESSING
        delivery.attempts += 1
        delivery.lease_token = uuid.uuid4()
        delivery.save(update_fields=["status", "attempts", "lease_token", "updated_at"])
        # Session edits and registration cancellations take these locks in the same order.
        try:
            provider_reference = _send_delivery(delivery)
            status = NotificationDelivery.Status.ACCEPTED
            last_error = ""
        except Exception as exc:
            provider_reference = ""
            status = NotificationDelivery.Status.FAILED
            last_error = str(exc)[:500]
        delivery.status = status
        delivery.provider_reference = provider_reference
        delivery.last_error = last_error
        delivery.accepted_at = timezone.now() if status == NotificationDelivery.Status.ACCEPTED else None
        delivery.lease_token = None
        delivery.next_attempt_at = (
            timezone.now() + timedelta(minutes=min(5 * delivery.attempts, 60))
            if status == NotificationDelivery.Status.FAILED
            and delivery.attempts < delivery.max_attempts
            else None
        )
        delivery.save(
            update_fields=[
                "status",
                "provider_reference",
                "accepted_at",
                "last_error",
                "next_attempt_at",
                "lease_token",
                "updated_at",
            ]
        )
        return delivery


def process_notification_delivery(delivery_id):
    delivery_type = NotificationDelivery.objects.filter(pk=delivery_id).values_list(
        "event_type",
        flat=True,
    ).get()
    if delivery_type == NotificationEventType.BOOKING_REMINDER:
        return _process_booking_reminder_delivery(delivery_id)

    # Claim the outbox row in a short transaction. Network I/O happens after
    # releasing the database lock so a slow provider cannot block other work.
    with transaction.atomic():
        delivery = NotificationDelivery.objects.select_for_update(of=("self",)).select_related(
            "provider",
            "template",
            "client",
            "establishment",
        ).get(pk=delivery_id)
        if delivery.quarantined_at:
            return delivery
        if delivery.status not in {NotificationDelivery.Status.PENDING, NotificationDelivery.Status.FAILED}:
            return delivery
        quarantine_reason = delivery_quarantine_reason(delivery)
        if quarantine_reason:
            quarantine_delivery_locked(delivery, quarantine_reason)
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

    try:
        provider_reference = _send_delivery(delivery)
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
