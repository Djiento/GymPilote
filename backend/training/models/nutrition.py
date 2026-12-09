import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Food(models.Model):
    class Category(models.TextChoices):
        GRAINS = "GRAINS", "Céréales et féculents"
        FRUITS = "FRUITS", "Fruits"
        VEGETABLES = "VEGETABLES", "Légumes"
        MEAT = "MEAT", "Viandes"
        FISH = "FISH", "Poissons"
        EGGS = "EGGS", "Œufs"
        DAIRY = "DAIRY", "Produits laitiers"
        LEGUMES = "LEGUMES", "Légumineuses"
        FATS = "FATS", "Huiles et matières grasses"
        NUTS = "NUTS", "Fruits à coque"
        BEVERAGES = "BEVERAGES", "Boissons"
        OTHER = "OTHER", "Autres"

    class Unit(models.TextChoices):
        GRAM = "G", "Gramme"
        KILOGRAM = "KG", "Kilogramme"
        MILLILITER = "ML", "Millilitre"
        LITER = "L", "Litre"
        PORTION = "PORTION", "Portion"
        UNIT = "UNIT", "Unité"
        SPOON = "SPOON", "Cuillère"
        CUP = "CUP", "Tasse"
        OTHER = "OTHER", "Autre"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="foods",
        blank=True,
        null=True,
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.CASCADE,
        related_name="foods",
        blank=True,
        null=True,
    )
    name = models.CharField(max_length=160)
    category = models.CharField(
        max_length=16,
        choices=Category.choices,
        default=Category.OTHER,
    )
    description = models.TextField(blank=True)
    usual_unit = models.CharField(max_length=12, choices=Unit.choices)
    reference_quantity = models.DecimalField(
        max_digits=9,
        decimal_places=3,
        blank=True,
        null=True,
    )
    reference_unit = models.CharField(
        max_length=12,
        choices=Unit.choices,
        blank=True,
    )
    calories_kcal = models.DecimalField(
        max_digits=9,
        decimal_places=2,
        blank=True,
        null=True,
    )
    protein_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        blank=True,
        null=True,
    )
    carbohydrates_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        blank=True,
        null=True,
    )
    fat_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        blank=True,
        null=True,
    )
    fiber_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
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
                condition=Q(organization__isnull=False, establishment__isnull=True),
                name="food_org_name_unique",
            ),
            models.UniqueConstraint(
                fields=["establishment", "name"],
                condition=Q(establishment__isnull=False),
                name="food_establishment_name_unique",
            ),
            models.CheckConstraint(
                condition=Q(reference_quantity__isnull=True)
                | Q(reference_quantity__gt=0),
                name="food_reference_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(calories_kcal__isnull=True) | Q(calories_kcal__gte=0),
                name="food_calories_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(protein_g__isnull=True) | Q(protein_g__gte=0),
                name="food_protein_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(carbohydrates_g__isnull=True)
                | Q(carbohydrates_g__gte=0),
                name="food_carbs_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(fat_g__isnull=True) | Q(fat_g__gte=0),
                name="food_fat_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(fiber_g__isnull=True) | Q(fiber_g__gte=0),
                name="food_fiber_nonnegative",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "category", "is_active"],
                name="food_org_category_idx",
            ),
        ]

    def clean(self):
        if self.establishment_id and self.organization_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError(
                    {"establishment": "L'établissement doit appartenir à l'organisation."}
                )
        if (self.calories_kcal is not None or self.protein_g is not None
                or self.carbohydrates_g is not None or self.fat_g is not None
                or self.fiber_g is not None):
            if not self.reference_quantity or not self.reference_unit:
                raise ValidationError(
                    {"reference_quantity": "Une quantité et son unité de référence sont requises pour des valeurs nutritionnelles."}
                )


