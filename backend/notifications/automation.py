import hashlib
import logging
import re
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import timezone

from establishments.models import Establishment

from .communications import CHANNEL_ADAPTERS, provider_is_configured
from .models import (
    ClientNotificationPreference,
    EstablishmentNotificationSettings,
    ExternalProvider,
    MessageTemplate,
    NotificationAutomationRule,
    NotificationDelivery,
    NotificationEventType,
    NotificationMessageKind,
    NotificationPreference,
)


logger = logging.getLogger(__name__)

EVENT_VARIABLES = {
    NotificationEventType.SUBSCRIPTION_EXPIRING: {
        "client_name",
        "gym_name",
        "establishment_name",
        "subscription_name",
        "subscription_end_date",
        "days_remaining",
    },
    NotificationEventType.SUBSCRIPTION_EXPIRED: {
        "client_name",
        "gym_name",
        "establishment_name",
        "subscription_name",
        "subscription_end_date",
        "days_remaining",
    },
    NotificationEventType.SUBSCRIPTION_RENEWED: {
        "client_name",
        "gym_name",
        "establishment_name",
        "subscription_name",
        "subscription_end_date",
    },
    NotificationEventType.PAYMENT_CONFIRMED: {
        "client_name",
        "gym_name",
        "establishment_name",
        "payment_amount",
        "payment_currency",
        "receipt_reference",
    },
    NotificationEventType.PAYMENT_FAILED: {
        "client_name",
        "gym_name",
        "establishment_name",
        "payment_amount",
        "payment_currency",
    },
    NotificationEventType.BOOKING_CONFIRMED: {
        "client_name",
        "gym_name",
        "establishment_name",
        "booking_title",
        "booking_date",
        "booking_time",
    },
    NotificationEventType.BOOKING_CANCELLED: {
        "client_name",
        "gym_name",
        "establishment_name",
        "booking_title",
        "booking_date",
        "booking_time",
    },
    NotificationEventType.BOOKING_MODIFIED: {
        "client_name",
        "gym_name",
        "establishment_name",
        "booking_title",
        "booking_date",
        "booking_time",
    },
    NotificationEventType.BOOKING_REMINDER: {
        "client_name",
        "gym_name",
        "establishment_name",
        "booking_title",
        "booking_date",
        "booking_time",
    },
}

_VARIABLE_PATTERN = re.compile(r"{{\s*([a-z][a-z0-9_]*)\s*}}")
_WHATSAPP_TEMPLATE_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,80}$")
_PHONE_PATTERN = re.compile(r"^\+[1-9]\d{7,14}$")
_CHANNEL_PREFERENCE_FIELDS = {
    ExternalProvider.Channel.EMAIL: "email_enabled",
    ExternalProvider.Channel.SMS: "sms_enabled",
    ExternalProvider.Channel.WHATSAPP: "whatsapp_enabled",
}


def template_variables(text):
    variables = _VARIABLE_PATTERN.findall(text or "")
    remainder = _VARIABLE_PATTERN.sub("", text or "")
    if "{{" in remainder or "}}" in remainder:
        raise ValidationError("La syntaxe d'une variable de modèle est invalide.")
    return variables


