
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, UnidentifiedImageError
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
    MAX_LOGO_SIZE = 2 * 1024 * 1024
    MAX_LOGO_DIMENSION = 2048
    ALLOWED_LOGO_FORMATS = {"PNG", "JPEG", "WEBP"}

    class Meta:
        model = EstablishmentSettings
        exclude = ("id", "establishment", "created_at", "updated_at")

    def validate_primary_color(self, value):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise serializers.ValidationError("Utilisez une couleur hexadécimale au format #RRGGBB.")
        return value.upper()

    def validate_secondary_color(self, value):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise serializers.ValidationError("Utilisez une couleur hexadécimale au format #RRGGBB.")
        return value.upper()

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise serializers.ValidationError("Saisissez un fuseau IANA valide.") from exc
        return value

    def validate_logo(self, value):
        if value is None:
            return value
        if value.size > self.MAX_LOGO_SIZE:
            raise serializers.ValidationError("Le logo ne peut pas dépasser 2 Mo.")
        try:
            value.seek(0)
            with Image.open(value) as image:
                if image.format not in self.ALLOWED_LOGO_FORMATS:
                    raise serializers.ValidationError("Le logo doit être une image PNG, JPEG ou WebP.")
                if image.width > self.MAX_LOGO_DIMENSION or image.height > self.MAX_LOGO_DIMENSION:
                    raise serializers.ValidationError("Les dimensions du logo ne peuvent pas dépasser 2048 × 2048 pixels.")
                image.verify()
        except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError) as exc:
            raise serializers.ValidationError("Le fichier transmis n’est pas une image valide.") from exc
        finally:
            value.seek(0)
        return value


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
    status = serializers.SerializerMethodField()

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
            "status",
        )
        read_only_fields = fields

    def get_role(self, invitation):
        return role_code_for_group(invitation.role.name)

    def get_status(self, invitation):
        if invitation.accepted_at:
            return "ACCEPTED"
        if invitation.revoked_at:
            return "REVOKED"
        from django.utils import timezone
        if invitation.expires_at <= timezone.now():
            return "EXPIRED"
        return "PENDING"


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
