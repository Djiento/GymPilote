from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ClientViewSet,
    EmergencyContactDetailView,
    EmergencyContactListView,
)


router = DefaultRouter()
router.register("clients", ClientViewSet, basename="client")

urlpatterns = [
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
