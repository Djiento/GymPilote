from rest_framework import serializers

from .models import (
    CoachAvailability,
    CoachAvailabilityException,
    CoachProfile,
    CoachMemberLink,
    CoachSpecialty,
    Exercise,
    Food,
    FoodDiaryEntry,
    FoodDiaryItem,
    MealFood,
    MealFoodAlternative,
    NutritionAssignment,
    NutritionDay,
    NutritionMeal,
    NutritionProgram,
    NutritionReview,
    NutritionWeek,
    ProgressAssessment,
    ProgressGoal,
    SessionRegistration,
    TrainingAssignment,
    TrainingProgram,
    TrainingProgramDay,
    TrainingProgramExercise,
    TrainingSession,
    WorkoutExerciseLog,
    WorkoutLog,
    WorkoutSetLog,
)


class CoachSpecialtySerializer(serializers.ModelSerializer):
    class Meta:
        model = CoachSpecialty
        fields = ["id", "organization", "name", "is_active"]
        read_only_fields = ["id"]

    def validate_days(self, value):
        numbers = [day["day_number"] for day in value]
        if len(numbers) != len(set(numbers)):
            raise serializers.ValidationError("Un jour ne peut apparaître qu'une fois par semaine.")
        return value


class CoachAvailabilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = CoachAvailability
        fields = ["id", "establishment", "weekday", "start_time", "end_time", "is_available"]
        read_only_fields = ["id", "establishment"]


class CoachAvailabilityExceptionSerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(write_only=True)

    class Meta:
        model = CoachAvailabilityException
        fields = [
            "id", "establishment", "establishment_id", "starts_at", "ends_at",
            "kind", "reason", "created_by", "created_at",
        ]
        read_only_fields = ["id", "establishment", "created_by", "created_at"]


class CoachMemberLinkSerializer(serializers.ModelSerializer):
    coach_name = serializers.CharField(source="coach.user.email", read_only=True)
    member_name = serializers.CharField(source="client.code", read_only=True)

    class Meta:
        model = CoachMemberLink
        fields = [
            "id", "coach", "coach_name", "client", "member_name",
            "establishment", "status", "is_active", "started_at",
            "ended_at", "reason", "created_at",
        ]
        read_only_fields = [
            "id", "coach", "client", "establishment", "started_at",
            "ended_at", "created_at",
        ]


