import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class WorkoutLog(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        SUBMITTED = "SUBMITTED", "Soumis"
        VALIDATED = "VALIDATED", "Validé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="workout_logs",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="workout_logs",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="workout_logs",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="workout_logs",
        blank=True,
        null=True,
    )
    assignment = models.ForeignKey(
        "training.TrainingAssignment",
        on_delete=models.PROTECT,
        related_name="workouts",
        blank=True,
        null=True,
    )
    scheduled_session = models.ForeignKey(
        "training.TrainingSession",
        on_delete=models.PROTECT,
        related_name="workout_logs",
        blank=True,
        null=True,
    )
    performed_at = models.DateTimeField(db_index=True)
    perceived_difficulty = models.PositiveSmallIntegerField(blank=True, null=True)
    coach_comment = models.TextField(blank=True)
    member_comment = models.TextField(blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.SUBMITTED,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="created_workout_logs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-performed_at"]
        indexes = [
            models.Index(
                fields=["establishment", "client", "-performed_at"],
                name="workout_member_history_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(perceived_difficulty__isnull=True)
                | Q(perceived_difficulty__gte=1, perceived_difficulty__lte=10),
                name="workout_difficulty_range",
            ),
        ]

    def clean(self):
        if self.client_id and self.organization_id:
            if self.client.organization_id != self.organization_id:
                raise ValidationError({"client": "Organisation incohérente."})
        if self.establishment_id and self.organization_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError({"establishment": "Organisation incohérente."})
        if self.coach_id and self.organization_id:
            if self.coach.organization_id != self.organization_id:
                raise ValidationError({"coach": "Organisation incohérente."})
        if self.assignment_id and self.client_id and self.assignment.client_id != self.client_id:
            raise ValidationError({"assignment": "Le programme attribué concerne un autre membre."})
        if (
            self.scheduled_session_id
            and self.client_id
            and not self.scheduled_session.registrations.filter(
                client_id=self.client_id,
                status__in=["BOOKED", "ATTENDED"],
            ).exists()
        ):
            raise ValidationError({"scheduled_session": "Le membre n'est pas inscrit à cette séance."})


class WorkoutExerciseLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workout = models.ForeignKey(
        WorkoutLog,
        on_delete=models.CASCADE,
        related_name="exercises",
    )
    exercise = models.ForeignKey(
        "training.Exercise",
        on_delete=models.PROTECT,
        related_name="workout_logs",
    )
    position = models.PositiveSmallIntegerField()
    planned_exercise = models.ForeignKey(
        "training.TrainingProgramExercise",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="workout_results",
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["workout", "position"],
                name="workout_exercise_position_unique",
            ),
        ]


class WorkoutSetLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workout_exercise = models.ForeignKey(
        WorkoutExerciseLog,
        on_delete=models.CASCADE,
        related_name="sets",
    )
    set_number = models.PositiveSmallIntegerField()
    repetitions = models.PositiveSmallIntegerField(blank=True, null=True)
    load_kg = models.DecimalField(max_digits=7, decimal_places=2, blank=True, null=True)
    duration_seconds = models.PositiveIntegerField(blank=True, null=True)
    distance_meters = models.DecimalField(
        max_digits=9,
        decimal_places=2,
        blank=True,
        null=True,
    )
    rest_seconds = models.PositiveIntegerField(blank=True, null=True)

    class Meta:
        ordering = ["set_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["workout_exercise", "set_number"],
                name="workout_set_number_unique",
            ),
            models.CheckConstraint(
                condition=Q(load_kg__isnull=True) | Q(load_kg__gte=0),
                name="workout_load_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(distance_meters__isnull=True) | Q(distance_meters__gte=0),
                name="workout_distance_nonnegative",
            ),
        ]


class WorkoutCorrection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="workout_corrections",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="workout_corrections",
    )
    workout = models.ForeignKey(
        WorkoutLog,
        on_delete=models.PROTECT,
        related_name="corrections",
    )
    workout_exercise = models.ForeignKey(
        WorkoutExerciseLog,
        on_delete=models.PROTECT,
        related_name="corrections",
        blank=True,
        null=True,
    )
    set_number = models.PositiveSmallIntegerField(blank=True, null=True)
    field_name = models.CharField(max_length=80)
    old_value = models.JSONField(default=dict, blank=True)
    new_value = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="workout_corrections",
    )
    corrected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-corrected_at"]

