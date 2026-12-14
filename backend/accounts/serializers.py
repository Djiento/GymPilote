from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from rest_framework import serializers

from establishments.models import Establishment

from .models import UserActionEvent


User = get_user_model()


class AccountSerializer(serializers.ModelSerializer):
    default_establishment = serializers.PrimaryKeyRelatedField(
        queryset=Establishment.objects.none(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "is_active",
            "default_establishment",
            "created_at",
            "last_login",
        )
        read_only_fields = (
            "id",
            "email",
            "is_active",
            "created_at",
            "last_login",
        )

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            fields["default_establishment"].queryset = Establishment.objects.filter(
                Q(organization__owner=request.user)
                | Q(
                    memberships__user=request.user,
                    memberships__is_active=True,
                ),
                is_active=True,
                organization__is_active=True,
            ).distinct()
        return fields


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False, write_only=True)


class InitialSetupSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=300, trim_whitespace=True)
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(trim_whitespace=False, write_only=True)
    password_confirmation = serializers.CharField(trim_whitespace=False, write_only=True)
    organization_name = serializers.CharField(max_length=180, trim_whitespace=True)
    establishment_name = serializers.CharField(max_length=180, trim_whitespace=True)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return value

    def validate_full_name(self, value):
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Saisissez votre nom complet.")
        return value.strip()

    def validate_organization_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Le nom doit contenir au moins deux caractères.")
        return value

    def validate_establishment_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Le nom doit contenir au moins deux caractères.")
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirmation"]:
            raise serializers.ValidationError(
                {"password_confirmation": "Les mots de passe ne correspondent pas."}
            )
        names = attrs["full_name"].split(maxsplit=1)
        user = User(
            email=attrs["email"],
            first_name=names[0],
            last_name=names[1] if len(names) > 1 else "",
        )
        try:
            validate_password(attrs["password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        trim_whitespace=False,
        write_only=True,
    )
    new_password = serializers.CharField(
        trim_whitespace=False,
        write_only=True,
    )


class EstablishmentSelectionSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()


class DirectUserAssignmentSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    role = serializers.CharField()


class DirectUserCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False, default=True)
    assignments = DirectUserAssignmentSerializer(many=True)

    def validate_email(self, value):
        return value.strip().lower()


class UserActionEventSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, allow_null=True)
    target_email = serializers.EmailField(source="target_user.email", read_only=True, allow_null=True)
    establishment_name = serializers.CharField(source="establishment.name", read_only=True, allow_null=True)

    class Meta:
        model = UserActionEvent
        fields = (
            "id",
            "action",
            "actor_email",
            "target_email",
            "establishment_name",
            "context",
            "created_at",
        )


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(
        trim_whitespace=False,
        write_only=True,
    )


class InvitationAcceptSerializer(serializers.Serializer):
    token = serializers.CharField()
    password = serializers.CharField(
        trim_whitespace=False,
        write_only=True,
        required=False,
    )
