import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class CoachSpecialty(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="coach_specialties",
        blank=True,
        null=True,
    )
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"],
                condition=Q(organization__isnull=False),
                name="training_org_specialty_unique",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(organization__isnull=True),
                name="training_global_specialty_unique",
            ),
        ]


class CoachProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="coach_profiles",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="coach_profiles",
    )
    specialties = models.ManyToManyField(
        CoachSpecialty,
        blank=True,
        related_name="coaches",
    )
    bio = models.TextField(blank=True)
    certifications = models.JSONField(default=list, blank=True)
    experience_years = models.PositiveSmallIntegerField(default=0)
    professional_phone = models.CharField(max_length=30, blank=True)
    nutrition_qualification = models.CharField(max_length=300, blank=True)
    is_nutrition_professional = models.BooleanField(default=False)
    photo = models.ImageField(
        upload_to="training/coaches/",
        blank=True,
        null=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"],
                name="training_unique_coach_org_user",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "is_active"],
                name="coach_org_active_idx",
            ),
        ]
        permissions = [
            ("manage_coachprofile", "Peut gérer les profils de coach"),
            ("manage_coach_availability", "Peut gérer les disponibilités de coach"),
            ("override_training_availability", "Peut déroger aux disponibilités d'un coach"),
            ("manage_training_program", "Peut gérer les programmes sportifs"),
            ("manage_exercise_catalog", "Peut gérer le catalogue d'exercices"),
            ("assign_training_program", "Peut attribuer un programme sportif"),
            ("manage_training_session", "Peut gérer les séances sportives"),
            ("register_training_session", "Peut inscrire un membre à une séance"),
            ("record_workout", "Peut enregistrer un entraînement réalisé"),
            ("view_training_progress", "Peut consulter la progression sportive"),
            ("manage_training_progress", "Peut gérer les évaluations sportives"),
            ("view_nutrition_program", "Peut consulter les programmes nutritionnels"),
            ("manage_nutrition_program", "Peut gérer les programmes nutritionnels"),
            ("assign_nutrition_program", "Peut attribuer un programme nutritionnel"),
            ("manage_food_catalog", "Peut gérer le catalogue alimentaire"),
            ("manage_food_diary", "Peut gérer le journal alimentaire"),
            ("view_nutrition_progress", "Peut consulter le suivi nutritionnel"),
            ("manage_nutrition_review", "Peut enregistrer les bilans nutritionnels"),
            ("view_training_reports", "Peut consulter les rapports sportifs"),
        ]

    def __str__(self):
        return f"{self.user} — {self.organization}"


class CoachEstablishment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    coach = models.ForeignKey(
        CoachProfile,
        on_delete=models.CASCADE,
        related_name="establishment_links",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="coach_links",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["coach", "establishment"],
                name="training_unique_coach_establishment",
            ),
        ]

    def clean(self):
        if (
            self.coach_id
            and self.establishment_id
            and self.coach.organization_id != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement doit appartenir à l'organisation du coach."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class CoachMemberLink(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Actif"
        SUSPENDED = "SUSPENDED", "Suspendu"
        COMPLETED = "COMPLETED", "Terminé"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    coach = models.ForeignKey(
        CoachProfile,
        on_delete=models.PROTECT,
        related_name="member_links",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="coach_links",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="coach_member_links",
    )
    is_active = models.BooleanField(default=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(blank=True, null=True)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["coach", "client", "establishment"],
                name="training_unique_coach_member",
            ),
        ]
        indexes = [
            models.Index(
                fields=["establishment", "coach", "is_active"],
                name="coach_member_scope_idx",
            ),
        ]

    def clean(self):
        if self.coach_id and self.client_id:
            if self.coach.organization_id != self.client.organization_id:
                raise ValidationError(
                    {"client": "Le membre et le coach doivent appartenir à la même organisation."}
                )
        if self.establishment_id:
            if (
                self.coach_id
                and self.establishment.organization_id != self.coach.organization_id
            ):
                raise ValidationError(
                    {"establishment": "L'établissement doit appartenir à l'organisation du coach."}
                )
            if (
                self.client_id
                and self.establishment.organization_id != self.client.organization_id
            ):
                raise ValidationError(
                    {"establishment": "L'établissement doit appartenir à l'organisation du membre."}
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class CoachAvailability(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    coach = models.ForeignKey(
        CoachProfile,
        on_delete=models.CASCADE,
        related_name="availabilities",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="coach_availabilities",
    )
    weekday = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ["weekday", "start_time"]
        constraints = [
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6),
                name="coach_availability_weekday_valid",
            ),
            models.CheckConstraint(
                condition=Q(end_time__gt=models.F("start_time")),
                name="coach_availability_time_order",
            ),
            models.UniqueConstraint(
                fields=["coach", "establishment", "weekday", "start_time", "end_time"],
                name="coach_availability_slot_unique",
            ),
        ]

    def clean(self):
        if (
            self.coach_id
            and self.establishment_id
            and self.coach.organization_id != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement doit appartenir à l'organisation du coach."}
            )


class CoachAvailabilityException(models.Model):
    class Kind(models.TextChoices):
        UNAVAILABLE = "UNAVAILABLE", "Indisponible"
        AVAILABLE = "AVAILABLE", "Disponibilité exceptionnelle"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    coach = models.ForeignKey(
        CoachProfile,
        on_delete=models.CASCADE,
        related_name="availability_exceptions",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="coach_availability_exceptions",
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    kind = models.CharField(max_length=12, choices=Kind.choices)
    reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="coach_availability_exceptions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")),
                name="coach_exception_time_order",
            ),
        ]

    def clean(self):
        if (
            self.coach_id
            and self.establishment_id
            and self.coach.organization_id != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement doit appartenir à l'organisation du coach."}
            )