def validate_template_content(*, event_type, channel, subject_fr, body_fr, subject_en, body_en, whatsapp_template_fr="", whatsapp_template_en=""):
    if event_type not in EVENT_VARIABLES:
        raise ValidationError({"event_type": "Sélectionnez un événement pris en charge."})
    for language, subject, body in (
        ("fr", subject_fr, body_fr),
        ("en", subject_en, body_en),
    ):
        if not body.strip():
            raise ValidationError({f"body_{language}": "Le contenu est obligatoire dans les deux langues."})
        if channel == ExternalProvider.Channel.EMAIL and not subject.strip():
            raise ValidationError({f"subject_{language}": "L'objet est obligatoire dans les deux langues."})
        if channel == ExternalProvider.Channel.SMS and len(body) > 1600:
            raise ValidationError({f"body_{language}": "Un SMS ne peut pas dépasser 1 600 caractères."})
        found = set(template_variables(subject) + template_variables(body))
        unknown = found - EVENT_VARIABLES[event_type]
        if unknown:
            raise ValidationError(
                {f"body_{language}": f"Variables non autorisées pour cet événement : {', '.join(sorted(unknown))}."}
            )
    if channel == ExternalProvider.Channel.WHATSAPP:
        for language, value in (("fr", whatsapp_template_fr), ("en", whatsapp_template_en)):
            if not _WHATSAPP_TEMPLATE_PATTERN.fullmatch(value):
                raise ValidationError(
                    {f"whatsapp_template_{language}": "Indiquez le nom exact du modèle Meta approuvé pour cette langue."}
                )
    elif whatsapp_template_fr or whatsapp_template_en:
        raise ValidationError({"whatsapp_template_fr": "Les noms de modèles Meta sont réservés au canal WhatsApp."})


def render_message(text, context):
    return _VARIABLE_PATTERN.sub(lambda match: str(context.get(match.group(1), "")), text or "")


def sample_context(event_type):
    context = {
        "client_name": "Amina K.",
        "gym_name": "GymPilote Fitness",
        "establishment_name": "Salle de Cotonou",
        "subscription_name": "Formule mensuelle",
        "subscription_end_date": "2026-12-31",
        "days_remaining": "7",
        "payment_amount": "15000.00",
        "payment_currency": "XOF",
        "receipt_reference": "RCT-EXEMPLE",
        "booking_title": "Séance collective",
        "booking_date": "2026-12-20",
        "booking_time": "18:00",
    }
    return {key: value for key, value in context.items() if key in EVENT_VARIABLES[event_type]}


def preview_template(*, event_type, channel, subject_fr, body_fr, subject_en, body_en, whatsapp_template_fr="", whatsapp_template_en=""):
    validate_template_content(
        event_type=event_type,
        channel=channel,
        subject_fr=subject_fr,
        body_fr=body_fr,
        subject_en=subject_en,
        body_en=body_en,
        whatsapp_template_fr=whatsapp_template_fr,
        whatsapp_template_en=whatsapp_template_en,
    )
    context = sample_context(event_type)
    return {
        "fr": {"subject": render_message(subject_fr, context), "body": render_message(body_fr, context)},
        "en": {"subject": render_message(subject_en, context), "body": render_message(body_en, context)},
        "is_delivery": False,
    }


def _client_name(client):
    return f"{client.first_name} {client.last_name}".strip()


def _template_context(event_type, *, client, establishment, subscription=None, payment=None, receipt=None, registration=None, now=None):
    context = {
        "client_name": _client_name(client),
        "gym_name": establishment.organization.name,
        "establishment_name": establishment.name,
    }
    if subscription is not None:
        from subscriptions.dates import establishment_today

        days_remaining = max(0, (subscription.end_date - establishment_today(establishment)).days)
        context.update(
            subscription_name=subscription.plan_name_snapshot,
            subscription_end_date=subscription.end_date.isoformat(),
            days_remaining=str(days_remaining),
        )
    if payment is not None:
        context.update(
            payment_amount=format(Decimal(payment.amount), ".2f"),
            payment_currency=payment.currency,
            receipt_reference=receipt.reference if receipt else "",
        )
    if registration is not None:
        session = registration.session
        timezone_name = (
            Establishment.objects.filter(pk=establishment.pk)
            .values_list("settings__timezone", flat=True)
            .first()
        ) or "Africa/Porto-Novo"
        try:
            site_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValidationError({"timezone": "Le fuseau horaire de l'établissement est invalide."}) from error
        starts_at = timezone.localtime(session.starts_at, site_timezone)
        context.update(
            booking_title=session.title,
            booking_date=starts_at.date().isoformat(),
            booking_time=starts_at.strftime("%H:%M"),
        )
    return {key: context.get(key, "") for key in EVENT_VARIABLES[event_type]}


