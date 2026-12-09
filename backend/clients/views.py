import uuid

from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from establishments.models import Establishment

from .models import Client, ClientEstablishment, EmergencyContact
from .permissions import (
    accessible_clients,
    can_view_sensitive_client_data,
    establishments_with_client_permission,
    has_client_permission,
    has_establishment_client_permission,
)
from .serializers import (
    ClientEstablishmentSerializer,
    ClientEstablishmentWriteSerializer,
    ClientSerializer,
    ClientStatusSerializer,
    EmergencyContactSerializer,
)


class ClientAccessPermission(IsAuthenticated):
    permission_codes = {
        "list": "view_client",
        "retrieve": "view_client",
        "search": "view_client",
        "history": "view_client",
        "create": "add_client",
        "update": "change_client",
        "partial_update": "change_client",
        "status": "change_client_status",
        "archive": "archive_client",
        "emergency_contacts": "manage_emergency_contacts",
        "establishments": "manage_client_establishments",
    }

    def has_object_permission(self, request, view, obj):
        codename = self.permission_codes.get(view.action, "view_client")
        if view.action == "establishments" and request.method == "GET":
            codename = "view_client"
        if (
            view.action in {"update", "partial_update"}
            and obj.status == Client.Status.ARCHIVED
        ):
            codename = "change_archived_client"
        return has_client_permission(request.user, obj, codename)