class NutritionProgram(models.Model):
    class Goal(models.TextChoices):
        MUSCLE_GAIN = "MUSCLE_GAIN", "Prise de masse"
        WEIGHT_LOSS = "WEIGHT_LOSS", "Perte de poids"
        WEIGHT_MAINTENANCE = "WEIGHT_MAINTENANCE", "Maintien du poids"
        SPORTS_SUPPORT = "SPORTS_SUPPORT", "Accompagnement sportif"
        HABITS = "HABITS", "Amélioration des habitudes alimentaires"
        PREPARATION = "PREPARATION", "Préparation sportive"
        CUSTOM = "CUSTOM", "Personnalisé"

    class Duration(models.TextChoices):
        WEEK = "1W", "Une semaine"
        TWO_WEEKS = "2W", "Deux semaines"
        MONTH = "1M", "Un mois"
        THREE_MONTHS = "3M", "Trois mois"
        SIX_MONTHS = "6M", "Six mois"
        YEAR = "1Y", "Un an"
        CUSTOM = "CUSTOM", "Personnalisée"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        ACTIVE = "ACTIVE", "Actif"
        PAUSED = "PAUSED", "En pause"
        COMPLETED = "COMPLETED", "Terminé"
        CANCELLED = "CANCELLED", "Annulé"
        ARCHIVED = "ARCHIVED", "Archivé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="nutrition_programs",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="nutrition_programs",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="created_nutrition_programs",
    )
    member = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="nutrition_programs",
        blank=True,
        null=True,
    )
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    goal = models.CharField(max_length=24, choices=Goal.choices)
    custom_goal = models.CharField(max_length=160, blank=True)
    duration = models.CharField(
        max_length=8,
        choices=Duration.choices,
        default=Duration.MONTH,
    )
    custom_duration_days = models.PositiveSmallIntegerField(blank=True, null=True)
    starts_on = models.DateField(blank=True, null=True)
    ends_on = models.DateField(blank=True, null=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    is_template = models.BooleanField(default=True)
    general_recommendations = models.TextField(blank=True)
    professional_qualified = models.BooleanField(default=False)
    source_program = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="derived_programs",
        blank=True,
        null=True,
    )
    snapshot_for_member = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="nutrition_program_snapshots",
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
                fields=["establishment", "status", "is_template"],
                name="nutrition_program_scope_idx",
            ),
            models.Index(
                fields=["member", "status", "starts_on"],
                name="nutrition_program_member_idx",
            ),
        ]
    def clean(self):
        if self.establishment_id and self.organization_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError({"establishment": "Organisation incohérente."})
        if self.coach_id and self.organization_id:
            if self.coach.organization_id != self.organization_id:
                raise ValidationError({"coach": "Organisation incohérente."})
        if self.member_id and self.organization_id:
            if self.member.organization_id != self.organization_id:
                raise ValidationError({"member": "Organisation incohérente."})
        if self.goal == self.Goal.CUSTOM and not self.custom_goal.strip():
            raise ValidationError({"custom_goal": "Un objectif personnalisé est requis."})
        if self.goal != self.Goal.CUSTOM and self.custom_goal:
            raise ValidationError({"custom_goal": "Objectif personnalisé réservé à CUSTOM."})
        if self.duration == self.Duration.CUSTOM and not self.custom_duration_days:
            raise ValidationError({"custom_duration_days": "Précisez la durée personnalisée."})
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({"ends_on": "La fin doit suivre le début."})
        if self.is_template and self.member_id:
            raise ValidationError({"member": "Un modèle réutilisable n'est pas lié à un membre."})
        if self.snapshot_for_member_id and self.member_id != self.snapshot_for_member_id:
            raise ValidationError({"snapshot_for_member": "Le membre du snapshot doit correspondre au programme."})


class NutritionWeek(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    program = models.ForeignKey(
        NutritionProgram,
        on_delete=models.CASCADE,
        related_name="weeks",
    )
    week_number = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=160, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["week_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "week_number"],
                name="nutrition_week_unique",
            ),
            models.CheckConstraint(
                condition=Q(week_number__gte=1),
                name="nutrition_week_positive",
            ),
        ]


class NutritionDay(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    week = models.ForeignKey(
        NutritionWeek,
        on_delete=models.CASCADE,
        related_name="days",
    )
    day_number = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["day_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["week", "day_number"],
                name="nutrition_day_unique",
            ),
            models.CheckConstraint(
                condition=Q(day_number__gte=1, day_number__lte=7),
                name="nutrition_day_in_week_valid",
            ),
        ]


