
from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (
    EstablishmentInvitationRevokeView,
    EstablishmentInvitationsView,
    EstablishmentMemberDetailView,
    EstablishmentMembersView,
    EstablishmentViewSet,
)

router = DefaultRouter()
router.register(
    "establishments",
    EstablishmentViewSet,
    basename="establishment",
)

urlpatterns = [
    path(
        "establishments/<uuid:establishment_id>/members/",
        EstablishmentMembersView.as_view(),
        name="establishment-members",
    ),
    path(
        "establishments/<uuid:establishment_id>/members/<uuid:member_id>/",
        EstablishmentMemberDetailView.as_view(),
        name="establishment-member-detail",
    ),
    path(
        "establishments/<uuid:establishment_id>/invitations/",
        EstablishmentInvitationsView.as_view(),
        name="establishment-invitations",
    ),
    path(
        "establishments/<uuid:establishment_id>/invitations/"
        "<uuid:invitation_id>/revoke/",
        EstablishmentInvitationRevokeView.as_view(),
        name="establishment-invitation-revoke",
    ),
] + router.urls