class ClientViewSet(viewsets.ModelViewSet):
    serializer_class = ClientSerializer
    permission_classes = [ClientAccessPermission]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        links = ClientEstablishment.objects.select_related("establishment")
        if not self.request.user.is_superuser:
            links = links.filter(
                establishment__in=establishments_with_client_permission(
                    self.request.user,
                    "view_client",
                )
            )
        queryset = accessible_clients(
            self.request.user,
            "view_client",
        ).select_related(
            "organization",
            "user",
            "created_by",
        ).prefetch_related(
            Prefetch(
                "establishment_links",
                queryset=links,
                to_attr="visible_establishment_links",
            ),
        )

        params = self.request.query_params
        organization_id = params.get("organization_id")
        if organization_id:
            organization_id = _validated_uuid(
                organization_id,
                "organization_id",
            )
            queryset = queryset.filter(organization_id=organization_id)

        establishment_id = params.get("establishment_id")
        if establishment_id:
            establishment_id = _validated_uuid(
                establishment_id,
                "establishment_id",
            )
            queryset = queryset.filter(
                establishment_links__establishment__in=(
                    establishments_with_client_permission(
                        self.request.user,
                        "view_client",
                    ).filter(pk=establishment_id)
                ),
                establishment_links__is_active=True,
            )

        client_status = params.get("status")
        if client_status:
            if client_status not in Client.Status.values:
                raise ValidationError(
                    {"status": "Statut de client invalide."}
                )
            queryset = queryset.filter(status=client_status)

        query = params.get("search", "").strip()
        if query:
            queryset = queryset.filter(
                Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(code__icontains=query)
                | Q(phone__icontains=query)
                | Q(secondary_phone__icontains=query)
                | Q(email__icontains=query)
            )

        for field in ("first_name", "last_name", "phone", "email", "code"):
            value = params.get(field)
            if value:
                queryset = queryset.filter(**{f"{field}__icontains": value.strip()})

        for param, lookup in (
            ("created_after", "created_at__date__gte"),
            ("created_before", "created_at__date__lte"),
        ):
            value = params.get(param)
            if value:
                parsed_date = parse_date(value)
                if parsed_date is None:
                    raise ValidationError(
                        {param: "Utilisez une date au format AAAA-MM-JJ."}
                    )
                queryset = queryset.filter(**{lookup: parsed_date})
        return queryset.distinct()

    def perform_destroy(self, instance):
        raise PermissionDenied(
            "La suppression définitive est désactivée. Archivez plutôt le client."
        )

    def perform_update(self, serializer):
        instance = serializer.instance
        previous_photo = instance.profile_photo.name if instance.profile_photo else ""
        updated = serializer.save()
        if previous_photo and previous_photo != getattr(
            updated.profile_photo,
            "name",
            "",
        ):
            storage = instance.profile_photo.storage
            transaction.on_commit(lambda: storage.delete(previous_photo))

    def _visible_establishment_links(self, client):
        if hasattr(client, "visible_establishment_links"):
            return client.visible_establishment_links
        links = client.establishment_links.select_related("establishment")
        if not self.request.user.is_superuser:
            links = links.filter(
                establishment__in=establishments_with_client_permission(
                    self.request.user,
                    "view_client",
                )
            )
        return links

    @action(detail=False, methods=["get"], url_path="search")
    def search(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(self.get_serializer(queryset, many=True).data)

    @action(detail=True, methods=["post"])
    def status(self, request, pk=None):
        client = self.get_object()
        serializer = ClientStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]

        if client.status == Client.Status.ARCHIVED:
            raise ValidationError(
                {"status": "Un client archivé ne peut pas être réactivé par cette route."}
            )
        transitions = {
            Client.Status.ACTIVE: {
                Client.Status.INACTIVE,
                Client.Status.BLOCKED,
            },
            Client.Status.INACTIVE: {
                Client.Status.ACTIVE,
                Client.Status.BLOCKED,
            },
            Client.Status.BLOCKED: {
                Client.Status.ACTIVE,
                Client.Status.INACTIVE,
            },
        }
        if new_status != client.status and new_status not in transitions[client.status]:
            raise ValidationError(
                {"status": "Cette transition de statut n'est pas autorisée."}
            )
        client.status = new_status
        client.save(update_fields=["status", "updated_at"])
        return Response(self.get_serializer(client).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        client = self.get_object()
        if client.status != Client.Status.ARCHIVED:
            client.status = Client.Status.ARCHIVED
            client.save(update_fields=["status", "updated_at"])
        return Response(self.get_serializer(client).data)

    @action(
        detail=True,
        methods=["get", "post", "delete"],
        url_path="establishments",
    )
    def establishments(self, request, pk=None):
        client = self.get_object()
        if request.method == "GET":
            links = self._visible_establishment_links(client)
            return Response(
                ClientEstablishmentSerializer(links, many=True).data
            )

        establishment_id = request.data.get("establishment_id")
        if not establishment_id:
            raise ValidationError(
                {"establishment_id": "Ce champ est obligatoire."}
            )
        allowed_establishments = establishments_with_client_permission(
            request.user,
            "manage_client_establishments",
        ).filter(organization_id=client.organization_id)
        serializer = ClientEstablishmentWriteSerializer(
            data=request.data,
        )
        serializer.fields["establishment_id"].queryset = allowed_establishments
        serializer.is_valid(raise_exception=True)
        establishment = serializer.validated_data["establishment_id"]

        if request.method == "POST":
            values = {
                "joined_at": serializer.validated_data.get("joined_at"),
                "note": serializer.validated_data.get("note", ""),
            }
            values = {key: value for key, value in values.items() if value is not None}
            link, created = ClientEstablishment.objects.get_or_create(
                client=client,
                establishment=establishment,
                defaults=values,
            )
            if not created and not link.is_active:
                link.is_active = True
                for key, value in values.items():
                    setattr(link, key, value)
                link.save()
            return Response(
                ClientEstablishmentSerializer(link).data,
                status=(
                    status.HTTP_201_CREATED
                    if created
                    else status.HTTP_200_OK
                ),
            )

        link = get_object_or_404(
            ClientEstablishment,
            client=client,
            establishment=establishment,
        )
        if link.is_active:
            link.is_active = False
            link.save(update_fields=["is_active", "updated_at"])
        return Response(
            ClientEstablishmentSerializer(link).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        client = self.get_object()
        return Response(
            {
                "client": self.get_serializer(client).data,
                "establishments": ClientEstablishmentSerializer(
                    self._visible_establishment_links(client),
                    many=True,
                ).data,
            }
        )


def _validated_uuid(value, field_name):
    try:
        return uuid.UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError(
            {field_name: "Identifiant invalide."}
        ) from exc


def _get_contact_client(request, client_id):
    return get_object_or_404(
        accessible_clients(request.user, "view_client"),
        pk=client_id,
    )


def _require_contact_permission(request, client):
    if not has_client_permission(
        request.user,
        client,
        "manage_emergency_contacts",
    ):
        raise PermissionDenied(
            "Vous n'êtes pas autorisé à gérer les contacts d'urgence."
        )


class EmergencyContactListView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EmergencyContactSerializer

    def get(self, request, client_id):
        client = _get_contact_client(request, client_id)
        _require_contact_permission(request, client)
        contacts = client.emergency_contacts.all()
        return Response(self.get_serializer(contacts, many=True).data)

    @transaction.atomic
    def post(self, request, client_id):
        client = _get_contact_client(request, client_id)
        _require_contact_permission(request, client)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contact = serializer.save(client=client)
        return Response(
            self.get_serializer(contact).data,
            status=status.HTTP_201_CREATED,
        )


class EmergencyContactDetailView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EmergencyContactSerializer

    def _get_contact(self, request, client_id, contact_id):
        client = _get_contact_client(request, client_id)
        _require_contact_permission(request, client)
        return get_object_or_404(
            EmergencyContact,
            pk=contact_id,
            client=client,
        )

    def patch(self, request, client_id, contact_id):
        contact = self._get_contact(request, client_id, contact_id)
        serializer = self.get_serializer(
            contact,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, client_id, contact_id):
        contact = self._get_contact(request, client_id, contact_id)
        contact.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
