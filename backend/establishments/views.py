from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from accounts.permissions import (
    can_assign_role,
    can_manage_membership,
    has_establishment_permission,
)
from accounts.roles import role_code_for_group, role_group_name
from organizations.models import Organization
from .models import (
    Establishment,
    EstablishmentMembership,
    EstablishmentSettings,
    StaffInvitation,
)
from .permissions import EstablishmentAccessPermission
from .serializers import (
    EstablishmentMembershipCreateSerializer,
    EstablishmentMembershipSerializer,
    EstablishmentMembershipUpdateSerializer,
    EstablishmentSerializer,
    EstablishmentSettingsUpdateSerializer,
    StaffInvitationCreateSerializer,
    StaffInvitationSerializer,
)
from .services import create_staff_invitation
from accounts.services import log_user_action
from accounts.models import UserActionEvent


class EstablishmentViewSet(viewsets.ModelViewSet):
    serializer_class = EstablishmentSerializer
    permission_classes = [IsAuthenticated, EstablishmentAccessPermission]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        queryset = Establishment.objects.filter(
            Q(organization__owner=self.request.user)
            | Q(
                memberships__user=self.request.user,
                memberships__is_active=True,
                memberships__role__permissions__codename="view_establishment",
                memberships__role__permissions__content_type__app_label=(
                    "establishments"
                ),
            )
        ).select_related("organization", "settings").distinct()

        organization_id = self.request.query_params.get("organization_id")
        if organization_id:
            queryset = queryset.filter(organization_id=organization_id)

        return queryset

    def get_establishment_permission(self):
        if self.action in {"list", "retrieve"}:
            return "view_establishment"
        if self.action == "settings_detail" and self.request.method == "GET":
            return "view_establishment"
        if self.action in {"activate", "deactivate", "settings_detail"}:
            return "manage_settings"
        return "manage_establishments"

    def _get_owned_organization(self):
        organization_id = self.request.query_params.get("organization_id")
        if not organization_id:
            raise ValidationError(
                {
                    "organization_id": (
                        "Ajoutez organization_id dans les paramètres de l'URL."
                    )
                }
            )

        return get_object_or_404(
            Organization,
            id=organization_id,
            owner=self.request.user,
        )

    @transaction.atomic
    def perform_create(self, serializer):
        organization = self._get_owned_organization()
        establishment = serializer.save(organization=organization)
        EstablishmentSettings.objects.get_or_create(
            establishment=establishment
        )

    def perform_destroy(self, instance):
        raise PermissionDenied(
            "La suppression définitive est désactivée. "
            "Désactivez plutôt l'établissement."
        )

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        establishment = self.get_object()
        establishment.is_active = False
        establishment.save(update_fields=["is_active", "updated_at"])
        return Response({"detail": "Établissement désactivé."})

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        establishment = self.get_object()
        establishment.is_active = True
        establishment.save(update_fields=["is_active", "updated_at"])
        return Response({"detail": "Établissement réactivé."})

    @action(detail=True, methods=["get", "patch"], url_path="settings")
    def settings_detail(self, request, pk=None):
        establishment = self.get_object()
        settings_obj, _ = EstablishmentSettings.objects.get_or_create(
            establishment=establishment
        )

        if request.method == "GET":
            serializer = EstablishmentSettingsUpdateSerializer(
                settings_obj,
                context={"request": request},
            )
            return Response(serializer.data)

        previous_logo = settings_obj.logo
        serializer = EstablishmentSettingsUpdateSerializer(
            settings_obj,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if previous_logo and previous_logo.name != settings_obj.logo.name:
            storage = previous_logo.storage
            previous_name = previous_logo.name
            transaction.on_commit(lambda: storage.delete(previous_name))
        return Response(serializer.data)


def _get_staff_managed_establishment(request, establishment_id):
    visible_establishments = Establishment.objects.filter(
        Q(organization__owner=request.user)
        | Q(
            memberships__user=request.user,
            memberships__is_active=True,
            memberships__role__permissions__codename="view_establishment",
            memberships__role__permissions__content_type__app_label=(
                "establishments"
            ),
        )
    ).distinct()
    establishment = get_object_or_404(
        visible_establishments,
        pk=establishment_id,
    )
    if not has_establishment_permission(
        request.user,
        establishment,
        "manage_staff",
    ):
        raise PermissionDenied(
            "Vous n'êtes pas autorisé à administrer les utilisateurs."
        )
    return establishment


class EstablishmentMembersView(GenericAPIView):
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if getattr(self.request, "method", None) == "POST":
            return EstablishmentMembershipCreateSerializer
        return EstablishmentMembershipSerializer

    def get(self, request, establishment_id):
        establishment = _get_staff_managed_establishment(
            request,
            establishment_id,
        )
        memberships = (
            EstablishmentMembership.objects.filter(
                establishment=establishment
            )
            .select_related("user", "role")
            .order_by("user__email")
        )
        page = self.paginate_queryset(memberships)
        if page is not None:
            serializer = EstablishmentMembershipSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(
            EstablishmentMembershipSerializer(memberships, many=True).data
        )

    @transaction.atomic
    def post(self, request, establishment_id):
        establishment = _get_staff_managed_establishment(
            request,
            establishment_id,
        )
        serializer = EstablishmentMembershipCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role_code = serializer.validated_data["role"]
        if not can_assign_role(request.user, establishment, role_code):
            raise PermissionDenied("Vous ne pouvez pas attribuer ce rôle.")

        User = get_user_model()
        user = User.objects.filter(
            email__iexact=serializer.validated_data["email"]
        ).first()
        if user is None:
            raise ValidationError(
                {"email": "Aucun compte ne correspond à cette adresse."}
            )
        if not user.is_active:
            raise ValidationError(
                {"email": "Ce compte est désactivé."}
            )
        if user.pk == establishment.organization.owner_id:
            raise ValidationError(
                {"email": "Le propriétaire n'a pas besoin d'une affectation."}
            )

        group = get_object_or_404(Group, name=role_group_name(role_code))
        membership, created = EstablishmentMembership.objects.get_or_create(
            establishment=establishment,
            user=user,
            defaults={"role": group},
        )
        if not created:
            if membership.is_active:
                raise ValidationError(
                    {"email": "Cet utilisateur est déjà affecté."}
                )
            membership.role = group
            membership.is_active = True
            membership.save(update_fields=["role", "is_active"])
        log_user_action(
            actor=request.user,
            target_user=user,
            action=(
                UserActionEvent.Action.MEMBERSHIP_ADDED
                if created
                else UserActionEvent.Action.MEMBERSHIP_UPDATED
            ),
            organization=establishment.organization,
            establishment=establishment,
            context={"role": role_code, "is_active": membership.is_active},
        )

        return Response(
            EstablishmentMembershipSerializer(membership).data,
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )


class EstablishmentMemberDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_membership(self, request, establishment_id, member_id):
        establishment = _get_staff_managed_establishment(
            request,
            establishment_id,
        )
        membership = get_object_or_404(
            EstablishmentMembership.objects.select_related("user", "role"),
            pk=member_id,
            establishment=establishment,
        )
        if not can_manage_membership(
            request.user,
            establishment,
            membership,
        ):
            raise PermissionDenied(
                "Vous ne pouvez pas modifier ce rôle ou cette affectation."
            )
        return establishment, membership

    def get(self, request, establishment_id, member_id):
        _, membership = self._get_membership(
            request,
            establishment_id,
            member_id,
        )
        return Response(EstablishmentMembershipSerializer(membership).data)

    @transaction.atomic
    def patch(self, request, establishment_id, member_id):
        establishment, membership = self._get_membership(
            request,
            establishment_id,
            member_id,
        )
        serializer = EstablishmentMembershipUpdateSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)
        updates = serializer.validated_data
        if not updates:
            raise ValidationError("Au moins un champ doit être fourni.")

        if "role" in updates:
            role_code = updates["role"]
            if not can_assign_role(request.user, establishment, role_code):
                raise PermissionDenied("Vous ne pouvez pas attribuer ce rôle.")
            membership.role = get_object_or_404(
                Group,
                name=role_group_name(role_code),
            )
            log_user_action(
                actor=request.user,
                target_user=membership.user,
                action=UserActionEvent.Action.MEMBERSHIP_UPDATED,
                organization=establishment.organization,
                establishment=establishment,
                context={"role": role_code, "field": "role"},
            )
        if "is_active" in updates:
            if updates["is_active"] and not membership.user.is_active:
                raise ValidationError(
                    {"is_active": "Le compte utilisateur est désactivé."}
                )
            membership.is_active = updates["is_active"]
        membership.save()
        if "is_active" in updates:
            log_user_action(
                actor=request.user,
                target_user=membership.user,
                action=(
                    UserActionEvent.Action.MEMBERSHIP_ADDED
                    if updates["is_active"]
                    else UserActionEvent.Action.MEMBERSHIP_REMOVED
                ),
                organization=establishment.organization,
                establishment=establishment,
                context={"role": role_code_for_group(membership.role.name), "is_active": updates["is_active"]},
            )
        return Response(EstablishmentMembershipSerializer(membership).data)

    def delete(self, request, establishment_id, member_id):
        establishment, membership = self._get_membership(
            request,
            establishment_id,
            member_id,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        log_user_action(
            actor=request.user,
            target_user=membership.user,
            action=UserActionEvent.Action.MEMBERSHIP_REMOVED,
            organization=establishment.organization,
            establishment=establishment,
            context={"role": role_code_for_group(membership.role.name)},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class EstablishmentInvitationsView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserRateThrottle]

    def get_serializer_class(self):
        if getattr(self.request, "method", None) == "POST":
            return StaffInvitationCreateSerializer
        return StaffInvitationSerializer

    def get(self, request, establishment_id):
        establishment = _get_staff_managed_establishment(
            request,
            establishment_id,
        )
        invitations = (
            StaffInvitation.objects.filter(establishment=establishment)
            .select_related("role")
        )
        page = self.paginate_queryset(invitations)
        if page is not None:
            serializer = StaffInvitationSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(StaffInvitationSerializer(invitations, many=True).data)

    @transaction.atomic
    def post(self, request, establishment_id):
        establishment = _get_staff_managed_establishment(
            request,
            establishment_id,
        )
        serializer = StaffInvitationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role_code = serializer.validated_data["role"]
        if not can_assign_role(request.user, establishment, role_code):
            raise PermissionDenied("Vous ne pouvez pas attribuer ce rôle.")

        invitation = create_staff_invitation(
            establishment=establishment,
            email=serializer.validated_data["email"],
            first_name=serializer.validated_data.get("first_name", ""),
            last_name=serializer.validated_data.get("last_name", ""),
            role=get_object_or_404(Group, name=role_group_name(role_code)),
            invited_by=request.user,
        )
        invited_user = get_user_model().objects.filter(email__iexact=invitation.email).first()
        log_user_action(
            actor=request.user,
            target_user=invited_user,
            action=UserActionEvent.Action.INVITATION_SENT,
            organization=establishment.organization,
            establishment=establishment,
            context={"role": role_code, "expires_at": invitation.expires_at.isoformat()},
        )
        return Response(
            StaffInvitationSerializer(invitation).data,
            status=status.HTTP_201_CREATED,
        )


class EstablishmentInvitationRevokeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, establishment_id, invitation_id):
        establishment = _get_staff_managed_establishment(
            request,
            establishment_id,
        )
        invitation = get_object_or_404(
            StaffInvitation,
            pk=invitation_id,
            establishment=establishment,
            accepted_at__isnull=True,
            revoked_at__isnull=True,
        )
        invitation.revoked_at = timezone.now()
        invitation.save(update_fields=["revoked_at"])
        invited_user = get_user_model().objects.filter(email__iexact=invitation.email).first()
        log_user_action(
            actor=request.user,
            target_user=invited_user,
            action=UserActionEvent.Action.INVITATION_REVOKED,
            organization=establishment.organization,
            establishment=establishment,
            context={"role": role_code_for_group(invitation.role.name)},
        )
        return Response({"detail": "Invitation révoquée."})


