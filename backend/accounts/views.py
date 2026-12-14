from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.contrib.auth.models import Group
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from organizations.models import Organization
from establishments.models import Establishment, EstablishmentMembership
from establishments.services import create_staff_invitation
from accounts.roles import role_group_name
from .permissions import can_assign_role, can_manage_user_account, manageable_establishments
from .serializers import (
    AccountSerializer,
    DirectUserCreateSerializer,
    UserActionEventSerializer,
)
from .models import UserActionEvent
from .services import log_user_action


User = get_user_model()


class AccountViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = AccountSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            return User.objects.all()

        manageable_establishment_ids = manageable_establishments(user).values("pk")
        manageable_user_ids = EstablishmentMembership.objects.filter(
            establishment_id__in=manageable_establishment_ids,
            is_active=True,
        ).values("user_id")
        owned_organization_ids = Organization.objects.filter(
            owner=user
        ).values("pk")
        queryset = User.objects.filter(
            Q(pk=user.pk)
            | Q(pk__in=manageable_user_ids)
            | Q(organizations__pk__in=owned_organization_ids)
        ).distinct()

        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(phone__icontains=search)
            )
        return queryset

    def perform_update(self, serializer):
        target = serializer.instance
        if target is None:
            raise PermissionDenied("Le compte demandé n'existe pas.")
        if target.pk != self.request.user.pk and not can_manage_user_account(
            self.request.user,
            target,
        ):
            raise PermissionDenied(
                "Vous ne pouvez pas modifier ce compte."
            )
        before = {
            "first_name": target.first_name,
            "last_name": target.last_name,
            "phone": target.phone,
            "default_establishment_id": str(target.default_establishment_id) if target.default_establishment_id else None,
        }
        serializer.save()
        target.refresh_from_db()
        organization = None
        establishment = target.default_establishment
        if establishment:
            organization = establishment.organization
        log_user_action(
            actor=self.request.user,
            target_user=target,
            action=(
                UserActionEvent.Action.ACCOUNT_UPDATED
            ),
            organization=organization,
            establishment=establishment,
            context={"before": before, "after": {
                "first_name": target.first_name,
                "last_name": target.last_name,
                "phone": target.phone,
                "default_establishment_id": str(target.default_establishment_id) if target.default_establishment_id else None,
            }},
        )
        if before["default_establishment_id"] != (
            str(target.default_establishment_id) if target.default_establishment_id else None
        ):
            log_user_action(
                actor=self.request.user,
                target_user=target,
                action=UserActionEvent.Action.DEFAULT_ESTABLISHMENT_UPDATED,
                organization=organization,
                establishment=establishment,
                context={
                    "before": before["default_establishment_id"],
                    "after": str(target.default_establishment_id) if target.default_establishment_id else None,
                },
            )

    @action(detail=False, methods=["post"], url_path="create")
    @transaction.atomic
    def create_user_and_invitations(self, request):
        serializer = DirectUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if User.objects.filter(email__iexact=data["email"]).exists():
            raise ValidationError({"email": "Cette adresse e-mail est déjà utilisée."})

        assignments = data["assignments"]
        if not assignments:
            raise ValidationError({"assignments": "Sélectionnez au moins un établissement."})

        normalized_assignments = {}
        for assignment in assignments:
            establishment_id = str(assignment["establishment_id"])
            role_code = str(assignment["role"]).upper()
            if establishment_id in normalized_assignments:
                raise ValidationError({"assignments": "Chaque établissement ne peut être ajouté qu’une fois."})
            establishment = get_object_or_404(
                Establishment.objects.filter(
                    Q(organization__owner=request.user)
                    | Q(
                        memberships__user=request.user,
                        memberships__is_active=True,
                    ),
                    pk=assignment["establishment_id"],
                    is_active=True,
                    organization__is_active=True,
                ).distinct(),
                pk=assignment["establishment_id"],
            )
            if not can_assign_role(request.user, establishment, role_code):
                raise PermissionDenied("Vous ne pouvez pas attribuer ce rôle dans cet établissement.")
            normalized_assignments[establishment_id] = (establishment, role_code)

        user = User.objects.create_user(
            email=data["email"],
            password=None,
            first_name=data.get("first_name", ""),
            last_name=data.get("last_name", ""),
            phone=data.get("phone", ""),
            is_active=data["is_active"],
            email_verified=False,
        )

        organization = next(iter(normalized_assignments.values()))[0].organization
        log_user_action(
            actor=request.user,
            target_user=user,
            action=UserActionEvent.Action.ACCOUNT_CREATED,
            organization=organization,
            context={
                "is_active": user.is_active,
                "assignment_count": len(normalized_assignments),
            },
        )

        invitations = []
        for establishment, role_code in normalized_assignments.values():
            group = get_object_or_404(Group, name=role_group_name(role_code))
            membership, created = EstablishmentMembership.objects.get_or_create(
                establishment=establishment,
                user=user,
                defaults={"role": group, "is_active": True},
            )
            if not created:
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
                context={"role": role_code},
            )
            if user.is_active:
                invitation = create_staff_invitation(
                    establishment=establishment,
                    email=user.email,
                    first_name=user.first_name,
                    last_name=user.last_name,
                    role=group,
                    invited_by=request.user,
                    allow_existing_membership=True,
                )
                invitations.append(invitation)
                log_user_action(
                    actor=request.user,
                    target_user=user,
                    action=UserActionEvent.Action.INVITATION_SENT,
                    organization=establishment.organization,
                    establishment=establishment,
                    context={"role": role_code, "expires_at": invitation.expires_at.isoformat()},
                )

        return Response(
            {
                "account": AccountSerializer(user, context={"request": request}).data,
                "invitations": [
                    {
                        "id": str(invitation.pk),
                        "establishment_id": str(invitation.establishment_id),
                        "email": invitation.email,
                        "role": role_group_name(invitation.role.name),
                        "expires_at": invitation.expires_at,
                    }
                    for invitation in invitations
                ],
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        target = self.get_object()
        if target.pk != request.user.pk and not can_manage_user_account(request.user, target):
            raise PermissionDenied("Vous ne pouvez pas consulter cet historique.")
        managed_org_ids = Organization.objects.filter(
            Q(owner=request.user) | Q(establishments__memberships__user=request.user,
                                  establishments__memberships__is_active=True)
        ).values("pk")
        events = UserActionEvent.objects.filter(
            target_user=target,
            organization_id__in=managed_org_ids,
        ).select_related("actor", "target_user", "establishment").order_by("-created_at", "-id")
        page = self.paginate_queryset(events)
        if page is not None:
            serializer = UserActionEventSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(UserActionEventSerializer(events, many=True).data)

    def _set_active(self, request, active):
        target = self.get_object()
        if not can_manage_user_account(request.user, target):
            raise PermissionDenied(
                "Vous ne pouvez pas gérer ce compte."
            )
        target.is_active = active
        target.save(update_fields=["is_active", "updated_at"])
        organizations = Organization.objects.filter(establishments__memberships__user=target, establishments__memberships__is_active=True).distinct()
        organization = organizations.first()
        establishment = target.establishment_memberships.filter(is_active=True).select_related("establishment").first()
        log_user_action(
            actor=request.user,
            target_user=target,
            action=(
                UserActionEvent.Action.ACCOUNT_ACTIVATED
                if active
                else UserActionEvent.Action.ACCOUNT_DEACTIVATED
            ),
            organization=organization,
            establishment=establishment.establishment if establishment else None,
        )
        detail = "Compte activé." if active else "Compte désactivé."
        return Response(
            {"detail": detail},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        return self._set_active(request, True)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        return self._set_active(request, False)
