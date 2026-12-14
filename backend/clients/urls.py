from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ClientViewSet,
    EmergencyContactDetailView,
    EmergencyContactListView,
)
from .portal_views import (
    PortalAttendanceListView,
    PortalBookingCancelView,
    PortalBookingCreateView,
    PortalBookingListView,
    PortalDashboardView,
    PortalNutritionAssignmentListView,
    PortalNutritionDiaryListView,
    PortalPaymentDetailView,
    PortalPaymentListView,
    PortalProfileView,
    PortalSubscriptionDetailView,
    PortalSubscriptionListView,
    PortalTrainingAssignmentListView,
    PortalWorkoutListView,
    ClientPortalInvitationView,
)


router = DefaultRouter()
router.register("clients", ClientViewSet, basename="client")

urlpatterns = [
    path("clients/<uuid:client_id>/portal-invitation/", ClientPortalInvitationView.as_view(), name="client-portal-invitation"),
    path("portal/dashboard/", PortalDashboardView.as_view(), name="client-portal-dashboard"),
    path("portal/profile/", PortalProfileView.as_view(), name="client-portal-profile"),
    path("portal/subscriptions/", PortalSubscriptionListView.as_view(), name="client-portal-subscriptions"),
    path("portal/subscriptions/<uuid:pk>/", PortalSubscriptionDetailView.as_view(), name="client-portal-subscription-detail"),
    path("portal/payments/", PortalPaymentListView.as_view(), name="client-portal-payments"),
    path("portal/payments/<uuid:pk>/", PortalPaymentDetailView.as_view(), name="client-portal-payment-detail"),
    path("portal/attendance/", PortalAttendanceListView.as_view(), name="client-portal-attendance"),
    path("portal/bookings/", PortalBookingListView.as_view(), name="client-portal-bookings"),
    path("portal/bookings/create/", PortalBookingCreateView.as_view(), name="client-portal-booking-create"),
    path("portal/bookings/<uuid:session_id>/cancel/", PortalBookingCancelView.as_view(), name="client-portal-booking-cancel"),
    path("portal/training/assignments/", PortalTrainingAssignmentListView.as_view(), name="client-portal-training-assignments"),
    path("portal/training/workouts/", PortalWorkoutListView.as_view(), name="client-portal-workouts"),
    path("portal/nutrition/assignments/", PortalNutritionAssignmentListView.as_view(), name="client-portal-nutrition-assignments"),
    path("portal/nutrition/diary/", PortalNutritionDiaryListView.as_view(), name="client-portal-nutrition-diary"),
    path(
        "clients/<uuid:client_id>/emergency-contacts/",
        EmergencyContactListView.as_view(),
        name="client-emergency-contacts",
    ),
    path(
        "clients/<uuid:client_id>/emergency-contacts/<uuid:contact_id>/",
        EmergencyContactDetailView.as_view(),
        name="client-emergency-contact-detail",
    ),
    path("", include(router.urls)),
]
