import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F


def copy_legacy_template_content(apps, _schema_editor):
    template = apps.get_model("notifications", "MessageTemplate")
    template.objects.update(body_fr=F("body"), subject_fr=F("subject"))


class Migration(migrations.Migration):

    dependencies = [
        ("clients", "0001_initial"),
        ("establishments", "0005_alter_establishment_options_establishmentmembership_and_more"),
        ("notifications", "0003_externalprovider_communication_test_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="messagetemplate",
            name="event_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("SUBSCRIPTION_EXPIRING", "Abonnement bientôt expiré"),
                    ("SUBSCRIPTION_EXPIRED", "Abonnement expiré"),
                    ("SUBSCRIPTION_RENEWED", "Abonnement renouvelé"),
                    ("PAYMENT_CONFIRMED", "Paiement confirmé"),
                    ("PAYMENT_FAILED", "Paiement échoué"),
                    ("BOOKING_CONFIRMED", "Réservation confirmée"),
                    ("BOOKING_CANCELLED", "Réservation annulée"),
                    ("BOOKING_MODIFIED", "Réservation modifiée"),
                    ("BOOKING_REMINDER", "Rappel de séance"),
                ],
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="messagetemplate",
            name="subject_fr",
            field=models.CharField(blank=True, max_length=180),
        ),
        migrations.AddField(
            model_name="messagetemplate",
            name="body_fr",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="messagetemplate",
            name="subject_en",
            field=models.CharField(blank=True, max_length=180),
        ),
        migrations.AddField(
            model_name="messagetemplate",
            name="body_en",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="messagetemplate",
            name="whatsapp_template_fr",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.AddField(
            model_name="messagetemplate",
            name="whatsapp_template_en",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.RunPython(copy_legacy_template_content, migrations.RunPython.noop),
        migrations.CreateModel(
            name="EstablishmentNotificationSettings",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("is_enabled", models.BooleanField(default=False)),
                (
                    "default_language",
                    models.CharField(
                        choices=[("fr", "Français"), ("en", "English")],
                        default="fr",
                        max_length=2,
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "establishment",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="notification_settings",
                        to="establishments.establishment",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="ClientNotificationPreference",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "preferred_language",
                    models.CharField(
                        blank=True,
                        choices=[("", "Langue de l'établissement"), ("fr", "Français"), ("en", "English")],
                        default="",
                        max_length=2,
                    ),
                ),
                ("email_enabled", models.BooleanField(default=True)),
                ("sms_enabled", models.BooleanField(default=True)),
                ("whatsapp_enabled", models.BooleanField(default=True)),
                ("transactional_enabled", models.BooleanField(default=True)),
                ("reminders_enabled", models.BooleanField(default=True)),
                ("promotional_enabled", models.BooleanField(default=False)),
                ("promotional_consent_at", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "client",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="notification_preferences",
                        to="clients.client",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="NotificationAutomationRule",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "event_type",
                    models.CharField(
                        choices=[
                            ("SUBSCRIPTION_EXPIRING", "Abonnement bientôt expiré"),
                            ("SUBSCRIPTION_EXPIRED", "Abonnement expiré"),
                            ("SUBSCRIPTION_RENEWED", "Abonnement renouvelé"),
                            ("PAYMENT_CONFIRMED", "Paiement confirmé"),
                            ("PAYMENT_FAILED", "Paiement échoué"),
                            ("BOOKING_CONFIRMED", "Réservation confirmée"),
                            ("BOOKING_CANCELLED", "Réservation annulée"),
                            ("BOOKING_MODIFIED", "Réservation modifiée"),
                            ("BOOKING_REMINDER", "Rappel de séance"),
                        ],
                        max_length=32,
                    ),
                ),
                (
                    "channel",
                    models.CharField(
                        choices=[
                            ("SMS", "SMS"),
                            ("WHATSAPP", "WhatsApp"),
                            ("EMAIL", "E-mail"),
                        ],
                        max_length=20,
                    ),
                ),
                ("enabled", models.BooleanField(default=True)),
                ("lead_days", models.PositiveSmallIntegerField(default=0)),
                ("lead_minutes", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "establishment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="notification_automation_rules",
                        to="establishments.establishment",
                    ),
                ),
                (
                    "template",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="automation_rules",
                        to="notifications.messagetemplate",
                    ),
                ),
            ],
            options={
                "ordering": ["event_type", "channel", "lead_days", "lead_minutes", "id"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("establishment", "event_type", "channel", "lead_days", "lead_minutes"),
                        name="unique_est_notification_rule",
                    ),
                ],
            },
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="establishment",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="notification_deliveries",
                to="establishments.establishment",
            ),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="client",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="notification_deliveries",
                to="clients.client",
            ),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="event_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("SUBSCRIPTION_EXPIRING", "Abonnement bientôt expiré"),
                    ("SUBSCRIPTION_EXPIRED", "Abonnement expiré"),
                    ("SUBSCRIPTION_RENEWED", "Abonnement renouvelé"),
                    ("PAYMENT_CONFIRMED", "Paiement confirmé"),
                    ("PAYMENT_FAILED", "Paiement échoué"),
                    ("BOOKING_CONFIRMED", "Réservation confirmée"),
                    ("BOOKING_CANCELLED", "Réservation annulée"),
                    ("BOOKING_MODIFIED", "Réservation modifiée"),
                    ("BOOKING_REMINDER", "Rappel de séance"),
                ],
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="message_kind",
            field=models.CharField(
                choices=[
                    ("TRANSACTIONAL", "Transactionnel"),
                    ("REMINDER", "Rappel"),
                    ("PROMOTIONAL", "Promotionnel"),
                ],
                default="TRANSACTIONAL",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="lease_token",
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="notificationdelivery",
            name="accepted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="notificationdelivery",
            name="recipient",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="notification_deliveries",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="notificationdelivery",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "En attente"),
                    ("PROCESSING", "En cours"),
                    ("ACCEPTED", "Accepté par le fournisseur"),
                    ("DELIVERED", "Livré"),
                    ("SENT", "Envoyé (ancien statut)"),
                    ("FAILED", "Échec"),
                    ("CANCELLED", "Annulé"),
                ],
                db_index=True,
                default="PENDING",
                max_length=20,
            ),
        ),
    ]