class CoachProfileSerializer(serializers.ModelSerializer):
    establishment_ids = serializers.ListField(
        child=serializers.UUIDField(), write_only=True, required=False
    )
    specialty_ids = serializers.ListField(
        child=serializers.UUIDField(), write_only=True, required=False
    )

    class Meta:
        model = CoachProfile
        fields = [
            "id", "organization", "user", "establishment_ids", "specialty_ids",
            "specialties", "bio", "certifications", "experience_years",
            "professional_phone", "nutrition_qualification",
            "is_nutrition_professional", "photo", "is_active", "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "organization", "specialties", "created_at", "updated_at"]


class ExerciseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Exercise
        fields = "__all__"
        read_only_fields = ["id", "organization", "created_at", "updated_at"]

    def validate_secondary_muscle_groups(self, value):
        allowed = set(Exercise.MuscleGroup.values)
        if not isinstance(value, list) or set(value) - allowed:
            raise serializers.ValidationError("Un ou plusieurs groupes musculaires sont invalides.")
        return value


class TrainingProgramExerciseInputSerializer(serializers.Serializer):
    exercise_id = serializers.UUIDField()
    position = serializers.IntegerField(min_value=1)
    sets = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    repetitions = serializers.CharField(max_length=60, required=False, allow_blank=True)
    target_load_kg = serializers.DecimalField(max_digits=7, decimal_places=2, required=False, allow_null=True)
    duration_seconds = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    distance_meters = serializers.DecimalField(max_digits=9, decimal_places=2, required=False, allow_null=True)
    rest_seconds = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    instructions = serializers.CharField(required=False, allow_blank=True)


class TrainingProgramDayInputSerializer(serializers.Serializer):
    week_number = serializers.IntegerField(min_value=1)
    day_number = serializers.IntegerField(min_value=1, max_value=7)
    title = serializers.CharField(max_length=160, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    exercises = TrainingProgramExerciseInputSerializer(many=True, required=False)

    def validate_exercises(self, value):
        positions = [item["position"] for item in value]
        if len(positions) != len(set(positions)):
            raise serializers.ValidationError("Les positions d'exercices doivent être uniques par jour.")
        return value


class TrainingProgramExerciseSerializer(serializers.ModelSerializer):
    exercise_name = serializers.CharField(source="exercise.name", read_only=True)

    class Meta:
        model = TrainingProgramExercise
        fields = "__all__"
        read_only_fields = [
            "id", "day", "exercise",
            "snapshot_name", "snapshot_description",
            "snapshot_primary_muscle_group", "snapshot_exercise_type",
            "snapshot_difficulty", "snapshot_equipment",
            "snapshot_instructions", "snapshot_safety_tips",
        ]


class TrainingProgramDaySerializer(serializers.ModelSerializer):
    exercises = TrainingProgramExerciseSerializer(many=True, read_only=True)

    class Meta:
        model = TrainingProgramDay
        fields = ["id", "week_number", "day_number", "title", "notes", "exercises"]


class TrainingProgramSerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(write_only=True, required=False)
    coach_id = serializers.UUIDField(write_only=True, required=False)
    days = TrainingProgramDayInputSerializer(many=True, required=False)
    program_days = TrainingProgramDaySerializer(source="days", many=True, read_only=True)

    class Meta:
        model = TrainingProgram
        fields = [
            "id", "organization", "establishment", "establishment_id", "coach",
            "coach_id", "name", "description", "goal", "custom_goal", "level",
            "duration_weeks", "status", "source_program", "snapshot_for_client",
            "version", "days", "program_days", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "organization", "establishment", "coach", "source_program",
            "snapshot_for_client", "version", "program_days", "created_at", "updated_at",
        ]

    def validate_days(self, value):
        keys = [(item["week_number"], item["day_number"]) for item in value]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError("Un jour ne peut apparaître qu'une fois par semaine.")
        return value


class TrainingAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrainingAssignment
        fields = "__all__"
        read_only_fields = [
            "id", "organization", "snapshot_program", "created_at", "updated_at",
        ]

    def validate_weeks(self, value):
        numbers = [week["week_number"] for week in value]
        if len(numbers) != len(set(numbers)):
            raise serializers.ValidationError("Le numéro de semaine doit être unique.")
        return value


class TrainingAssignmentCreateSerializer(serializers.Serializer):
    program_id = serializers.UUIDField()
    client_id = serializers.UUIDField()
    coach_id = serializers.UUIDField()
    start_date = serializers.DateField(required=False)
    planned_end_date = serializers.DateField(required=False, allow_null=True)
    individual_goal = serializers.CharField(required=False, allow_blank=True)
    comments = serializers.CharField(required=False, allow_blank=True)


class SessionRegistrationSerializer(serializers.ModelSerializer):
    client_name = serializers.SerializerMethodField()
    client_code = serializers.CharField(source="client.code", read_only=True)

    def get_client_name(self, obj):
        return f"{obj.client.first_name} {obj.client.last_name}".strip()

    class Meta:
        model = SessionRegistration
        fields = [
            "id", "session", "client", "client_name", "client_code", "status",
            "waitlist_position", "attendance", "registered_at", "cancelled_at",
        ]
        read_only_fields = fields


class TrainingSessionSerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(write_only=True, required=False)
    coach_id = serializers.UUIDField(write_only=True, required=False)

    class Meta:
        model = TrainingSession
        fields = "__all__"
        read_only_fields = [
            "id", "organization", "establishment", "coach", "created_at", "updated_at",
        ]


class TrainingSessionMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrainingSession
        fields = [
            "id", "establishment", "kind", "title", "description", "starts_at",
            "ends_at", "capacity", "room", "status",
        ]
        read_only_fields = fields



class WorkoutSetLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkoutSetLog
        fields = "__all__"
        read_only_fields = ["id", "workout_exercise"]


class WorkoutSetInputSerializer(serializers.Serializer):
    set_number = serializers.IntegerField(min_value=1)
    repetitions = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    load_kg = serializers.DecimalField(max_digits=7, decimal_places=2, required=False, allow_null=True)
    duration_seconds = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    distance_meters = serializers.DecimalField(max_digits=9, decimal_places=2, required=False, allow_null=True)
    rest_seconds = serializers.IntegerField(min_value=0, required=False, allow_null=True)


class WorkoutExerciseInputSerializer(serializers.Serializer):
    exercise_id = serializers.UUIDField()
    position = serializers.IntegerField(min_value=1)
    planned_exercise_id = serializers.UUIDField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    sets = WorkoutSetInputSerializer(many=True, required=False)


class WorkoutExerciseLogSerializer(serializers.ModelSerializer):
    sets = WorkoutSetLogSerializer(many=True, required=False)

    class Meta:
        model = WorkoutExerciseLog
        fields = ["id", "workout", "exercise", "position", "planned_exercise", "notes", "sets"]
        read_only_fields = ["id", "workout"]


class WorkoutLogSerializer(serializers.ModelSerializer):
    exercises = WorkoutExerciseLogSerializer(many=True, required=False)

    class Meta:
        model = WorkoutLog
        fields = "__all__"
        read_only_fields = [
            "id", "organization", "establishment", "client", "created_by",
            "created_at", "updated_at",
        ]


class WorkoutCreateSerializer(serializers.Serializer):
    client_id = serializers.UUIDField()
    establishment_id = serializers.UUIDField()
    coach_id = serializers.UUIDField(required=False, allow_null=True)
    assignment_id = serializers.UUIDField(required=False, allow_null=True)
    scheduled_session_id = serializers.UUIDField(required=False, allow_null=True)
    performed_at = serializers.DateTimeField()
    perceived_difficulty = serializers.IntegerField(min_value=1, max_value=10, required=False, allow_null=True)
    coach_comment = serializers.CharField(required=False, allow_blank=True)
    member_comment = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=WorkoutLog.Status.choices, required=False)
    exercises = WorkoutExerciseInputSerializer(many=True, required=False)



class ProgressAssessmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProgressAssessment
        fields = "__all__"
        read_only_fields = ["id", "organization", "client", "created_at"]


class ProgressGoalSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProgressGoal
        fields = "__all__"
        read_only_fields = [
            "id", "organization", "establishment", "client", "coach",
            "created_at", "updated_at",
        ]


class FoodSerializer(serializers.ModelSerializer):
    class Meta:
        model = Food
        fields = "__all__"
        read_only_fields = ["id", "organization", "establishment", "created_at", "updated_at"]

    def validate_fiber_g(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError("La valeur des fibres ne peut pas être négative.")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        has_values = any(
            attrs.get(field, getattr(self.instance, field, None)) is not None
            for field in ("calories_kcal", "protein_g", "carbohydrates_g", "fat_g", "fiber_g")
        )
        reference_quantity = attrs.get(
            "reference_quantity",
            getattr(self.instance, "reference_quantity", None),
        )
        reference_unit = attrs.get(
            "reference_unit",
            getattr(self.instance, "reference_unit", ""),
        )
        if has_values and (not reference_quantity or not reference_unit):
            raise serializers.ValidationError({
                "reference_quantity": "Une quantité et son unité de référence sont requises."
            })
        return attrs


class MealFoodAlternativeSerializer(serializers.ModelSerializer):
    class Meta:
        model = MealFoodAlternative
        fields = ["id", "food", "name", "quantity", "unit", "instructions"]
        read_only_fields = ["id"]


class MealFoodSerializer(serializers.ModelSerializer):
    alternatives = MealFoodAlternativeSerializer(many=True, required=False)

    class Meta:
        model = MealFood
        fields = [
            "id", "food", "name_snapshot", "quantity", "unit", "calories_kcal",
            "protein_g", "carbohydrates_g", "fat_g", "fiber_g", "comments", "position",
            "alternatives",
        ]
        read_only_fields = ["id"]


class NutritionMealSerializer(serializers.ModelSerializer):
    foods = MealFoodSerializer(many=True, required=False)

    class Meta:
        model = NutritionMeal
        fields = [
            "id", "kind", "name", "recommended_time", "description",
            "instructions", "comments", "position", "foods",
        ]
        read_only_fields = ["id"]

    def validate_foods(self, value):
        positions = [item["position"] for item in value]
        if len(positions) != len(set(positions)):
            raise serializers.ValidationError("La position d'un aliment doit être unique dans le repas.")
        return value


class NutritionDaySerializer(serializers.ModelSerializer):
    meals = NutritionMealSerializer(many=True, required=False)

    class Meta:
        model = NutritionDay
        fields = ["id", "day_number", "title", "notes", "meals"]
        read_only_fields = ["id"]

    def validate_meals(self, value):
        positions = [item["position"] for item in value]
        if len(positions) != len(set(positions)):
            raise serializers.ValidationError("La position d'un repas doit être unique dans la journée.")
        return value


class NutritionWeekSerializer(serializers.ModelSerializer):
    days = NutritionDaySerializer(many=True, required=False)

    class Meta:
        model = NutritionWeek
        fields = ["id", "week_number", "title", "notes", "days"]
        read_only_fields = ["id"]


class NutritionProgramSerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(write_only=True, required=False)
    coach_id = serializers.UUIDField(write_only=True, required=False)
    weeks = NutritionWeekSerializer(many=True, required=False)
    nutrition_weeks = NutritionWeekSerializer(source="weeks", many=True, read_only=True)

    class Meta:
        model = NutritionProgram
        fields = [
            "id", "organization", "establishment", "establishment_id", "coach",
            "coach_id", "member", "name", "description", "goal", "custom_goal",
            "duration", "custom_duration_days", "starts_on", "ends_on", "status",
            "is_template", "general_recommendations", "professional_qualified",
            "source_program", "snapshot_for_member", "version", "weeks",
            "nutrition_weeks", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "organization", "establishment", "coach", "member",
            "professional_qualified", "source_program", "snapshot_for_member",
            "version", "nutrition_weeks", "created_at", "updated_at",
        ]


class NutritionAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = NutritionAssignment
        fields = "__all__"
        read_only_fields = [
            "id", "organization", "snapshot_program", "created_at", "updated_at",
        ]


class NutritionAssignmentCreateSerializer(serializers.Serializer):
    member_id = serializers.UUIDField()
    coach_id = serializers.UUIDField()
    starts_on = serializers.DateField(required=False)
    ends_on = serializers.DateField(required=False, allow_null=True)
    individual_goal = serializers.CharField(required=False, allow_blank=True)
    observations = serializers.CharField(required=False, allow_blank=True)


class FoodDiaryItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = FoodDiaryItem
        fields = ["id", "food", "name", "actual_quantity", "unit", "comment"]
        read_only_fields = ["id"]


class FoodDiaryCreateSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    assignment_id = serializers.UUIDField(required=False, allow_null=True)
    planned_meal_id = serializers.UUIDField(required=False, allow_null=True)
    consumed_at = serializers.DateTimeField(required=False, allow_null=True)
    meal_date = serializers.DateField()
    meal_name = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=FoodDiaryEntry.Status.choices, required=False)
    member_comment = serializers.CharField(required=False, allow_blank=True)
    coach_observation = serializers.CharField(required=False, allow_blank=True)
    items = FoodDiaryItemSerializer(many=True, required=False)


class FoodDiaryEntrySerializer(serializers.ModelSerializer):
    items = FoodDiaryItemSerializer(many=True, required=False)

    class Meta:
        model = FoodDiaryEntry
        fields = "__all__"
        read_only_fields = [
            "id", "organization", "establishment", "member", "recorded_by",
            "created_at", "updated_at",
        ]


class NutritionReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = NutritionReview
        fields = "__all__"
        read_only_fields = [
            "id", "assignment", "coach", "completed_meals", "partial_meals",
            "skipped_meals", "created_at",
        ]
