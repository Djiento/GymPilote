from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from .automation import validate_template_content
from .models import *
from .permissions import notification_organizations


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


class InternalNotificationCreateSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    recipient = serializers.UUIDField()
    title = serializers.CharField(max_length=180)
    message = serializers.CharField()
    category = serializers.ChoiceField(
        choices=Notification.Category.choices,
        required=False,
        default=Notification.Category.OTHER,
    )
    link = serializers.CharField(max_length=500, required=False, allow_blank=True)
    object_type = serializers.CharField(max_length=80, required=False, allow_blank=True)
    object_id = serializers.UUIDField(required=False, allow_null=True)
    deduplication_key = serializers.CharField(max_length=120, required=False, allow_blank=True)


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = "__all__"
        read_only_fields = ["id", "user"]


class ExternalProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExternalProvider
        fields = [
            "id",
            "organization",
            "name",
            "channel",
            "adapter",
            "configuration",
            "is_active",
            "created_at",
            "last_test_at",
            "last_test_status",
            "last_test_message",
            "last_test_reference",
        ]
        read_only_fields = [
            "id",
            "organization",
            "created_at",
            "last_test_at",
            "last_test_status",
            "last_test_message",
            "last_test_reference",
        ]
        extra_kwargs = {"configuration": {"write_only": True}}

    def validate_configuration(self, value):
        if _contains_secret_key(value):
            raise serializers.ValidationError(
                "Configurez les secrets via l'API dédiée aux communications."
            )
        return value


class CommunicationConfigurationSerializer(serializers.Serializer):
    organization_id = serializers.UUIDField()
    channel = serializers.ChoiceField(choices=ExternalProvider.Channel.choices)
    configuration = serializers.DictField(required=False, default=dict)
    is_active = serializers.BooleanField(required=False)
    secret = serializers.CharField(required=False, allow_blank=True, max_length=8192, write_only=True)
    clear_secret = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        if attrs.get("secret") and attrs.get("clear_secret"):
            raise serializers.ValidationError(
                {"secret": "Saisissez un nouveau secret ou demandez son effacement, pas les deux."}
            )
        return attrs


class CommunicationTestSerializer(serializers.Serializer):
    organization_id = serializers.UUIDField()
    channel = serializers.ChoiceField(choices=ExternalProvider.Channel.choices)
    destination = serializers.CharField(max_length=250)
    message = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    subject = serializers.CharField(required=False, allow_blank=True, max_length=180)
    template_name = serializers.RegexField(
        r"^[A-Za-z0-9_]{1,80}$",
        required=False,
        allow_blank=True,
    )
    components = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        default=list,
        max_length=10,
    )
    language = serializers.RegexField(
        r"^[A-Za-z0-9_-]{2,20}$",
        required=False,
        default="fr",
    )

    def validate(self, attrs):
        channel = attrs["channel"]
        if channel == ExternalProvider.Channel.EMAIL:
            try:
                serializers.EmailField().run_validation(attrs["destination"])
            except serializers.ValidationError as error:
                raise serializers.ValidationError({"destination": error.detail}) from error
            if not attrs.get("message", "").strip():
                raise serializers.ValidationError(
                    {"message": "Le contenu de l'e-mail de test est obligatoire."}
                )
        elif channel in {ExternalProvider.Channel.SMS, ExternalProvider.Channel.WHATSAPP}:
            serializers.RegexField(
                r"^\+[1-9]\d{7,14}$",
                error_messages={
                    "invalid": "Utilisez un numéro au format international, par exemple +229XXXXXXXX."
                },
            ).run_validation(attrs["destination"])
            if channel == ExternalProvider.Channel.SMS and not attrs.get("message", "").strip():
                raise serializers.ValidationError(
                    {"message": "Le contenu du SMS de test est obligatoire."}
                )
            if channel == ExternalProvider.Channel.WHATSAPP and not attrs.get("template_name"):
                raise serializers.ValidationError(
                    {"template_name": "Indiquez le nom d'un modèle WhatsApp approuvé."}
                )
        if channel != ExternalProvider.Channel.WHATSAPP and attrs["components"]:
            raise serializers.ValidationError(
                {"components": "Les paramètres de modèle sont réservés au canal WhatsApp."}
            )
        return attrs


class MessageTemplateSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(write_only=True, required=False)

    class Meta:
        model = MessageTemplate
        fields = "__all__"
        read_only_fields = ["id", "organization"]

    def validate(self, attrs):
        event_type = attrs.get("event_type", getattr(self.instance, "event_type", ""))
        if event_type:
            values = {
                name: attrs.get(name, getattr(self.instance, name, ""))
                for name in (
                    "subject_fr",
                    "body_fr",
                    "subject_en",
                    "body_en",
                    "whatsapp_template_fr",
                    "whatsapp_template_en",
                )
            }
            try:
                validate_template_content(
                    event_type=event_type,
                    channel=attrs.get("channel", getattr(self.instance, "channel", "")),
                    **values,
                )
            except DjangoValidationError as error:
                raise serializers.ValidationError(
                    error.message_dict if hasattr(error, "message_dict") else error.messages
                ) from error
        return attrs


