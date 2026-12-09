from django.contrib import admin

from .models import (
    CoachAvailability,
    CoachAvailabilityException,
    CoachEstablishment,
    CoachMemberLink,
    CoachProfile,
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
    TrainingAssignmentEvent,
    TrainingAuditEvent,
    TrainingProgram,
    TrainingProgramDay,
    TrainingProgramExercise,
    TrainingSession,
    WorkoutExerciseLog,
    WorkoutCorrection,
    WorkoutLog,
    WorkoutSetLog,
)


@admin.register(CoachProfile)
class CoachProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "is_active", "is_nutrition_professional")
    list_filter = ("is_active", "is_nutrition_professional")
    search_fields = ("user__email", "user__first_name", "user__last_name", "professional_phone")
    raw_id_fields = ("organization", "user")
    filter_horizontal = ("specialties",)


@admin.register(TrainingProgram)
class TrainingProgramAdmin(admin.ModelAdmin):
    list_display = ("name", "establishment", "coach", "goal", "status", "version")
    list_filter = ("status", "goal", "level")
    search_fields = ("name", "coach__user__email")
    raw_id_fields = ("organization", "establishment", "coach", "source_program", "snapshot_for_client")


@admin.register(NutritionProgram)
class NutritionProgramAdmin(admin.ModelAdmin):
    list_display = ("name", "establishment", "coach", "goal", "status", "is_template", "version")
    list_filter = ("status", "goal", "is_template", "professional_qualified")
    search_fields = ("name", "coach__user__email", "member__code")
    raw_id_fields = ("organization", "establishment", "coach", "member", "source_program", "snapshot_for_member")


@admin.register(TrainingSession)
class TrainingSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "establishment", "coach", "starts_at", "ends_at", "status")
    list_filter = ("status", "kind", "establishment")
    search_fields = ("title", "coach__user__email", "room")
    raw_id_fields = ("organization", "establishment", "coach")


@admin.register(WorkoutLog)
class WorkoutLogAdmin(admin.ModelAdmin):
    list_display = ("client", "establishment", "coach", "performed_at", "status")
    list_filter = ("status", "establishment")
    raw_id_fields = ("organization", "establishment", "client", "coach", "assignment", "scheduled_session", "created_by")


@admin.register(FoodDiaryEntry)
class FoodDiaryEntryAdmin(admin.ModelAdmin):
    list_display = ("member", "establishment", "meal_date", "status", "recorded_by")
    list_filter = ("status", "establishment")
    raw_id_fields = ("organization", "establishment", "member", "assignment", "planned_meal", "recorded_by")


@admin.register(ProgressAssessment)
class ProgressAssessmentAdmin(admin.ModelAdmin):
    list_display = ("client", "establishment", "coach", "measured_at", "body_weight_kg")
    list_filter = ("establishment",)
    raw_id_fields = ("organization", "establishment", "client", "coach")


admin.site.register([
    CoachAvailability,
    CoachAvailabilityException,
    CoachEstablishment,
    CoachMemberLink,
    CoachSpecialty,
    Exercise,
    Food,
    FoodDiaryItem,
    MealFood,
    MealFoodAlternative,
    NutritionAssignment,
    NutritionDay,
    NutritionMeal,
    NutritionReview,
    NutritionWeek,
    ProgressGoal,
    SessionRegistration,
    TrainingAssignment,
    TrainingAssignmentEvent,
    TrainingAuditEvent,
    TrainingProgramDay,
    TrainingProgramExercise,
    WorkoutCorrection,
    WorkoutExerciseLog,
    WorkoutSetLog,
])
