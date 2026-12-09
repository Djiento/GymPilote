import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .managers import ImmutableHistoryManager


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "PRESENT", "Présent"
        COMPLETED = "COMPLETED", "Terminée"
        CANCELLED = "CANCELLED", "Annulée"

    class EntryMethod(models.TextChoices):
        MANUAL = "MANUAL", "Manuel"
        QR_CODE = "QR_CODE", "QR code"
        RFID = "RFID", "RFID"
        API = "API", "API"
        OTHER = "OTHER", "Autre"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="attendances",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="attendances",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="attendances",
    )
    subscription = models.ForeignKey(
        "subscriptions.Subscription",
        on_delete=models.PROTECT,
        related_name="attendances",
        blank=True,
        null=True,
    )
    checked_in_at = models.DateTimeField(default=timezone.now, db_index=True)
    checked_out_at = models.DateTimeField(blank=True, null=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PRESENT,
        db_index=True,
    )
    entry_method = models.CharField(
        max_length=12,
        choices=EntryMethod.choices,
        default=EntryMethod.MANUAL,
    )
    entry_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="recorded_attendance_entries",
        blank=True,
        null=True,
    )
    exit_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="recorded_attendance_exits",
        blank=True,
        null=True,
    )
    is_exceptional = models.BooleanField(default=False)
    exceptional_reason = models.CharField(max_length=500, blank=True)
    comment = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    objects = ImmutableHistoryManager()

    class Meta:
        ordering = ["-checked_in_at", "-id"]
        permissions = [
            ("register_attendance_entry", "Peut enregistrer une entrée"),
            ("register_attendance_exit", "Peut enregistrer une sortie"),
            ("check_attendance_access", "Peut vérifier un droit d'accès"),
            ("allow_exceptional_entry", "Peut autoriser un accès exceptionnel"),
            ("correct_attendance", "Peut corriger une présence"),
            ("cancel_attendance", "Peut annuler une entrée de présence"),
            ("view_attendance_reports", "Peut consulter les rapports de présence"),
            ("export_attendance_reports", "Peut exporter les rapports de présence"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["establishment", "client"],
                condition=Q(status="PRESENT"),
                name="one_open_attendance_per_client",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="PRESENT")
                    | Q(checked_out_at__isnull=True)
                ),
                name="present_attendance_has_no_exit",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="COMPLETED")
                    | Q(checked_out_at__isnull=False)
                ),
                name="completed_attendance_has_exit",
            ),
            models.CheckConstraint(
                condition=(
                    Q(checked_out_at__isnull=True)
                    | Q(checked_out_at__gte=models.F("checked_in_at"))
                ),
                name="attendance_exit_not_before_entry",
            ),
        ]
        indexes = [
            models.Index(
                fields=["establishment", "status", "checked_in_at"],
                name="attend_est_status_in_idx",
            ),
            models.Index(
                fields=["client", "-checked_in_at"],
                name="attend_client_recent_idx",
            ),
            models.Index(
                fields=["organization", "checked_in_at"],
                name="attend_org_date_idx",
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
            self.organization_id
            and self.client_id
            and self.organization_id != self.client.organization_id
        ):
            raise ValidationError(
                {"client": "Le membre appartient à une autre organisation."}
            )
        if self.subscription_id:
            if (
                self.subscription.organization_id != self.organization_id
                or self.subscription.client_id != self.client_id
            ):
                raise ValidationError(
                    {"subscription": "L'abonnement ne correspond pas au membre."}
                )
            if not self.subscription.establishment_access.filter(
                establishment_id=self.establishment_id,
                is_active=True,
            ).exists():
                raise ValidationError(
                    {"subscription": "L'abonnement n'autorise pas cet établissement."}
                )
    def save(self, *args, **kwargs):
        if self._state.adding:
            self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("L'historique des présences ne peut pas être supprimé.")

    def __str__(self):
        return f"{self.client.code} — {self.checked_in_at:%Y-%m-%d %H:%M}"