class MessageTemplatePreviewSerializer(serializers.Serializer):
    organization_id = serializers.UUIDField()
    event_type = serializers.ChoiceField(choices=NotificationEventType.choices)
    channel = serializers.ChoiceField(choices=ExternalProvider.Channel.choices)
    subject_fr = serializers.CharField(required=False, allow_blank=True, max_length=180)
    body_fr = serializers.CharField()
    subject_en = serializers.CharField(required=False, allow_blank=True, max_length=180)
    body_en = serializers.CharField()
    whatsapp_template_fr = serializers.CharField(required=False, allow_blank=True, max_length=80)
    whatsapp_template_en = serializers.CharField(required=False, allow_blank=True, max_length=80)

    def validate(self, attrs):
        try:
            validate_template_content(
                event_type=attrs["event_type"],
                channel=attrs["channel"],
                subject_fr=attrs.get("subject_fr", ""),
                body_fr=attrs["body_fr"],
                subject_en=attrs.get("subject_en", ""),
                body_en=attrs["body_en"],
                whatsapp_template_fr=attrs.get("whatsapp_template_fr", ""),
                whatsapp_template_en=attrs.get("whatsapp_template_en", ""),
            )
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict") else error.messages
            ) from error
        return attrs


class NotificationAutomationRuleSerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(write_only=True, required=False)
    establishment = serializers.UUIDField(read_only=True, source="establishment_id")
    lead_days = serializers.IntegerField(min_value=0, max_value=365, required=False)
    lead_minutes = serializers.IntegerField(min_value=0, max_value=10080, required=False)

    class Meta:
        model = NotificationAutomationRule
        fields = [
            "id",
            "establishment",
            "establishment_id",
            "event_type",
            "channel",
            "template",
            "enabled",
            "lead_days",
            "lead_minutes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            fields["template"].queryset = MessageTemplate.objects.filter(
                organization__in=notification_organizations(request.user)
            )
        return fields

    def validate(self, attrs):
        event_type = attrs.get("event_type", getattr(self.instance, "event_type", ""))
        lead_days = attrs.get("lead_days", getattr(self.instance, "lead_days", 0))
        lead_minutes = attrs.get("lead_minutes", getattr(self.instance, "lead_minutes", 0))
        if event_type == NotificationEventType.SUBSCRIPTION_EXPIRING:
            valid_offsets = lead_days > 0 and lead_minutes == 0
        elif event_type == NotificationEventType.BOOKING_REMINDER:
            valid_offsets = lead_minutes > 0 and lead_days == 0
        else:
            valid_offsets = lead_days == 0 and lead_minutes == 0
        if not valid_offsets:
            raise serializers.ValidationError(
                {"lead_days": "Le délai doit correspondre au type d'événement."}
            )
        template = attrs.get("template", getattr(self.instance, "template", None))
        channel = attrs.get("channel", getattr(self.instance, "channel", ""))
        if template and (template.channel != channel or template.event_type != event_type):
            raise serializers.ValidationError(
                {"template": "Le modèle doit correspondre à l'événement et au canal choisis."}
            )
        return attrs


class ClientNotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClientNotificationPreference
        fields = [
            "preferred_language",
            "email_enabled",
            "sms_enabled",
            "whatsapp_enabled",
            "transactional_enabled",
            "reminders_enabled",
            "promotional_enabled",
            "promotional_consent_at",
        ]
        read_only_fields = ["promotional_consent_at"]


class EstablishmentNotificationSettingsInputSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    is_enabled = serializers.BooleanField(required=False)
    default_language = serializers.ChoiceField(
        choices=EstablishmentNotificationSettings.Language.choices,
        required=False,
    )

class NotificationDeliverySerializer(serializers.ModelSerializer):
    deduplication_key = serializers.CharField(read_only=True, allow_blank=True)

    class Meta:
        model = NotificationDelivery
        fields = "__all__"
        read_only_fields = (
            "id",
            "organization",
            "establishment",
            "client",
            "recipient",
            "provider",
            "template",
            "channel",
            "event_type",
            "message_kind",
            "destination",
            "payload",
            "status",
            "attempts",
            "max_attempts",
            "next_attempt_at",
            "last_error",
            "provider_reference",
            "lease_token",
            "accepted_at",
            "sent_at",
            "deduplication_key",
            "booking_registration",
            "booking_registered_at",
            "booking_session_starts_at",
            "quarantined_at",
            "quarantine_reason",
            "created_at",
            "updated_at",
        )
