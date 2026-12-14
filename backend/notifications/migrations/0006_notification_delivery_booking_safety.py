import django.db.models.deletion
from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone


def quarantine_legacy_deliveries(apps, schema_editor):
    delivery = apps.get_model("notifications", "NotificationDelivery")
    database = schema_editor.connection.alias
    active_statuses = ("PENDING", "FAILED", "PROCESSING")
    eligible = delivery.objects.using(database).filter(
        status__in=active_statuses,
        quarantined_at__isnull=True,
    )
    now = timezone.now()
    reasons = (
        (Q(establishment__isnull=True), "Établissement d'origine indéterminable."),
        (Q(client__isnull=True), "Client destinataire indéterminable."),
        (
            ~Q(
                event_type__in=(
                    "SUBSCRIPTION_EXPIRING",
                    "SUBSCRIPTION_EXPIRED",
                    "SUBSCRIPTION_RENEWED",
                    "PAYMENT_CONFIRMED",
                    "PAYMENT_FAILED",
                    "BOOKING_CONFIRMED",
                    "BOOKING_CANCELLED",
                    "BOOKING_MODIFIED",
                    "BOOKING_REMINDER",
                )
            ),
            "Événement métier d'origine indéterminable.",
        ),
        (
            Q(event_type="BOOKING_REMINDER")
            & (
                Q(booking_registration__isnull=True)
                | Q(booking_registered_at__isnull=True)
                | Q(booking_session_starts_at__isnull=True)
            ),
            "Occurrence d'inscription ou horaire du rappel indéterminable.",
        ),
    )
    for condition, reason in reasons:
        eligible.filter(condition).update(quarantined_at=now, quarantine_reason=reason)
        eligible = eligible.filter(quarantined_at__isnull=True)
    eligible.exclude(establishment__organization_id=F("organization_id")).update(
        quarantined_at=now,
        quarantine_reason="L'établissement ne correspond pas à l'organisation.",
    )
    eligible = eligible.filter(quarantined_at__isnull=True)
    eligible.exclude(client__organization_id=F("organization_id")).update(
        quarantined_at=now,
        quarantine_reason="Le client ne correspond pas à l'organisation.",
    )
    eligible = eligible.filter(quarantined_at__isnull=True)
    eligible.filter(recipient_id__isnull=False).filter(
        Q(client__user_id__isnull=True) | ~Q(recipient_id=F("client__user_id"))
    ).update(
        quarantined_at=now,
        quarantine_reason="Le compte destinataire ne correspond pas au client.",
    )
    eligible = eligible.filter(quarantined_at__isnull=True)

    client_establishment = apps.get_model("clients", "ClientEstablishment")
    active_link = client_establishment.objects.using(database).filter(
        client_id=OuterRef("client_id"),
        establishment_id=OuterRef("establishment_id"),
        is_active=True,
    )
    eligible.filter(~Exists(active_link)).update(
        quarantined_at=now,
        quarantine_reason="Le client n'est pas rattaché activement à l'établissement.",
    )


def prevent_unsafe_reverse(apps, schema_editor):
    raise IrreversibleError(
        "Ne retirez pas la quarantaine avant une procédure de remise en file contrôlée."
    )


class Migration(migrations.Migration):

    dependencies = [
        ("clients", "0001_initial"),
        ("notifications", "0005_alter_messagetemplate_channel"),
        ("training", "0003_workoutcorrection_coachmemberlink_ended_at_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="notificationdelivery",
            name="booking_registration",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="notification_deliveries",
                to="training.sessionregistration",
            ),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="booking_registered_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="booking_session_starts_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="quarantined_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="quarantine_reason",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.RunPython(quarantine_legacy_deliveries, prevent_unsafe_reverse),
    ]