class EstablishmentInvitationResendView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserRateThrottle]

    @transaction.atomic
    def post(self, request, establishment_id, invitation_id):
        establishment = _get_staff_managed_establishment(
            request,
            establishment_id,
        )
        old_invitation = get_object_or_404(
            StaffInvitation.objects.select_related("role"),
            pk=invitation_id,
            establishment=establishment,
        )
        if old_invitation.accepted_at:
            raise ValidationError({"invitation": "Une invitation acceptée ne peut pas être renvoyée."})
        role_code = role_code_for_group(old_invitation.role.name)
        if not can_assign_role(request.user, establishment, role_code):
            raise PermissionDenied("Vous ne pouvez pas attribuer ce rôle.")

        invitation = create_staff_invitation(
            establishment=establishment,
            email=old_invitation.email,
            first_name=old_invitation.first_name,
            last_name=old_invitation.last_name,
            role=old_invitation.role,
            invited_by=request.user,
            allow_existing_membership=True,
        )
        invited_user = get_user_model().objects.filter(email__iexact=invitation.email).first()
        log_user_action(
            actor=request.user,
            target_user=invited_user,
            action=UserActionEvent.Action.INVITATION_RESENT,
            organization=establishment.organization,
            establishment=establishment,
            context={"role": role_code, "expires_at": invitation.expires_at.isoformat()},
        )
        return Response(
            StaffInvitationSerializer(invitation).data,
            status=status.HTTP_201_CREATED,
        )
