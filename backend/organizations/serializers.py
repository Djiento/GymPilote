
from rest_framework import serializers
from .models import Organization, OrganizationSettings


class OrganizationSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationSettings
        exclude = ("id", "organization", "created_at", "updated_at")


class OrganizationSerializer(serializers.ModelSerializer):
    settings = OrganizationSettingsSerializer(read_only=True)
    establishment_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "slug",
            "is_active",
            "establishment_count",
            "settings",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "slug",
            "is_active",
            "establishment_count",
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


class OrganizationSettingsUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationSettings
        exclude = ("id", "organization", "created_at", "updated_at")