class NutritionMeal(models.Model):
    class Kind(models.TextChoices):
        BREAKFAST = "BREAKFAST", "Petit-déjeuner"
        MORNING_SNACK = "MORNING_SNACK", "Collation matinale"
        LUNCH = "LUNCH", "Déjeuner"
        AFTERNOON_SNACK = "AFTERNOON_SNACK", "Collation après-midi"
        DINNER = "DINNER", "Dîner"
        NIGHT_SNACK = "NIGHT_SNACK", "Collation nocturne"
        CUSTOM = "CUSTOM", "Personnalisé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    day = models.ForeignKey(
        NutritionDay,
        on_delete=models.CASCADE,
        related_name="meals",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    name = models.CharField(max_length=160)
    recommended_time = models.TimeField(blank=True, null=True)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    comments = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["position", "recommended_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["day", "position"],
                name="nutrition_meal_position_unique",
            ),
        ]


class MealFood(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    meal = models.ForeignKey(
        NutritionMeal,
        on_delete=models.CASCADE,
        related_name="foods",
    )
    food = models.ForeignKey(
        Food,
        on_delete=models.PROTECT,
        related_name="planned_meals",
        blank=True,
        null=True,
    )
    name_snapshot = models.CharField(max_length=160)
    quantity = models.DecimalField(max_digits=9, decimal_places=3)
    unit = models.CharField(max_length=12, choices=Food.Unit.choices)
    calories_kcal = models.DecimalField(max_digits=9, decimal_places=2, blank=True, null=True)
    protein_g = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True)
    carbohydrates_g = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True)
    fat_g = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True)
    fiber_g = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True)
    comments = models.CharField(max_length=400, blank=True)
    position = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["meal", "position"],
                name="nutrition_meal_food_position_unique",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="nutrition_meal_food_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(calories_kcal__isnull=True) | Q(calories_kcal__gte=0),
                name="nutrition_meal_food_calories_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(fiber_g__isnull=True) | Q(fiber_g__gte=0),
                name="nutrition_meal_food_fiber_nonnegative",
            ),
        ]

    def clean(self):
        if not self.name_snapshot.strip() and self.food_id:
            self.name_snapshot = self.food.name
        if self.food_id and self.meal_id:
            food_org = self.food.organization_id
            program_org = self.meal.day.week.program.organization_id
            if food_org is not None and food_org != program_org:
                raise ValidationError({"food": "Cet aliment appartient à une autre organisation."})
            if (
                self.food.establishment_id
                and self.food.establishment_id
                != self.meal.day.week.program.establishment_id
            ):
                raise ValidationError({"food": "Cet aliment appartient à un autre établissement."})


class MealFoodAlternative(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    meal_food = models.ForeignKey(
        MealFood,
        on_delete=models.CASCADE,
        related_name="alternatives",
    )
    food = models.ForeignKey(
        Food,
        on_delete=models.PROTECT,
        related_name="meal_alternatives",
        blank=True,
        null=True,
    )
    name = models.CharField(max_length=160)
    quantity = models.DecimalField(max_digits=9, decimal_places=3, blank=True, null=True)
    unit = models.CharField(max_length=12, choices=Food.Unit.choices, blank=True)
    instructions = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__isnull=True) | Q(quantity__gt=0),
                name="nutrition_alternative_quantity_positive",
            ),
        ]


