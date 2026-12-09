from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AccessAttemptViewSet, AccessPolicyView, AttendanceViewSet


router = DefaultRouter()
router.register(
    "attendance/access-attempts",
    AccessAttemptViewSet,
    basename="attendance-access-attempt",
)
router.register("attendance", AttendanceViewSet, basename="attendance")

urlpatterns = [
    path("attendance/policy/", AccessPolicyView.as_view(), name="attendance-policy"),
    path("", include(router.urls)),
]
