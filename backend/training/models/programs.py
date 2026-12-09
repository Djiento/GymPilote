import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class TrainingProgram(models.Model):
    class Goal(models.TextChoices):
        MUSCLE_GAIN = "MUSCLE_GAIN", "Prise de masse"
        WEIGHT_LOSS = "WEIGHT_LOSS", "Perte de poids"
        ENDURANCE = "ENDURANCE", "Endurance"
        STRENGTH = "STRENGTH", "Force"
        FITNESS = "FITNESS", "Remise en forme"
        MOBILITY = "MOBILITY", "Mobilité"
        PREPARATION = "PREPARATION", "Préparation physique"
        MAINTENANCE = "MAINTENANCE", "Maintien de la condition physique"
        CUSTOM = "CUSTOM", "Personnalisé"

    class Level(models.TextChoices):
        BEGINNER = "BEGINNER", "Débutant"
        INTERMEDIATE = "INTERMEDIATE", "Intermédiaire"
        ADVANCED = "ADVANCED", "Avancé"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        PUBLISHED = "PUBLISHED", "Publié"
        ARCHIVED = "ARCHIVED", "Archivé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="training_programs",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="training_programs",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="created_programs",
    )
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    goal = models.CharField(max_length=20, choices=Goal.choices)
    custom_goal = models.CharField(max_length=160, blank=True)
    level = models.CharField(max_length=16, choices=Level.choices)
    duration_weeks = models.PositiveSmallIntegerField(default=4)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    source_program = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="derived_programs",
        blank=True,
        null=True,
    )
    snapshot_for_client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="training_program_snapshots",
        blank=True,
        null=True,
    )
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "-version"]
        indexes = [
            models.Index(
                fields=["organization", "establishment", "status"],
                name="training_prog_scope_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(duration_weeks__gte=1),
                name="training_program_duration_positive",
            ),
        ]
    def clean(self):
        if self.organization_id and self.establishment_id:
            if self.organization_id != self.establishment.organization_id:
                raise ValidationError(
                    {"establishment": "L'établissement doit appartenir à l'organisation."}
                )
        if self.coach_id and self.organization_id:
            if self.coach.organization_id != self.organization_id:
                raise ValidationError(
                    {"coach": "Le coach doit appartenir à l'organisation."}
                )
        if self.goal != self.Goal.CUSTOM and self.custom_goal:
            raise ValidationError(
                {"custom_goal": "Un objectif personnalisé est requis uniquement pour CUSTOM."}
            )
        if self.goal == self.Goal.CUSTOM and not self.custom_goal.strip():
            raise ValidationError({"custom_goal": "Précisez l'objectif personnalisé."})


class TrainingProgramDay(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    program = models.ForeignKey(
        TrainingProgram,
        on_delete=models.CASCADE,
        related_name="days",
    )
    week_number = models.PositiveSmallIntegerField()
    day_number = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=160, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["week_number", "day_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "week_number", "day_number"],
                name="training_program_day_unique",
            ),
            models.CheckConstraint(
                condition=Q(week_number__gte=1),
                name="training_week_positive",
            ),
            models.CheckConstraint(
                condition=Q(day_number__gte=1, day_number__lte=7),
                name="training_day_in_week_valid",
            ),
        ]


class TrainingProgramExercise(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    day = models.ForeignKey(
        TrainingProgramDay,
        on_delete=models.CASCADE,
        related_name="exercises",
    )
    exercise = models.ForeignKey(
        "training.Exercise",
        on_delete=models.PROTECT,
        related_name="program_uses",
    )
    position = models.PositiveSmallIntegerField()
    sets = models.PositiveSmallIntegerField(blank=True, null=True)
    repetitions = models.CharField(max_length=60, blank=True)
    target_load_kg = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        blank=True,
        null=True,
    )
    duration_seconds = models.PositiveIntegerField(blank=True, null=True)
    distance_meters = models.DecimalField(
        max_digits=9,
        decimal_places=2,
        blank=True,
        null=True,
    )
    rest_seconds = models.PositiveIntegerField(blank=True, null=True)
    instructions = models.TextField(blank=True)
    snapshot_name = models.CharField(max_length=160, blank=True)
    snapshot_description = models.TextField(blank=True)
    snapshot_primary_muscle_group = models.CharField(max_length=20, blank=True)
    snapshot_exercise_type = models.CharField(max_length=16, blank=True)
    snapshot_difficulty = models.CharField(max_length=16, blank=True)
    snapshot_equipment = models.CharField(max_length=300, blank=True)
    snapshot_instructions = models.TextField(blank=True)
    snapshot_safety_tips = models.TextField(blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["day", "position"],
                name="training_day_exercise_position_unique",
            ),
            models.CheckConstraint(
                condition=Q(target_load_kg__isnull=True) | Q(target_load_kg__gte=0),
                name="training_target_load_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(distance_meters__isnull=True) | Q(distance_meters__gte=0),
                name="training_target_distance_nonnegative",
            ),
        ]

    def clean(self):
        if self.day_id and self.exercise_id:
            program_org_id = self.day.program.organization_id
            if (
                self.exercise.organization_id is not None
                and self.exercise.organization_id != program_org_id
            ):
                raise ValidationError(
                    {"exercise": "Cet exercice appartient à une autre organisation."}
                )


class TrainingAssignment(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        ACTIVE = "ACTIVE", "Actif"
        COMPLETED = "COMPLETED", "Terminé"
        PAUSED = "PAUSED", "En pause"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="training_assignments",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="training_assignments",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="training_assignments",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="training_assignments",
    )
    source_program = models.ForeignKey(
        TrainingProgram,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    snapshot_program = models.ForeignKey(
        TrainingProgram,
        on_delete=models.PROTECT,
        related_name="snapshot_assignments",
    )
    start_date = models.DateField()
    planned_end_date = models.DateField(blank=True, null=True)
    individual_goal = models.CharField(max_length=300, blank=True)
    comments = models.TextField(blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_date", "-created_at"]
        indexes = [
            models.Index(
                fields=["establishment", "client", "status"],
                name="training_assign_member_idx",
            ),
        ]
    def clean(self):
        if self.start_date and self.planned_end_date and self.planned_end_date < self.start_date:
            raise ValidationError(
                {"planned_end_date": "La fin prévue doit suivre le début."}
            )
        if self.organization_id and self.establishment_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError({"establishment": "Organisation incohérente."})
        if self.client_id and self.organization_id:
            if self.client.organization_id != self.organization_id:
                raise ValidationError({"client": "Organisation incohérente."})
        if self.coach_id and self.organization_id:
            if self.coach.organization_id != self.organization_id:
                raise ValidationError({"coach": "Organisation incohérente."})
        if self.source_program_id and self.organization_id:
            if self.source_program.organization_id != self.organization_id:
                raise ValidationError({"source_program": "Organisation incohérente."})


class TrainingAssignmentEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.ForeignKey(
        TrainingAssignment,
        on_delete=models.PROTECT,
        related_name="events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="training_assignment_events",
    )
    event_type = models.CharField(max_length=24)
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