def _preference_allows(client, channel, message_kind):
    preference = ClientNotificationPreference.objects.filter(client=client).first()
    if client.user_id and NotificationPreference.objects.filter(
        user_id=client.user_id,
        channel=channel,
        enabled=False,
    ).exists():
        return False
    if preference is None:
        return message_kind != NotificationMessageKind.PROMOTIONAL
    if not getattr(preference, _CHANNEL_PREFERENCE_FIELDS[channel]):
        return False
    if message_kind == NotificationMessageKind.PROMOTIONAL:
        return preference.promotional_enabled and preference.promotional_consent_at is not None
    if message_kind == NotificationMessageKind.REMINDER:
        return preference.transactional_enabled and preference.reminders_enabled
    return preference.transactional_enabled


def _destination(client, channel):
    if channel == ExternalProvider.Channel.EMAIL:
        address = client.email.strip()
        if not address:
            return ""
        try:
            validate_email(address)
        except ValidationError:
            return ""
        return address
    number = client.phone.strip()
    return number if _PHONE_PATTERN.fullmatch(number) else ""


def _delivery_key(event_type, event_key, channel, lead_days, lead_minutes):
    event_digest = hashlib.sha256(event_key.encode("utf-8")).hexdigest()
    return f"{event_type}:{event_digest}:{channel}:{lead_days}:{lead_minutes}"


def delivery_is_allowed(delivery):
    if not delivery.client_id or not delivery.event_type or not delivery.establishment_id:
        return True
    if (
        delivery.establishment.organization_id != delivery.organization_id
        or delivery.client.organization_id != delivery.organization_id
        or not delivery.provider.is_active
        or not provider_is_configured(delivery.provider)
    ):
        return False
    settings_record = EstablishmentNotificationSettings.objects.filter(
        establishment_id=delivery.establishment_id,
        is_enabled=True,
    ).first()
    if settings_record is None:
        return False
    if not NotificationAutomationRule.objects.filter(
        establishment_id=delivery.establishment_id,
        event_type=delivery.event_type,
        channel=delivery.channel,
        template_id=delivery.template_id,
        template__event_type=delivery.event_type,
        template__channel=delivery.channel,
        enabled=True,
        template__is_active=True,
    ).exists():
        return False
    return _preference_allows(
        delivery.client,
        delivery.channel,
        delivery.message_kind,
    )


