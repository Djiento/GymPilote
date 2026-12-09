from datetime import timedelta
import base64
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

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
        delivery = NotificationDelivery.objects.select_for_update().select_related("provider", "template").get(pk=delivery_id)
        if delivery.status not in {NotificationDelivery.Status.PENDING, NotificationDelivery.Status.FAILED}:
            return delivery
        if delivery.next_attempt_at and delivery.next_attempt_at > timezone.now():
            return delivery
        if delivery.attempts >= delivery.max_attempts:
            delivery.status = NotificationDelivery.Status.FAILED
            delivery.save(update_fields=["status", "updated_at"])
            return delivery
        delivery.status = NotificationDelivery.Status.PROCESSING
        delivery.attempts += 1
        delivery.save(update_fields=["status", "attempts", "updated_at"])

    adapter = delivery.provider.adapter
    try:
        if not delivery.provider.is_active:
            raise RuntimeError("Fournisseur désactivé.")
        if adapter in {"console", "local", "simulation"}:
            provider_reference = f"SIM-{delivery.pk.hex}"
        elif adapter == "twilio_sms" and delivery.channel == ExternalProvider.Channel.SMS:
            provider_reference = _send_twilio_sms(delivery)
        elif adapter == "whatsapp_cloud" and delivery.channel == ExternalProvider.Channel.WHATSAPP:
            provider_reference = _send_whatsapp_cloud(delivery)
        else:
            raise RuntimeError("Adaptateur externe non configuré ou canal incompatible.")
        status = NotificationDelivery.Status.SENT
        last_error = ""
    except Exception as exc:
        provider_reference = ""
        status = NotificationDelivery.Status.FAILED
        last_error = str(exc)[:500]

    with transaction.atomic():
        delivery = NotificationDelivery.objects.select_for_update().get(pk=delivery_id)
        # A concurrently cancelled delivery must remain cancelled.
        if delivery.status != NotificationDelivery.Status.PROCESSING:
            return delivery
        delivery.status = status
        delivery.provider_reference = provider_reference
        delivery.last_error = last_error
        delivery.sent_at = timezone.now() if status == NotificationDelivery.Status.SENT else None
        delivery.next_attempt_at = (
            timezone.now() + timedelta(minutes=min(5 * delivery.attempts, 60))
            if status == NotificationDelivery.Status.FAILED and delivery.attempts < delivery.max_attempts
            else None
        )
        delivery.save(update_fields=["status", "provider_reference", "sent_at", "last_error", "next_attempt_at", "updated_at"])
        return delivery


def _request_json(url, *, data, headers, timeout):
    request = Request(url, data=json.dumps(data).encode("utf-8"), headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f"Échec de l'API de notification : {exc}") from exc
    return payload


def _send_twilio_sms(delivery):
    account_sid = os.getenv("GYMPILOTE_TWILIO_ACCOUNT_SID", "")
    auth_token = os.getenv("GYMPILOTE_TWILIO_AUTH_TOKEN", "")
    from_number = os.getenv("GYMPILOTE_TWILIO_FROM_NUMBER", "")
    if not all((account_sid, auth_token, from_number)):
        raise RuntimeError("Configuration Twilio incomplète.")
    body = str(delivery.payload.get("body") or delivery.template.body)
    credentials = base64.b64encode(f"{account_sid}:{auth_token}".encode()).decode()
    request = Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json",
        data=urlencode({"To": delivery.destination, "From": from_number, "Body": body}).encode(),
        headers={"Authorization": f"Basic {credentials}", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=int(os.getenv("GYMPILOTE_NOTIFICATION_TIMEOUT", "10"))) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f"Échec de l'API SMS : {exc}") from exc
    if not result.get("sid"):
        raise RuntimeError("Twilio n'a pas retourné de référence de message.")
    return result["sid"]


def _send_whatsapp_cloud(delivery):
    access_token = os.getenv("GYMPILOTE_WHATSAPP_ACCESS_TOKEN", "")
    phone_number_id = os.getenv("GYMPILOTE_WHATSAPP_PHONE_NUMBER_ID", "")
    api_version = os.getenv("GYMPILOTE_WHATSAPP_API_VERSION", "v23.0")
    if not access_token or not phone_number_id:
        raise RuntimeError("Configuration WhatsApp Cloud API incomplète.")
    locale = str(delivery.payload.get("language") or "fr")
    components = delivery.payload.get("components", [])
    message = {
        "messaging_product": "whatsapp",
        "to": delivery.destination,
        "type": "template",
        "template": {"name": delivery.template.code, "language": {"code": locale}},
    }
    if components:
        message["template"]["components"] = components
    result = _request_json(
        f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages",
        data=message,
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        timeout=int(os.getenv("GYMPILOTE_NOTIFICATION_TIMEOUT", "10")),
    )
    messages = result.get("messages") or []
    if not messages or not messages[0].get("id"):
        raise RuntimeError("WhatsApp Cloud API n'a pas retourné de référence de message.")
    return messages[0]["id"]
