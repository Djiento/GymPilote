import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class TrainingSession(models.Model):
    class Kind(models.TextChoices):
        INDIVIDUAL = "INDIVIDUAL", "Individuelle"
        GROUP = "GROUP", "Collective"

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Planifiée"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        COMPLETED = "COMPLETED", "Terminée"
        CANCELLED = "CANCELLED", "Annulée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="training_sessions",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="training_sessions",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="sessions",
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField(default=1)
    waitlist_enabled = models.BooleanField(default=True)
    room = models.CharField(max_length=120, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.SCHEDULED,
        db_index=True,
    )
    comments = models.TextField(blank=True)
    override_availability = models.BooleanField(default=False)
    availability_override_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "title"]
        indexes = [
            models.Index(
                fields=["establishment", "status", "starts_at"],
                name="training_session_scope_idx",
            ),
            models.Index(
                fields=["coach", "status", "starts_at"],
                name="training_session_coach_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")),
                name="training_session_time_order",
            ),
            models.CheckConstraint(
                condition=Q(capacity__gte=1),
                name="training_session_capacity_positive",
            ),
        ]
    def clean(self):
        if self.establishment_id and self.organization_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError({"establishment": "Organisation incohérente."})
        if self.coach_id and self.organization_id:
            if self.coach.organization_id != self.organization_id:
                raise ValidationError({"coach": "Le coach appartient à une autre organisation."})
        if self.kind == self.Kind.INDIVIDUAL and self.capacity != 1:
            raise ValidationError(
                {"capacity": "Une séance individuelle a une capacité de un membre."}
            )
        if self.override_availability and not self.availability_override_reason.strip():
            raise ValidationError(
                {"availability_override_reason": "Un motif de dérogation est obligatoire."}
            )


class SessionRegistration(models.Model):
    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Inscrit"
        WAITLISTED = "WAITLISTED", "Liste d'attente"
        CANCELLED = "CANCELLED", "Désinscrit"
        ATTENDED = "ATTENDED", "Présent"
        NO_SHOW = "NO_SHOW", "Absent"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        TrainingSession,
        on_delete=models.PROTECT,
        related_name="registrations",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="training_session_registrations",
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.BOOKED,
        db_index=True,
    )
    waitlist_position = models.PositiveSmallIntegerField(blank=True, null=True)
    attendance = models.ForeignKey(
        "attendance.Attendance",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="training_session_registrations",
    )
    registered_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["registered_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "client"],
                name="training_session_client_unique",
            ),
            models.UniqueConstraint(
                fields=["session", "waitlist_position"],
                condition=Q(status="WAITLISTED"),
                name="training_waitlist_position_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["session", "status", "registered_at"],
                name="train_reg_state_idx",
            ),
        ]

    def clean(self):
        if self.session_id and self.client_id:
            if self.session.organization_id != self.client.organization_id:
                raise ValidationError(
                    {"client": "Le membre et la séance doivent appartenir à la même organisation."}
                )
        if self.attendance_id and self.session_id:
            if (
                self.attendance.establishment_id != self.session.establishment_id
                or self.attendance.client_id != self.client_id
            ):
                raise ValidationError(
                    {"attendance": "La présence générale ne correspond pas au participant."}
                )