def enqueue_event(
    *,
    event_type,
    event_key,
    client,
    establishment,
    message_kind=NotificationMessageKind.TRANSACTIONAL,
    subscription=None,
    payment=None,
    receipt=None,
    registration=None,
    rule_id=None,
):
    if event_type not in EVENT_VARIABLES:
        raise ValueError(f"Événement de notification non pris en charge : {event_type}")
    if client.organization_id != establishment.organization_id:
        raise ValueError("Le client et l'établissement ne sont pas dans la même organisation.")

    preferences = EstablishmentNotificationSettings.objects.filter(
        establishment=establishment,
        is_enabled=True,
    ).first()
    if preferences is None:
        return 0

    rules = NotificationAutomationRule.objects.filter(
        establishment=establishment,
        event_type=event_type,
        enabled=True,
        template__is_active=True,
    ).select_related("template", "establishment")
    if rule_id:
        rules = rules.filter(pk=rule_id)
    elif event_type not in {
        NotificationEventType.SUBSCRIPTION_EXPIRING,
        NotificationEventType.BOOKING_REMINDER,
    }:
        rules = rules.filter(lead_days=0, lead_minutes=0)
    queued = 0
    for rule in rules:
        template = rule.template
        if (
            template.organization_id != establishment.organization_id
            or template.channel != rule.channel
            or template.event_type != event_type
        ):
            logger.warning("Notification rule %s references an incompatible template.", rule.pk)
            continue
        if not _preference_allows(client, rule.channel, message_kind):
            continue
        destination = _destination(client, rule.channel)
        if not destination:
            continue
        provider = ExternalProvider.objects.filter(
            organization_id=establishment.organization_id,
            channel=rule.channel,
            adapter=CHANNEL_ADAPTERS[rule.channel],
            is_active=True,
        ).order_by("created_at", "id").first()
        if not provider or not provider_is_configured(provider):
            continue

        preference = ClientNotificationPreference.objects.filter(client=client).first()
        language = (preference.preferred_language if preference else "") or preferences.default_language
        subject_template = getattr(template, f"subject_{language}")
        body_template = getattr(template, f"body_{language}")
        try:
            validate_template_content(
                event_type=event_type,
                channel=rule.channel,
                subject_fr=template.subject_fr,
                body_fr=template.body_fr,
                subject_en=template.subject_en,
                body_en=template.body_en,
                whatsapp_template_fr=template.whatsapp_template_fr,
                whatsapp_template_en=template.whatsapp_template_en,
            )
        except ValidationError:
            logger.warning("Notification template %s is invalid and was not queued.", template.pk)
            continue
        try:
            context = _template_context(
                event_type,
                client=client,
                establishment=establishment,
                subscription=subscription,
                payment=payment,
                receipt=receipt,
                registration=registration,
            )
        except ValidationError:
            logger.warning("The event context for notification rule %s is invalid.", rule.pk)
            continue
        subject = render_message(subject_template, context)
        body = render_message(body_template, context)
        if (
            (rule.channel == ExternalProvider.Channel.EMAIL and len(subject) > 180)
            or (rule.channel == ExternalProvider.Channel.SMS and len(body) > 1600)
            or (rule.channel == ExternalProvider.Channel.WHATSAPP and len(body) > 1024)
        ):
            logger.warning("Rendered notification template %s exceeds its channel limit.", template.pk)
            continue
        payload = {"subject": subject, "body": body, "language": language}
        if rule.channel == ExternalProvider.Channel.WHATSAPP:
            variables = template_variables(body_template)
            payload.update(
                template_name=getattr(template, f"whatsapp_template_{language}"),
                components=(
                    [{
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": context.get(name, "")}
                            for name in variables
                        ],
                    }]
                    if variables
                    else []
                ),
            )
        delivery_key = _delivery_key(
            event_type,
            event_key,
            rule.channel,
            rule.lead_days,
            rule.lead_minutes,
        )
        _, created = NotificationDelivery.objects.get_or_create(
            organization_id=establishment.organization_id,
            deduplication_key=delivery_key,
            defaults={
                "establishment": establishment,
                "client": client,
                "recipient": client.user,
                "provider": provider,
                "template": template,
                "channel": rule.channel,
                "event_type": event_type,
                "message_kind": message_kind,
                "destination": destination,
                "payload": payload,
            },
        )
        queued += int(created)
    return queued


def _queue_subscription(subscription, event_type, event_key, *, rule_id=None):
    return enqueue_event(
        event_type=event_type,
        event_key=event_key,
        client=subscription.client,
        establishment=subscription.establishment,
        subscription=subscription,
        rule_id=rule_id,
    )


def queue_subscription_renewal(subscription):
    if subscription.previous_subscription_id:
        return _queue_subscription(
            subscription,
            NotificationEventType.SUBSCRIPTION_RENEWED,
            f"subscription:{subscription.pk}:renewed",
        )
    return 0


def queue_subscription_expiration(subscription):
    return _queue_subscription(
        subscription,
        NotificationEventType.SUBSCRIPTION_EXPIRED,
        f"subscription:{subscription.pk}:expired:{subscription.end_date.isoformat()}",
    )


