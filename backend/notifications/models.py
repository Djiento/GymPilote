import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class NotificationEventType(models.TextChoices):
    SUBSCRIPTION_EXPIRING = "SUBSCRIPTION_EXPIRING", "Abonnement bientôt expiré"
    SUBSCRIPTION_EXPIRED = "SUBSCRIPTION_EXPIRED", "Abonnement expiré"
    SUBSCRIPTION_RENEWED = "SUBSCRIPTION_RENEWED", "Abonnement renouvelé"
    PAYMENT_CONFIRMED = "PAYMENT_CONFIRMED", "Paiement confirmé"
    PAYMENT_FAILED = "PAYMENT_FAILED", "Paiement échoué"
    BOOKING_CONFIRMED = "BOOKING_CONFIRMED", "Réservation confirmée"
    BOOKING_CANCELLED = "BOOKING_CANCELLED", "Réservation annulée"
    BOOKING_MODIFIED = "BOOKING_MODIFIED", "Réservation modifiée"
    BOOKING_REMINDER = "BOOKING_REMINDER", "Rappel de séance"


class NotificationMessageKind(models.TextChoices):
    TRANSACTIONAL = "TRANSACTIONAL", "Transactionnel"
    REMINDER = "REMINDER", "Rappel"
    PROMOTIONAL = "PROMOTIONAL", "Promotionnel"


class Notification(models.Model):
    class Category(models.TextChoices):
        SYSTEM = "SYSTEM", "Système"
        STOCK = "STOCK", "Stock"
        SUBSCRIPTION = "SUBSCRIPTION", "Abonnement"
        SESSION = "SESSION", "Séance"
        SALE = "SALE", "Vente"
        OTHER = "OTHER", "Autre"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="notifications")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=180)
    message = models.TextField()
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    link = models.CharField(max_length=500, blank=True)
    object_type = models.CharField(max_length=80, blank=True)
    object_id = models.UUIDField(blank=True, null=True)
    deduplication_key = models.CharField(max_length=120, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("view_notifications", "Peut consulter les notifications"),
            ("manage_notifications", "Peut gérer les notifications"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["recipient", "deduplication_key"], condition=~Q(deduplication_key=""), name="unique_notification_dedup"),
        ]


class NotificationPreference(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preferences")
    channel = models.CharField(max_length=20)
    enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "channel"], name="unique_user_notification_channel")]


class ExternalProvider(models.Model):
    class Channel(models.TextChoices):
        SMS = "SMS", "SMS"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        EMAIL = "EMAIL", "E-mail"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="notification_providers")
    name = models.CharField(max_length=120)
    channel = models.CharField(max_length=20, choices=Channel.choices)
    adapter = models.CharField(max_length=100)
    configuration = models.JSONField(default=dict, blank=True)
    encrypted_credentials = models.TextField(blank=True)
    last_test_at = models.DateTimeField(blank=True, null=True)
    last_test_status = models.CharField(max_length=20, blank=True)
    last_test_message = models.CharField(max_length=300, blank=True)
    last_test_reference = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="unique_notification_provider_org")]


class MessageTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="notification_templates")
    channel = models.CharField(max_length=20, choices=ExternalProvider.Channel.choices)
    code = models.CharField(max_length=80)
    event_type = models.CharField(max_length=32, choices=NotificationEventType.choices, blank=True)
    subject = models.CharField(max_length=180, blank=True)
    body = models.TextField()
    subject_fr = models.CharField(max_length=180, blank=True)
    body_fr = models.TextField(blank=True)
    subject_en = models.CharField(max_length=180, blank=True)
    body_en = models.TextField(blank=True)
    whatsapp_template_fr = models.CharField(max_length=80, blank=True)
    whatsapp_template_en = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "channel", "code"], name="unique_notification_template")]