class NutritionAssignment(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        ACTIVE = "ACTIVE", "Actif"
        PAUSED = "PAUSED", "En pause"
        COMPLETED = "COMPLETED", "Terminé"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="nutrition_assignments",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="nutrition_assignments",
    )
    member = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="nutrition_assignments",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="nutrition_assignments",
    )
    source_program = models.ForeignKey(
        NutritionProgram,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    snapshot_program = models.ForeignKey(
        NutritionProgram,
        on_delete=models.PROTECT,
        related_name="snapshot_assignments",
    )
    starts_on = models.DateField()
    ends_on = models.DateField(blank=True, null=True)
    individual_goal = models.CharField(max_length=300, blank=True)
    observations = models.TextField(blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-starts_on", "-created_at"]
        indexes = [
            models.Index(
                fields=["establishment", "member", "status"],
                name="nutrition_assign_member_idx",
            ),
        ]

    def clean(self):
        if self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({"ends_on": "La fin doit suivre le début."})
        if self.organization_id and self.member_id:
            if self.member.organization_id != self.organization_id:
                raise ValidationError({"member": "Organisation incohérente."})
        if self.organization_id and self.establishment_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError({"establishment": "Organisation incohérente."})
        if self.coach_id and self.organization_id:
            if self.coach.organization_id != self.organization_id:
                raise ValidationError({"coach": "Organisation incohérente."})


class FoodDiaryEntry(models.Model):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Prévu"
        COMPLETED = "COMPLETED", "Réalisé"
        PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED", "Partiellement réalisé"
        SKIPPED = "SKIPPED", "Non réalisé"
        NOT_REPORTED = "NOT_REPORTED", "Non renseigné"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="food_diary_entries",
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.PROTECT,
        related_name="food_diary_entries",
    )
    member = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="food_diary_entries",
    )
    assignment = models.ForeignKey(
        NutritionAssignment,
        on_delete=models.PROTECT,
        related_name="diary_entries",
        blank=True,
        null=True,
    )
    planned_meal = models.ForeignKey(
        NutritionMeal,
        on_delete=models.PROTECT,
        related_name="diary_entries",
        blank=True,
        null=True,
    )
    consumed_at = models.DateTimeField(blank=True, null=True)
    meal_date = models.DateField()
    meal_name = models.CharField(max_length=160, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NOT_REPORTED,
        db_index=True,
    )
    member_comment = models.TextField(blank=True)
    coach_observation = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="food_diary_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-consumed_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["establishment", "member", "-consumed_at"],
                name="food_diary_member_date_idx",
            ),
        ]

    def clean(self):
        if self.organization_id and self.member_id:
            if self.member.organization_id != self.organization_id:
                raise ValidationError({"member": "Organisation incohérente."})
        if self.establishment_id and self.organization_id:
            if self.establishment.organization_id != self.organization_id:
                raise ValidationError({"establishment": "Organisation incohérente."})
        if self.planned_meal_id and self.assignment_id:
            if (
                self.planned_meal.day.week.program_id
                != self.assignment.snapshot_program_id
            ):
                raise ValidationError({"planned_meal": "Ce repas n'appartient pas au programme attribué."})


class FoodDiaryItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entry = models.ForeignKey(
        FoodDiaryEntry,
        on_delete=models.CASCADE,
        related_name="items",
    )
    food = models.ForeignKey(
        Food,
        on_delete=models.PROTECT,
        related_name="diary_items",
        blank=True,
        null=True,
    )
    name = models.CharField(max_length=160)
    actual_quantity = models.DecimalField(
        max_digits=9,
        decimal_places=3,
        blank=True,
        null=True,
    )
    unit = models.CharField(max_length=12, choices=Food.Unit.choices, blank=True)
    comment = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(actual_quantity__isnull=True) | Q(actual_quantity__gt=0),
                name="food_diary_quantity_positive",
            ),
        ]


class NutritionReview(models.Model):
    class Period(models.TextChoices):
        WEEKLY = "WEEKLY", "Hebdomadaire"
        MONTHLY = "MONTHLY", "Mensuel"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.ForeignKey(
        NutritionAssignment,
        on_delete=models.PROTECT,
        related_name="reviews",
    )
    coach = models.ForeignKey(
        "training.CoachProfile",
        on_delete=models.PROTECT,
        related_name="nutrition_reviews",
    )
    period = models.CharField(max_length=8, choices=Period.choices)
    period_start = models.DateField()
    period_end = models.DateField()
    completed_meals = models.PositiveSmallIntegerField(default=0)
    partial_meals = models.PositiveSmallIntegerField(default=0)
    skipped_meals = models.PositiveSmallIntegerField(default=0)
    member_comment = models.TextField(blank=True)
    coach_observation = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_end", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(period_end__gte=models.F("period_start")),
                name="nutrition_review_period_valid",
            ),
        ]

    def clean(self):
        if self.coach_id and self.assignment_id:
            if self.coach_id != self.assignment.coach_id:
                raise ValidationError({"coach": "Le bilan doit être rédigé par le coach responsable."})

