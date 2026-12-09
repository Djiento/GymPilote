from rest_framework import serializers
from .models import *


_SECRET_CONFIGURATION_KEY_PARTS = (
    "token",
    "secret",
    "password",
    "apikey",
    "authorization",
    "credential",
)


def _contains_secret_key(value):
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = "".join(character for character in str(key).lower() if character.isalnum())
            if any(part in normalized for part in _SECRET_CONFIGURATION_KEY_PARTS):
                return True
            if _contains_secret_key(nested):
                return True
    elif isinstance(value, (list, tuple)):
        return any(_contains_secret_key(item) for item in value)
    return False


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = "__all__"
        read_only_fields = ["id", "organization", "recipient", "read_at", "created_at"]


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = "__all__"
        read_only_fields = ["id", "user"]


class ExternalProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExternalProvider
        fields = "__all__"
        read_only_fields = ["id", "organization", "created_at"]
        extra_kwargs = {"configuration": {"write_only": True}}

    def validate_configuration(self, value):
        if _contains_secret_key(value):
            raise serializers.ValidationError(
                "Les secrets fournisseur doivent être configurés dans l'environnement, pas dans la base."
            )
        return value


class MessageTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = MessageTemplate
        fields = "__all__"
        read_only_fields = ["id", "organization"]


class NotificationDeliverySerializer(serializers.ModelSerializer):
    deduplication_key = serializers.CharField(read_only=True, allow_blank=True)

    class Meta:
        model = NotificationDelivery
        fields = "__all__"
        read_only_fields = (
            "id",
            "organization",
            "recipient",
            "provider",
            "template",
            "channel",
            "destination",
            "payload",
            "status",
            "attempts",
            "max_attempts",
            "next_attempt_at",
            "last_error",
            "provider_reference",
            "sent_at",
            "deduplication_key",
            "created_at",
            "updated_at",
        )
