import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Exercise(models.Model):
    class MuscleGroup(models.TextChoices):
        CHEST = "CHEST", "Pectoraux"
        BACK = "BACK", "Dos"
        SHOULDERS = "SHOULDERS", "Épaules"
        BICEPS = "BICEPS", "Biceps"
        TRICEPS = "TRICEPS", "Triceps"
        ABS = "ABS", "Abdominaux"
        QUADRICEPS = "QUADRICEPS", "Quadriceps"
        HAMSTRINGS = "HAMSTRINGS", "Ischio-jambiers"
        GLUTES = "GLUTES", "Fessiers"
        CALVES = "CALVES", "Mollets"
        FULL_BODY = "FULL_BODY", "Corps entier"

    class ExerciseType(models.TextChoices):
        STRENGTH = "STRENGTH", "Musculation"
        CARDIO = "CARDIO", "Cardio"
        MOBILITY = "MOBILITY", "Mobilité"
        STRETCHING = "STRETCHING", "Étirement"
        BODYWEIGHT = "BODYWEIGHT", "Poids du corps"
        OTHER = "OTHER", "Autre"

    class Difficulty(models.TextChoices):
        BEGINNER = "BEGINNER", "Débutant"
        INTERMEDIATE = "INTERMEDIATE", "Intermédiaire"
        ADVANCED = "ADVANCED", "Avancé"

    class MeasurementUnit(models.TextChoices):
        REPS = "REPS", "Répétitions"
        SECONDS = "SECONDS", "Secondes"
        MINUTES = "MINUTES", "Minutes"
        METERS = "METERS", "Mètres"
        KILOMETERS = "KILOMETERS", "Kilomètres"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="training_exercises",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    primary_muscle_group = models.CharField(
        max_length=20,
        choices=MuscleGroup.choices,
    )
    secondary_muscle_groups = models.JSONField(default=list, blank=True)
    exercise_type = models.CharField(
        max_length=16,
        choices=ExerciseType.choices,
        default=ExerciseType.STRENGTH,
    )
    difficulty = models.CharField(
        max_length=16,
        choices=Difficulty.choices,
        default=Difficulty.BEGINNER,
    )
    equipment = models.CharField(max_length=300, blank=True)
    instructions = models.TextField(blank=True)
    safety_tips = models.TextField(blank=True)
    indicative_duration_seconds = models.PositiveIntegerField(blank=True, null=True)
    measurement_unit = models.CharField(
        max_length=12,
        choices=MeasurementUnit.choices,
        default=MeasurementUnit.REPS,
    )
    illustration = models.ImageField(
        upload_to="training/exercises/",
        blank=True,
        null=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"],
                condition=Q(organization__isnull=False),
                name="exercise_org_name_unique",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(organization__isnull=True),
                name="exercise_global_name_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "is_active", "exercise_type"],
                name="exercise_org_type_idx",
            ),
        ]

    def clean(self):
        invalid = set(self.secondary_muscle_groups or []) - set(
            self.MuscleGroup.values
        )
        if invalid:
            raise ValidationError(
                {"secondary_muscle_groups": "Groupe musculaire secondaire invalide."}
            )