class EstablishmentNotificationSettings(models.Model):
    class Language(models.TextChoices):
        FRENCH = "fr", "Français"
        ENGLISH = "en", "English"

    establishment = models.OneToOneField(
        "establishments.Establishment",
        on_delete=models.CASCADE,
        related_name="notification_settings",
    )
    is_enabled = models.BooleanField(default=False)
    default_language = models.CharField(
        max_length=2,
        choices=Language.choices,
        default=Language.FRENCH,
    )
    updated_at = models.DateTimeField(auto_now=True)


class NotificationAutomationRule(models.Model):
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.CASCADE,
        related_name="notification_automation_rules",
    )
    event_type = models.CharField(max_length=32, choices=NotificationEventType.choices)
    channel = models.CharField(max_length=20, choices=ExternalProvider.Channel.choices)
    template = models.ForeignKey(
        MessageTemplate,
        on_delete=models.PROTECT,
        related_name="automation_rules",
    )
    enabled = models.BooleanField(default=True)
    lead_days = models.PositiveSmallIntegerField(default=0)
    lead_minutes = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event_type", "channel", "lead_days", "lead_minutes", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["establishment", "event_type", "channel", "lead_days", "lead_minutes"],
                name="unique_est_notification_rule",
            ),
        ]


class ClientNotificationPreference(models.Model):
    class Language(models.TextChoices):
        DEFAULT = "", "Langue de l'établissement"
        FRENCH = "fr", "Français"
        ENGLISH = "en", "English"

    client = models.OneToOneField(
        "clients.Client",
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )
    preferred_language = models.CharField(
        max_length=2,
        choices=Language.choices,
        default=Language.DEFAULT,
        blank=True,
    )
    email_enabled = models.BooleanField(default=True)
    sms_enabled = models.BooleanField(default=True)
    whatsapp_enabled = models.BooleanField(default=True)
    transactional_enabled = models.BooleanField(default=True)
    reminders_enabled = models.BooleanField(default=True)
    promotional_enabled = models.BooleanField(default=False)
    promotional_consent_at = models.DateTimeField(blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)


class NotificationDelivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        PROCESSING = "PROCESSING", "En cours"
        ACCEPTED = "ACCEPTED", "Accepté par le fournisseur"
        DELIVERED = "DELIVERED", "Livré"
        SENT = "SENT", "Envoyé (ancien statut)"
        FAILED = "FAILED", "Échec"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="notification_deliveries",
        blank=True,
        null=True,
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="notification_deliveries",
        blank=True,
        null=True,
    )
    booking_registration = models.ForeignKey(
        "training.SessionRegistration",
        on_delete=models.PROTECT,
        related_name="notification_deliveries",
        blank=True,
        null=True,
    )
    booking_registered_at = models.DateTimeField(blank=True, null=True)
    booking_session_starts_at = models.DateTimeField(blank=True, null=True)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="notification_deliveries",
        blank=True,
        null=True,
    )
    provider = models.ForeignKey(ExternalProvider, on_delete=models.PROTECT, related_name="deliveries")
    template = models.ForeignKey(MessageTemplate, on_delete=models.PROTECT, related_name="deliveries")
    channel = models.CharField(max_length=20)
    event_type = models.CharField(max_length=32, choices=NotificationEventType.choices, blank=True)
    message_kind = models.CharField(
        max_length=20,
        choices=NotificationMessageKind.choices,
        default=NotificationMessageKind.TRANSACTIONAL,
    )
    destination = models.CharField(max_length=250)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    lease_token = models.UUIDField(blank=True, null=True)
    next_attempt_at = models.DateTimeField(blank=True, null=True)
    last_error = models.CharField(max_length=500, blank=True)
    provider_reference = models.CharField(max_length=120, blank=True)
    accepted_at = models.DateTimeField(blank=True, null=True)
    sent_at = models.DateTimeField(blank=True, null=True)
    deduplication_key = models.CharField(max_length=120, blank=True)
    quarantined_at = models.DateTimeField(blank=True, null=True)
    quarantine_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["next_attempt_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "deduplication_key"], condition=~Q(deduplication_key=""), name="unique_delivery_dedup_org"),
        ]
