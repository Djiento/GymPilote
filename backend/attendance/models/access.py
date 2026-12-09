import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .managers import ImmutableHistoryManager
from .visits import Attendance


class AccessAttempt(models.Model):
    class Result(models.TextChoices):
        ALLOWED = "ALLOWED", "Autorisé"
        DENIED = "DENIED", "Refusé"

    class AttemptType(models.TextChoices):
        CHECK = "CHECK", "Vérification"
        ENTRY = "ENTRY", "Entrée"
        EXCEPTIONAL_ENTRY = "EXCEPTIONAL_ENTRY", "Entrée exceptionnelle"

    class Reason(models.TextChoices):
        ACCESS_GRANTED = "ACCESS_GRANTED", "Abonnement valide"
        EXCEPTIONAL_ACCESS = "EXCEPTIONAL_ACCESS", "Accès exceptionnel autorisé"
        CLIENT_NOT_FOUND = "CLIENT_NOT_FOUND", "Membre introuvable"
        CLIENT_NOT_ASSIGNED = "CLIENT_NOT_ASSIGNED", "Membre non rattaché"
        CLIENT_INACTIVE = "CLIENT_INACTIVE", "Compte membre inactif"
        CLIENT_BLOCKED = "CLIENT_BLOCKED", "Membre bloqué"
        ORGANIZATION_INACTIVE = "ORGANIZATION_INACTIVE", "Organisation désactivée"
        ESTABLISHMENT_INACTIVE = "ESTABLISHMENT_INACTIVE", "Établissement désactivé"
        NO_SUBSCRIPTION = "NO_SUBSCRIPTION", "Aucun abonnement actif"
        SUBSCRIPTION_EXPIRED = "SUBSCRIPTION_EXPIRED", "Abonnement expiré"
        SUBSCRIPTION_PAUSED = "SUBSCRIPTION_PAUSED", "Abonnement en pause"
        SUBSCRIPTION_SUSPENDED = "SUBSCRIPTION_SUSPENDED", "Abonnement suspendu"
        SUBSCRIPTION_NOT_STARTED = "SUBSCRIPTION_NOT_STARTED", "Abonnement pas encore commencé"
        SUBSCRIPTION_CANCELLED = "SUBSCRIPTION_CANCELLED", "Abonnement annulé"
        ESTABLISHMENT_NOT_AUTHORIZED = "ESTABLISHMENT_NOT_AUTHORIZED", "Établissement non autorisé"
        ALREADY_PRESENT = "ALREADY_PRESENT", "Présence déjà ouverte"
        MULTIPLE_DAILY_ENTRIES_DISABLED = "MULTIPLE_DAILY_ENTRIES_DISABLED", "Nouvelle entrée le même jour interdite"
        ENTRY_COOLDOWN = "ENTRY_COOLDOWN", "Délai minimal entre deux entrées non respecté"
        OUTSIDE_OPENING_HOURS = "OUTSIDE_OPENING_HOURS", "Hors des heures d'accès"
        EXCEPTIONAL_ACCESS_DISABLED = "EXCEPTIONAL_ACCESS_DISABLED", "Accès exceptionnel désactivé"
        EXCEPTIONAL_PERMISSION_REQUIRED = "EXCEPTIONAL_PERMISSION_REQUIRED", "Permission d'accès exceptionnel requise"
        EXCEPTIONAL_REASON_REQUIRED = "EXCEPTIONAL_REASON_REQUIRED", "Motif exceptionnel obligatoire"
        CONFIGURATION_ERROR = "CONFIGURATION_ERROR", "Configuration d'accès invalide"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="access_attempts",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="access_attempts",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="access_attempts",
        blank=True,
        null=True,
    )
    attendance = models.ForeignKey(
        "attendance.Attendance",
        on_delete=models.PROTECT,
        related_name="access_attempts",
        blank=True,
        null=True,
    )
    attempted_at = models.DateTimeField(default=timezone.now, db_index=True)
    result = models.CharField(max_length=8, choices=Result.choices, db_index=True)
    attempt_type = models.CharField(max_length=20, choices=AttemptType.choices)
    reason = models.CharField(max_length=40, choices=Reason.choices)
    message = models.CharField(max_length=300)
    method = models.CharField(
        max_length=12,
        choices=Attendance.EntryMethod.choices,
    )
    is_exceptional = models.BooleanField(default=False)
    idempotency_key = models.CharField(max_length=100, blank=True, null=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="attendance_access_attempts",
        blank=True,
        null=True,
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    objects = ImmutableHistoryManager()

    class Meta:
        ordering = ["-attempted_at", "-id"]
        permissions = [
            ("view_access_attempt", "Peut consulter les tentatives d'accès"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["establishment", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="attendance_attempt_idempotency",
            ),
        ]
        indexes = [
            models.Index(
                fields=["establishment", "result", "attempted_at"],
                name="access_est_result_date_idx",
            ),
            models.Index(
                fields=["client", "-attempted_at"],
                name="access_client_recent_idx",
            ),
        ]

    def clean(self):
        if (
            self.organization_id
            and self.establishment_id
            and self.organization_id != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement appartient à une autre organisation."}
            )
        if (
            self.client_id
            and self.organization_id
            and self.client.organization_id != self.organization_id
        ):
            raise ValidationError(
                {"client": "Le membre appartient à une autre organisation."}
            )
        if self.attendance_id and (
            self.attendance.organization_id != self.organization_id
            or self.attendance.establishment_id != self.establishment_id
            or (
                self.client_id
                and self.attendance.client_id != self.client_id
            )
        ):
            raise ValidationError(
                {"attendance": "La présence ne correspond pas à cette tentative."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        if self.pk and AccessAttempt.objects.filter(pk=self.pk).exists():
            raise ValidationError("Une tentative d'accès enregistrée est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Le journal des tentatives d'accès ne peut pas être supprimé.")
