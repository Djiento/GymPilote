import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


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
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="unique_notification_provider_org")]


class MessageTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="notification_templates")
    channel = models.CharField(max_length=20)
    code = models.CharField(max_length=80)
    subject = models.CharField(max_length=180, blank=True)
    body = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "channel", "code"], name="unique_notification_template")]


class NotificationDelivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        PROCESSING = "PROCESSING", "En cours"
        SENT = "SENT", "Envoyé"
        FAILED = "FAILED", "Échec"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_deliveries")
    provider = models.ForeignKey(ExternalProvider, on_delete=models.PROTECT, related_name="deliveries")
    template = models.ForeignKey(MessageTemplate, on_delete=models.PROTECT, related_name="deliveries")
    channel = models.CharField(max_length=20)
    destination = models.CharField(max_length=250)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    next_attempt_at = models.DateTimeField(blank=True, null=True)
    last_error = models.CharField(max_length=500, blank=True)
    provider_reference = models.CharField(max_length=120, blank=True)
    sent_at = models.DateTimeField(blank=True, null=True)
    deduplication_key = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["next_attempt_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "deduplication_key"], condition=~Q(deduplication_key=""), name="unique_delivery_dedup_org"),
        ]
