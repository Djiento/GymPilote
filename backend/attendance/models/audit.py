import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .managers import ImmutableHistoryManager


class AttendanceEvent(models.Model):
    class Type(models.TextChoices):
        ENTRY_REGISTERED = "ENTRY_REGISTERED", "Entrée enregistrée"
        EXIT_REGISTERED = "EXIT_REGISTERED", "Sortie enregistrée"
        ATTENDANCE_CORRECTED = "ATTENDANCE_CORRECTED", "Présence corrigée"
        ENTRY_CANCELLED = "ENTRY_CANCELLED", "Entrée annulée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    attendance = models.ForeignKey(
        "attendance.Attendance",
        on_delete=models.PROTECT,
        related_name="events",
    )
    event_type = models.CharField(max_length=24, choices=Type.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="attendance_events",
        blank=True,
        null=True,
    )
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    objects = ImmutableHistoryManager()

    class Meta:
        ordering = ["occurred_at", "id"]
        indexes = [
            models.Index(
                fields=["attendance", "occurred_at"],
                name="attend_event_timeline_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and AttendanceEvent.objects.filter(pk=self.pk).exists():
            raise ValidationError("Un événement de présence est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("L'historique des présences ne peut pas être supprimé.")