def queue_payment_event(payment, event_type, receipt=None):
    return enqueue_event(
        event_type=event_type,
        event_key=f"payment:{payment.pk}:{event_type}",
        client=payment.client,
        establishment=payment.establishment,
        payment=payment,
        receipt=receipt,
    )


def queue_booking_event(registration, event_type, *, occurrence=None):
    event_key = f"booking:{registration.pk}:{occurrence or registration.registered_at.isoformat()}"
    return enqueue_event(
        event_type=event_type,
        event_key=event_key,
        client=registration.client,
        establishment=registration.session.establishment,
        message_kind=(
            NotificationMessageKind.REMINDER
            if event_type == NotificationEventType.BOOKING_REMINDER
            else NotificationMessageKind.TRANSACTIONAL
        ),
        registration=registration,
    )


def schedule_due_automations(now=None):
    now = now or timezone.now()
    queued = 0
    enabled_sites = EstablishmentNotificationSettings.objects.filter(
        is_enabled=True,
        establishment__is_active=True,
    ).select_related("establishment", "establishment__organization")
    for settings_record in enabled_sites:
        establishment = settings_record.establishment
        rules = NotificationAutomationRule.objects.filter(
            establishment=establishment,
            enabled=True,
            template__is_active=True,
        ).select_related("template")
        for rule in rules:
            if rule.event_type == NotificationEventType.SUBSCRIPTION_EXPIRING and rule.lead_days:
                from subscriptions.dates import establishment_today
                from subscriptions.models import Subscription

                target_date = establishment_today(establishment, moment=now) + timedelta(days=rule.lead_days)
                subscriptions = Subscription.objects.filter(
                    establishment=establishment,
                    status=Subscription.Status.ACTIVE,
                    end_date=target_date,
                ).select_related("client", "establishment", "establishment__organization")
                for subscription in subscriptions:
                    queued += _queue_subscription(
                        subscription,
                        NotificationEventType.SUBSCRIPTION_EXPIRING,
                        f"subscription:{subscription.pk}:expires:{subscription.end_date.isoformat()}",
                        rule_id=rule.pk,
                    )
            elif rule.event_type == NotificationEventType.SUBSCRIPTION_EXPIRED:
                from subscriptions.dates import establishment_today
                from subscriptions.models import Subscription

                expiry_date = establishment_today(establishment, moment=now) - timedelta(days=1)
                subscriptions = Subscription.objects.filter(
                    establishment=establishment,
                    status__in=(
                        Subscription.Status.ACTIVE,
                        Subscription.Status.SUSPENDED,
                        Subscription.Status.EXPIRED,
                    ),
                    end_date=expiry_date,
                ).select_related("client", "establishment", "establishment__organization")
                for subscription in subscriptions:
                    queued += queue_subscription_expiration(subscription)
            elif rule.event_type == NotificationEventType.BOOKING_REMINDER and rule.lead_minutes:
                from training.models import SessionRegistration, TrainingSession

                sessions = TrainingSession.objects.filter(
                    establishment=establishment,
                    status=TrainingSession.Status.SCHEDULED,
                    starts_at__gt=now,
                    starts_at__lte=now + timedelta(minutes=rule.lead_minutes),
                )
                registrations = SessionRegistration.objects.filter(
                    session__in=sessions,
                    status=SessionRegistration.Status.BOOKED,
                ).select_related(
                    "client",
                    "session__establishment",
                    "session__establishment__organization",
                    "session__coach__user",
                )
                for registration in registrations:
                    queued += enqueue_event(
                        event_type=NotificationEventType.BOOKING_REMINDER,
                        event_key=(
                            f"booking:{registration.pk}:reminder:"
                            f"{registration.session.starts_at.isoformat()}"
                        ),
                        client=registration.client,
                        establishment=establishment,
                        message_kind=NotificationMessageKind.REMINDER,
                        registration=registration,
                        rule_id=rule.pk,
                    )
    return queued
