from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CoachSpecialtyViewSet,
    CoachViewSet,
    ExerciseViewSet,
    FoodDiaryDetailView,
    FoodViewSet,
    MemberAssessmentsView,
    MemberFoodDiaryView,
    MemberGoalsView,
    MemberNutritionProgressView,
    MemberNutritionReviewsView,
    MemberNutritionSummaryView,
    MemberProgressView,
    NutritionAssignmentViewSet,
    NutritionAssignmentActionsView,
    NutritionProgramViewSet,
    ProgressGoalDetailView,
    TrainingAssignmentActionsView,
    TrainingAssignmentViewSet,
    TrainingDashboardView,
    TrainingProgramViewSet,
    TrainingReportsView,
    TrainingSessionViewSet,
    WorkoutViewSet,
)


router = DefaultRouter()
router.register("coaches", CoachViewSet, basename="training-coach")
router.register("coach-specialties", CoachSpecialtyViewSet, basename="training-coach-specialty")
router.register("exercises", ExerciseViewSet, basename="training-exercise")
router.register("programs", TrainingProgramViewSet, basename="training-program")
router.register("assignments", TrainingAssignmentViewSet, basename="training-assignment")
router.register("sessions", TrainingSessionViewSet, basename="training-session")
router.register("workouts", WorkoutViewSet, basename="training-workout")
router.register("foods", FoodViewSet, basename="training-food")
router.register("nutrition-programs", NutritionProgramViewSet, basename="nutrition-program")
router.register("nutrition-assignments", NutritionAssignmentViewSet, basename="nutrition-assignment")

urlpatterns = [
    path("", include(router.urls)),
    path("members/<uuid:member_id>/progress/", MemberProgressView.as_view(), name="member-training-progress"),
    path("members/<uuid:member_id>/assessments/", MemberAssessmentsView.as_view(), name="member-assessments"),
    path("members/<uuid:member_id>/goals/", MemberGoalsView.as_view(), name="member-training-goals"),
    path("goals/<uuid:pk>/", ProgressGoalDetailView.as_view(), name="training-goal-detail"),
    path("members/<uuid:member_id>/food-diary/", MemberFoodDiaryView.as_view(), name="member-food-diary"),
    path("food-diary/<uuid:pk>/", FoodDiaryDetailView.as_view(), name="food-diary-detail"),
    path("members/<uuid:member_id>/nutrition-progress/", MemberNutritionProgressView.as_view(), name="member-nutrition-progress"),
    path("members/<uuid:member_id>/nutrition-summary/", MemberNutritionSummaryView.as_view(), name="member-nutrition-summary"),
    path("members/<uuid:member_id>/nutrition-reviews/", MemberNutritionReviewsView.as_view(), name="member-nutrition-reviews"),
    path("training-assignments/<uuid:pk>/<str:action_name>/", TrainingAssignmentActionsView.as_view(), name="training-assignment-action"),
    path("dashboard/", TrainingDashboardView.as_view(), name="training-dashboard"),
    path("reports/", TrainingReportsView.as_view(), name="training-reports"),
]
