from django.db import transaction

from rest_framework import serializers

from accounts.models import User
from establishments.models import Establishment

from .models import Client, ClientEstablishment, EmergencyContact
from .permissions import (
    can_view_sensitive_client_data,
    establishments_with_client_permission,
    has_establishment_client_permission,
)
from .services import find_possible_duplicates


class ClientEstablishmentSerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(source="establishment.name", read_only=True)
    code = serializers.CharField(source="establishment.code", read_only=True)

    class Meta:
        model = ClientEstablishment
        fields = (
            "establishment_id",
            "name",
            "code",
            "joined_at",
            "is_active",
            "note",
        )


class ClientSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.none(),
        required=False,
        allow_null=True,
    )
    organization = serializers.UUIDField(
        source="organization_id",
        read_only=True,
    )
    establishment_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Establishment.objects.none(),
        write_only=True,
        required=True,
    )
    establishments = serializers.SerializerMethodField()
    possible_duplicates = serializers.SerializerMethodField()

    class Meta:
        model = Client
        fields = (
            "id",
            "organization",
            "code",
            "user",
            "first_name",
            "last_name",
            "birth_date",
            "sex",
            "phone",
            "secondary_phone",
            "email",
            "address",
            "city",
            "country",
            "profile_photo",
            "profession",
            "internal_notes",
            "status",
            "establishments",
            "establishment_ids",
            "created_by",
            "created_at",
            "updated_at",
            "possible_duplicates",
        )
        read_only_fields = (
            "id",
            "organization",
            "code",
            "status",
            "establishments",
            "created_by",
            "created_at",
            "updated_at",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request:
            self.fields["establishment_ids"].child_relation.queryset = (
                establishments_with_client_permission(
                    request.user,
                    "add_client",
                ).filter(is_active=True)
            )
            if not isinstance(self.instance, Client):
                establishment_ids = request.data.get("establishment_ids", [])
            else:
                establishment_ids = self.instance.establishment_links.filter(
                    is_active=True
                ).values_list("establishment_id", flat=True)
            self.fields["user"].queryset = User.objects.filter(
                is_active=True,
                establishment_memberships__is_active=True,
                establishment_memberships__establishment_id__in=(
                    establishment_ids
                ),
                establishment_memberships__role__name="client",
            ).distinct()
        if isinstance(self.instance, Client):
            self.fields.pop("establishment_ids", None)
            self.fields["possible_duplicates"].read_only = True

    def validate_first_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le prénom est obligatoire.")
        return value

    def validate_last_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le nom est obligatoire.")
        return value

    def validate_phone(self, value):
        return value.strip()

    def validate_secondary_phone(self, value):
        return value.strip()

    def validate_email(self, value):
        return value.strip().lower()

    def validate_user(self, value):
        if value is None:
            return value
        existing_clients = Client.objects.filter(user=value)
        if isinstance(self.instance, Client):
            existing_clients = existing_clients.exclude(pk=self.instance.pk)
        if existing_clients.exists():
            raise serializers.ValidationError(
                "Ce compte est déjà lié à un dossier client."
            )
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        if "internal_notes" in self.initial_data and request:
            if self.instance:
                allowed = can_view_sensitive_client_data(
                    request.user,
                    client=self.instance,
                )
            else:
                allowed = can_view_sensitive_client_data(
                    request.user,
                    establishment_ids=attrs.get("establishment_ids", []),
                )
            if not allowed:
                raise serializers.ValidationError(
                    {
                        "internal_notes": (
                            "Vous n'êtes pas autorisé à modifier les notes internes."
                        )
                    }
                )

        if not isinstance(self.instance, Client):
            establishments = attrs.get("establishment_ids", [])
            if not establishments:
                raise serializers.ValidationError(
                    {"establishment_ids": "Sélectionnez au moins un établissement."}
                )
            establishment_ids = [item.pk for item in establishments]
            if len(establishment_ids) != len(set(establishment_ids)):
                raise serializers.ValidationError(
                    {"establishment_ids": "Un établissement est sélectionné plusieurs fois."}
                )
            organization_ids = {
                item.organization_id for item in establishments
            }
            if len(organization_ids) != 1:
                raise serializers.ValidationError(
                    {
                        "establishment_ids": (
                            "Tous les établissements doivent appartenir à la même organisation."
                        )
                    }
                )
            requested_organization = self.initial_data.get("organization_id")
            if (
                requested_organization
                and str(next(iter(organization_ids))) != str(requested_organization)
            ):
                raise serializers.ValidationError(
                    {
                        "organization_id": (
                            "L'organisation ne correspond pas aux établissements sélectionnés."
                        )
                    }
                )
            for establishment in establishments:
                if not has_establishment_client_permission(
                    request.user,
                    establishment,
                    "add_client",
                ):
                    raise serializers.ValidationError(
                        {
                            "establishment_ids": (
                                "Vous n'êtes pas autorisé à créer des clients dans chaque établissement sélectionné."
                            )
                        }
                    )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        establishments = validated_data.pop("establishment_ids")
        organization = establishments[0].organization
        client = Client.objects.create(
            organization=organization,
            created_by=(
                self.context["request"].user
                if self.context.get("request")
                else None
            ),
            **validated_data,
        )
        for establishment in establishments:
            ClientEstablishment.objects.create(
                client=client,
                establishment=establishment,
            )
        return client

    def get_establishments(self, client):
        request = self.context.get("request")
        links = getattr(client, "visible_establishment_links", None)
        if links is None:
            links = client.establishment_links.select_related(
                "establishment"
            ).order_by("-joined_at", "establishment__name")
            if request and not request.user.is_superuser:
                visible_establishments = establishments_with_client_permission(
                    request.user,
                    "view_client",
                )
                links = links.filter(establishment__in=visible_establishments)
        return ClientEstablishmentSerializer(links, many=True).data

    def get_possible_duplicates(self, client):
        request = self.context.get("request")
        view = self.context.get("view")
        if not request or not view or getattr(view, "action", None) != "create":
            return []
        return find_possible_duplicates(client, request.user)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request and not can_view_sensitive_client_data(
            request.user,
            client=instance,
        ):
            data.pop("internal_notes", None)
        return data


class ClientStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=(
            Client.Status.ACTIVE,
            Client.Status.INACTIVE,
            Client.Status.BLOCKED,
        )
    )


class ClientEstablishmentWriteSerializer(serializers.Serializer):
    establishment_id = serializers.PrimaryKeyRelatedField(
        queryset=Establishment.objects.all(),
    )
    joined_at = serializers.DateField(required=False)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)


class EmergencyContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmergencyContact
        fields = (
            "id",
            "full_name",
            "relationship",
            "phone",
            "secondary_phone",
            "is_primary",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_full_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le nom complet est obligatoire.")
        return value

    def validate_relationship(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("La relation est obligatoire.")
        return value
