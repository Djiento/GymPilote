from django.shortcuts import render

from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Organization, OrganizationSettings
from .serializers import (
    OrganizationSerializer,
    OrganizationSettingsUpdateSerializer,
)
from establishments.models import Establishment


class OrganizationViewSet(viewsets.ModelViewSet):
    serializer_class = OrganizationSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return (
            Organization.objects
            .filter(owner=self.request.user)
            .annotate(establishment_count=Count("establishments"))
            .prefetch_related("settings")
            .order_by("name", "pk")
        )

    @transaction.atomic
    def perform_create(self, serializer):
        organization = serializer.save(owner=self.request.user)

        OrganizationSettings.objects.get_or_create(
            organization=organization
        )

    def perform_destroy(self, instance):
        raise PermissionDenied(
            "La suppression définitive est désactivée. "
            "Désactivez plutôt l'organisation."
        )

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        organization = self.get_object()
        organization.is_active = False
        organization.save(update_fields=["is_active", "updated_at"])

        return Response({"detail": "Organisation désactivée."})

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        organization = self.get_object()
        organization.is_active = True
        organization.save(update_fields=["is_active", "updated_at"])

        return Response({"detail": "Organisation réactivée."})

    @action(detail=True, methods=["get", "patch"], url_path="settings")
    def settings_detail(self, request, pk=None):
        organization = self.get_object()

        settings_obj, _ = OrganizationSettings.objects.get_or_create(
            organization=organization
        )

        if request.method == "GET":
            serializer = OrganizationSettingsUpdateSerializer(settings_obj)
            return Response(serializer.data)

        serializer = OrganizationSettingsUpdateSerializer(
            settings_obj,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data)

    @action(detail=True, methods=["get"], url_path="establishments")
    def establishments(self, request, pk=None):
        organization = self.get_object()

        queryset = (
            Establishment.objects
            .filter(organization=organization)
            .select_related("settings")
        )

        from establishments.serializers import EstablishmentSerializer

        serializer = EstablishmentSerializer(
            queryset,
            many=True,
            context={"request": request},
        )
        return Response(serializer.data)

