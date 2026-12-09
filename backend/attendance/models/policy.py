import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class AccessPolicy(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    establishment = models.OneToOneField(
        "establishments.Establishment",
        on_delete=models.CASCADE,
        related_name="access_policy",
    )
    allow_multiple_daily_entries = models.BooleanField(default=True)
    minimum_minutes_between_entries = models.PositiveSmallIntegerField(default=0)
    allow_exceptional_entries = models.BooleanField(default=False)
    exceptional_reason_required = models.BooleanField(default=True)
    require_exit_recording = models.BooleanField(default=True)
    max_presence_minutes = models.PositiveIntegerField(default=720, blank=True, null=True)
    enforce_opening_hours = models.BooleanField(default=False)
    opening_time = models.TimeField(blank=True, null=True)
    closing_time = models.TimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [
            ("manage_access_policy", "Peut gérer les règles de contrôle d'accès"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(max_presence_minutes__isnull=True)
                | Q(max_presence_minutes__gt=0),
                name="access_policy_max_presence_positive",
            ),
        ]

    def clean(self):
        if self.enforce_opening_hours and (
            self.opening_time is None or self.closing_time is None
        ):
            raise ValidationError(
                {"opening_time": "Les heures d'ouverture et de fermeture sont requises."}
            )
        if not self.enforce_opening_hours and (
            self.opening_time is not None or self.closing_time is not None
        ):
            raise ValidationError(
                {"enforce_opening_hours": "Activez la règle pour configurer les heures."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
