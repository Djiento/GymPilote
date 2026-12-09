import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class ProgressAssessment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="progress_assessments",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="progress_assessments",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="progress_assessments",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="progress_assessments",
    )
    measured_at = models.DateTimeField(db_index=True)
    body_weight_kg = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    height_cm = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    waist_cm = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    chest_cm = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    arm_cm = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    thigh_cm = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    hip_cm = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    body_fat_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        blank=True,
        null=True,
    )
    performance = models.JSONField(default=dict, blank=True)
    goals_achieved = models.TextField(blank=True)
    observations = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-measured_at"]
        indexes = [
            models.Index(
                fields=["establishment", "client", "-measured_at"],
                name="progress_member_date_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(body_weight_kg__isnull=True) | Q(body_weight_kg__gt=0),
                name="assessment_weight_positive",
            ),
            models.CheckConstraint(
                condition=Q(height_cm__isnull=True) | Q(height_cm__gt=0),
                name="assessment_height_positive",
            ),
            models.CheckConstraint(
                condition=Q(body_fat_percent__isnull=True)
                | Q(body_fat_percent__gte=0, body_fat_percent__lte=100),
                name="assessment_body_fat_range",
            ),
        ]

    def clean(self):
        if not any(
            getattr(self, field)
            is not None
            for field in (
                "body_weight_kg",
                "height_cm",
                "waist_cm",
                "chest_cm",
                "arm_cm",
                "thigh_cm",
                "hip_cm",
                "body_fat_percent",
            )
        ) and not self.performance:
            raise ValidationError("Une mesure corporelle ou une performance est requise.")
        if self.client_id and self.organization_id:
            if self.client.organization_id != self.organization_id:
                raise ValidationError({"client": "Organisation incohérente."})
        if self.establishment_id and self.organization_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError({"establishment": "Organisation incohérente."})


class ProgressGoal(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Actif"
        ACHIEVED = "ACHIEVED", "Atteint"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="progress_goals",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="progress_goals",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="progress_goals",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="progress_goals",
    )
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    initial_value = models.DecimalField(max_digits=10, decimal_places=3, blank=True, null=True)
    target_value = models.DecimalField(max_digits=10, decimal_places=3, blank=True, null=True)
    current_value = models.DecimalField(max_digits=10, decimal_places=3, blank=True, null=True)
    unit = models.CharField(max_length=30, blank=True)
    starts_on = models.DateField()
    target_date = models.DateField(blank=True, null=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["target_date", "name"]
        indexes = [
            models.Index(
                fields=["establishment", "client", "status"],
                name="progress_goal_member_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(target_date__isnull=True) | Q(target_date__gte=models.F("starts_on")),
                name="progress_goal_date_order",
            ),
        ]

    def clean(self):
        if self.organization_id and self.client_id:
            if self.client.organization_id != self.organization_id:
                raise ValidationError({"client": "Organisation incohérente."})


class TrainingAuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="training_audit_events",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="training_audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="training_audit_events",
    )
    entity_type = models.CharField(max_length=40)
    entity_id = models.UUIDField()
    event_type = models.CharField(max_length=40)
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["establishment", "entity_type", "entity_id", "created_at"],
                name="training_audit_entity_idx",
            ),
        ]

