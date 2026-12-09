from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from organizations.models import Organization
from establishments.models import EstablishmentMembership
from .permissions import can_manage_user_account, manageable_establishments
from .serializers import AccountSerializer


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
        serializer.save()

    def _set_active(self, request, active):
        target = self.get_object()
        if not can_manage_user_account(request.user, target):
            raise PermissionDenied(
                "Vous ne pouvez pas gérer ce compte."
            )
        target.is_active = active
        target.save(update_fields=["is_active", "updated_at"])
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
