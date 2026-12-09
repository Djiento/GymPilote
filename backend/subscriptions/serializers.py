from decimal import Decimal

from rest_framework import serializers

from django.core.exceptions import ValidationError as DjangoValidationError

from clients.models import Client
from establishments.models import Establishment
from organizations.models import Organization

from .models import (
    Subscription,
    SubscriptionEstablishment,
    SubscriptionEvent,
    SubscriptionPause,
    SubscriptionPlan,
    SubscriptionPlanAvailability,
    SubscriptionPlanPrice,
)


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    organization = serializers.PrimaryKeyRelatedField(
        queryset=Organization.objects.all(),
    )
    benefits = serializers.ListField(
        child=serializers.CharField(max_length=300),
        required=False,
    )
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = SubscriptionPlan
        fields = (
            "id",
            "organization",
            "name",
            "code",
            "description",
            "category",
            "duration_value",
            "duration_unit",
            "benefits",
            "allow_pause",
            "max_pause_days",
            "max_pause_count",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        instance = self.instance or SubscriptionPlan()
        for field, value in attrs.items():
            setattr(instance, field, value)
        organization = attrs.get("organization", getattr(instance, "organization", None))
        code = attrs.get("code", getattr(instance, "code", ""))
        if organization and code:
            matching_plans = SubscriptionPlan.objects.filter(
                organization=organization,
                code=code.strip().upper(),
            )
            if self.instance:
                matching_plans = matching_plans.exclude(pk=self.instance.pk)
            if matching_plans.exists():
                raise serializers.ValidationError(
                    {"code": "Ce code est déjà utilisé dans cette organisation."}
                )
        try:
            instance.full_clean(
                exclude=("created_by", "created_at", "updated_at"),
                validate_unique=False,
                validate_constraints=False,
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            ) from exc
        return attrs


class SubscriptionPlanAvailabilitySerializer(serializers.ModelSerializer):
    establishment_id = serializers.PrimaryKeyRelatedField(
        source="establishment",
        queryset=Establishment.objects.all(),
    )

    class Meta:
        model = SubscriptionPlanAvailability
        fields = ("id", "establishment_id", "is_available", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")


class SubscriptionPlanPriceSerializer(serializers.ModelSerializer):
    establishment_id = serializers.PrimaryKeyRelatedField(
        source="establishment",
        queryset=Establishment.objects.all(),
    )
    currency = serializers.CharField(read_only=True)
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = SubscriptionPlanPrice
        fields = (
            "id",
            "establishment_id",
            "amount",
            "currency",
            "valid_from",
            "valid_until",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "currency",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        )

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Le tarif doit être strictement positif.")
        return value


class SubscriptionCreateSerializer(serializers.Serializer):
    client_id = serializers.PrimaryKeyRelatedField(
        source="client",
        queryset=Client.objects.all(),
    )
    plan_id = serializers.PrimaryKeyRelatedField(
        source="plan",
        queryset=SubscriptionPlan.objects.all(),
    )
    establishment_id = serializers.PrimaryKeyRelatedField(
        source="establishment",
        queryset=Establishment.objects.all(),
    )
    start_date = serializers.DateField(required=False)
    discount_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default=Decimal("0.00"),
    )
    discount_reason = serializers.CharField(max_length=300, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    authorized_establishment_ids = serializers.PrimaryKeyRelatedField(
        source="authorized_establishments",
        queryset=Establishment.objects.all(),
        many=True,
        required=False,
    )


class SubscriptionRenewSerializer(serializers.Serializer):
    plan_id = serializers.PrimaryKeyRelatedField(
        source="plan",
        queryset=SubscriptionPlan.objects.all(),
    )
    establishment_id = serializers.PrimaryKeyRelatedField(
        source="establishment",
        queryset=Establishment.objects.all(),
    )
    start_date = serializers.DateField(required=False)
    discount_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default=Decimal("0.00"),
    )
    discount_reason = serializers.CharField(max_length=300, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    authorized_establishment_ids = serializers.PrimaryKeyRelatedField(
        source="authorized_establishments",
        queryset=Establishment.objects.all(),
        many=True,
        required=False,
    )


class SubscriptionChangePlanSerializer(SubscriptionRenewSerializer):
    effective_date = serializers.DateField(required=False)
    reason = serializers.CharField(max_length=500)


class ManualActivationSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)

    def validate_reason(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le motif est obligatoire.")
        return value


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)

    def validate_reason(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le motif est obligatoire.")
        return value


class PauseSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)
    planned_resume_date = serializers.DateField(required=False, allow_null=True)

    def validate_reason(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le motif est obligatoire.")
        return value


class ResumeSerializer(serializers.Serializer):
    actual_resume_date = serializers.DateField(required=False)


class SubscriptionEstablishmentWriteSerializer(serializers.Serializer):
    establishment_id = serializers.PrimaryKeyRelatedField(
        queryset=Establishment.objects.all(),
    )
    is_active = serializers.BooleanField(default=True)


class SubscriptionEstablishmentSerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(read_only=True)
    establishment_name = serializers.CharField(source="establishment.name", read_only=True)
    establishment_code = serializers.CharField(source="establishment.code", read_only=True)

    class Meta:
        model = SubscriptionEstablishment
        fields = (
            "establishment_id",
            "establishment_name",
            "establishment_code",
            "is_active",
            "created_at",
            "updated_at",
        )


class SubscriptionPauseSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPause
        fields = (
            "id",
            "start_date",
            "planned_resume_date",
            "actual_resume_date",
            "closed_at",
            "closure_reason",
            "reason",
            "extension_days",
            "started_by",
            "resumed_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class SubscriptionEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = SubscriptionEvent
        fields = (
            "id",
            "event_type",
            "occurred_at",
            "actor",
            "actor_name",
            "old_values",
            "new_values",
            "reason",
        )
        read_only_fields = fields

    def get_actor_name(self, event):
        if event.actor is None:
            return None
        return event.actor.get_full_name() or event.actor.email


class SubscriptionSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(read_only=True)
    client_id = serializers.UUIDField(read_only=True)
    establishment_id = serializers.UUIDField(read_only=True)
    client_name = serializers.SerializerMethodField()
    establishment_name = serializers.CharField(source="establishment.name", read_only=True)
    plan = serializers.UUIDField(source="plan_id", read_only=True)
    previous_subscription = serializers.UUIDField(
        source="previous_subscription_id",
        read_only=True,
    )
    authorized_establishments = SubscriptionEstablishmentSerializer(
        source="establishment_access",
        many=True,
        read_only=True,
    )
    current_pause = serializers.SerializerMethodField()
    notes = serializers.CharField(read_only=True)

    class Meta:
        model = Subscription
        fields = (
            "id",
            "number",
            "organization_id",
            "client_id",
            "client_name",
            "plan",
            "plan_name_snapshot",
            "plan_code_snapshot",
            "establishment_id",
            "establishment_name",
            "previous_subscription",
            "subscribed_at",
            "start_date",
            "end_date",
            "duration_value_snapshot",
            "duration_unit_snapshot",
            "original_amount",
            "currency",
            "discount_amount",
            "amount_due",
            "discount_reason",
            "status",
            "authorized_establishments",
            "current_pause",
            "registered_by",
            "notes",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_client_name(self, subscription):
        return f"{subscription.client.first_name} {subscription.client.last_name}".strip()

    def get_current_pause(self, subscription):
        pause = next(
            (
                item
                for item in subscription.pauses.all()
                if item.actual_resume_date is None and item.closed_at is None
            ),
            None,
        )
        if pause is None:
            return None
        return SubscriptionPauseSerializer(pause).data

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request and not request.user.is_superuser:
            is_owner = instance.organization.owner_id == request.user.pk
            can_view_notes = is_owner
            if not can_view_notes:
                from .permissions import has_subscription_permission

                can_view_notes = has_subscription_permission(
                    request.user,
                    instance,
                    "view_subscription_notes",
                )
            if not can_view_notes:
                data.pop("notes", None)
            if not is_owner:
                from .permissions import establishments_with_subscription_permission

                visible_ids = set(
                    str(establishment_id)
                    for establishment_id in establishments_with_subscription_permission(
                        request.user,
                        "view_subscription",
                    ).values_list("pk", flat=True)
                )
                data["authorized_establishments"] = [
                    establishment
                    for establishment in data["authorized_establishments"]
                    if establishment["establishment_id"] in visible_ids
                ]
                if str(instance.establishment_id) not in visible_ids:
                    data["establishment_id"] = None
                    data["establishment_name"] = None
        return data
