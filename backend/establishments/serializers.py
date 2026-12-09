
from rest_framework import serializers

from accounts.roles import ROLE_LABELS, role_code_for_group
from .models import (
    Establishment,
    EstablishmentMembership,
    EstablishmentSettings,
    StaffInvitation,
)



class EstablishmentSettingsSerializer(serializers.ModelSerializer):
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = EstablishmentSettings
        fields = [
            "display_name",
            "logo",
            "logo_url",
            "primary_color",
            "secondary_color",
            "email",
            "phone",
            "address",
            "city",
            "country",
            "currency",
            "timezone",
            "receipt_footer",
            "allow_online_booking",
            "is_active",
        ]

    def get_logo_url(self, obj):
        request = self.context.get("request")
        if not obj.logo:
            return None
        url = obj.logo.url
        return request.build_absolute_uri(url) if request else url


class EstablishmentSerializer(serializers.ModelSerializer):
    settings = EstablishmentSettingsSerializer(read_only=True)

    class Meta:
        model = Establishment
        fields = [
            "id",
            "organization",
            "name",
            "slug",
            "code",
            "is_active",
            "settings",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "organization",
            "slug",
            "is_active",
            "created_at",
            "updated_at",
        ]

    def validate_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "Le nom doit contenir au moins deux caractères."
            )
        return value

    def validate_code(self, value):
        return value.strip().upper()


class EstablishmentSettingsUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = EstablishmentSettings
        exclude = ("id", "establishment", "created_at", "updated_at")


ROLE_CHOICES = tuple(ROLE_LABELS.items())


class EstablishmentMembershipSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    first_name = serializers.CharField(
        source="user.first_name",
        read_only=True,
    )
    last_name = serializers.CharField(
        source="user.last_name",
        read_only=True,
    )
    role = serializers.SerializerMethodField()

    class Meta:
        model = EstablishmentMembership
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "joined_at",
        )
        read_only_fields = fields

    def get_role(self, membership):
        return role_code_for_group(membership.role.name)


class EstablishmentMembershipCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=ROLE_CHOICES)

    def validate_email(self, value):
        return value.strip().lower()


class EstablishmentMembershipUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(
        choices=ROLE_CHOICES,
        required=False,
    )
    is_active = serializers.BooleanField(required=False)


class StaffInvitationSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = StaffInvitation
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "created_at",
            "expires_at",
            "accepted_at",
            "revoked_at",
        )
        read_only_fields = fields

    def get_role(self, invitation):
        return role_code_for_group(invitation.role.name)


class StaffInvitationCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True,
    )
    last_name = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True,
    )
    role = serializers.ChoiceField(choices=ROLE_CHOICES)

    def validate_email(self, value):
        return value.strip().lower()
