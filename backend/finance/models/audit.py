import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from establishments.models import Establishment


class FinancialAuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="financial_audit_events",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="financial_audit_events",
    )
    entity_type = models.CharField(max_length=40)
    object_id = models.UUIDField()
    event_type = models.CharField(max_length=40)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="financial_audit_events",
    )
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["occurred_at", "id"]
        permissions = [
            ("view_financial_audit", "Peut consulter le journal financier"),
        ]
        indexes = [
            models.Index(
                fields=["establishment", "occurred_at"],
                name="fin_audit_est_date_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and FinancialAuditEvent.objects.filter(pk=self.pk).exists():
            raise ValidationError("Un événement financier est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Un événement financier ne peut pas être supprimé.")
