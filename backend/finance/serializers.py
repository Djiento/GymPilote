from rest_framework import serializers

from .models import (
    CashMovement,
    CashRegister,
    CashSession,
    Expense,
    ExpenseAttachment,
    ExpenseCategory,
    FinancialAuditEvent,
    FinancialSettings,
    Payment,
    PaymentAllocation,
    PaymentMethod,
    Receipt,
    Refund,
    RefundReceipt,
)


class PaymentMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentMethod
        fields = ("id", "code", "name", "is_active", "requires_reference")
        read_only_fields = fields


class PaymentMethodConfigSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    payment_method_code = serializers.CharField(max_length=32)
    is_active = serializers.BooleanField()


class FinancialSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialSettings
        fields = (
            "allow_partial_subscription_activation",
            "minimum_subscription_deposit_percent",
            "cash_variance_comment_required",
        )


class PaymentAllocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentAllocation
        fields = ("id", "subscription", "amount", "currency", "created_at")
        read_only_fields = fields


class PaymentReadSerializer(serializers.ModelSerializer):
    payment_method_code = serializers.CharField(source="payment_method.code", read_only=True)
    payment_method_name = serializers.CharField(source="payment_method.name", read_only=True)
    client_name = serializers.SerializerMethodField()
    allocations = PaymentAllocationSerializer(many=True, read_only=True)

    def get_client_name(self, obj):
        return str(obj.client)

    class Meta:
        model = Payment
        fields = (
            "id",
            "organization",
            "establishment",
            "client",
            "client_name",
            "reference",
            "amount",
            "currency",
            "payment_method",
            "payment_method_code",
            "payment_method_name",
            "status",
            "provider_reference",
            "provider_transaction_id",
            "customer_phone",
            "card_type",
            "check_number",
            "bank_name",
            "issuer_name",
            "instrument_issue_date",
            "transfer_date",
            "recipient_account_mask",
            "instrument_status",
            "description",
            "recorded_by",
            "confirmed_by",
            "confirmed_at",
            "created_at",
            "cash_session",
            "allocations",
        )
        read_only_fields = fields


class PaymentCreateSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    client_id = serializers.UUIDField()
    payment_method_code = serializers.CharField(max_length=32)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField(max_length=3)
    cash_session_id = serializers.UUIDField(required=False)
    subscription_id = serializers.UUIDField(required=False)
    allocation_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False
    )
    idempotency_key = serializers.CharField(max_length=100, required=False, allow_blank=False)
    provider_reference = serializers.CharField(max_length=120, required=False, allow_blank=True)
    provider_transaction_id = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )
    customer_phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    card_type = serializers.CharField(max_length=30, required=False, allow_blank=True)
    check_number = serializers.CharField(max_length=80, required=False, allow_blank=True)
    bank_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    issuer_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    instrument_issue_date = serializers.DateField(required=False, allow_null=True)
    transfer_date = serializers.DateField(required=False, allow_null=True)
    recipient_account_mask = serializers.CharField(
        max_length=40, required=False, allow_blank=True
    )
    instrument_status = serializers.CharField(max_length=20, required=False, allow_blank=True)
    description = serializers.CharField(max_length=300, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate_card_type(self, value):
        return value.strip()

    def validate_recipient_account_mask(self, value):
        digits = "".join(character for character in value if character.isdigit())
        if len(digits) > 4 and not any(marker in value for marker in ("*", "•", "x", "X")):
            raise serializers.ValidationError(
                "Ne transmettez pas le numéro complet du compte; utilisez une valeur masquée."
            )
        return value


class PaymentConfirmationSerializer(serializers.Serializer):
    provider_reference = serializers.CharField(max_length=120, required=False, allow_blank=True)
    provider_transaction_id = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )
    customer_phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    card_type = serializers.CharField(max_length=30, required=False, allow_blank=True)
    check_number = serializers.CharField(max_length=80, required=False, allow_blank=True)
    bank_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    instrument_issue_date = serializers.DateField(required=False, allow_null=True)
    transfer_date = serializers.DateField(required=False, allow_null=True)
    instrument_status = serializers.CharField(max_length=20, required=False, allow_blank=True)


class RefundReadSerializer(serializers.ModelSerializer):
    payment_reference = serializers.CharField(source="payment.reference", read_only=True)

    class Meta:
        model = Refund
        fields = (
            "id",
            "organization",
            "establishment",
            "payment",
            "payment_reference",
            "payment_method",
            "cash_session",
            "reference",
            "amount",
            "currency",
            "reason",
            "provider_reference",
            "status",
            "created_by",
            "confirmed_by",
            "confirmed_at",
            "created_at",
        )
        read_only_fields = fields


class RefundCreateSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    reason = serializers.CharField(max_length=500)
    cash_session_id = serializers.UUIDField(required=False)
    provider_reference = serializers.CharField(max_length=120, required=False, allow_blank=True)


class CashRegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashRegister
        fields = (
            "id",
            "organization",
            "establishment",
            "name",
            "code",
            "currency",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "organization", "created_at", "updated_at")


class CashSessionSerializer(serializers.ModelSerializer):
    cash_register_name = serializers.CharField(source="cash_register.name", read_only=True)

    class Meta:
        model = CashSession
        fields = (
            "id",
            "organization",
            "establishment",
            "cash_register",
            "cash_register_name",
            "opened_by",
            "opened_at",
            "opening_amount",
            "opening_comment",
            "status",
            "closed_at",
            "closed_by",
            "theoretical_amount",
            "counted_amount",
            "variance",
            "closing_comment",
        )
        read_only_fields = fields


class CashMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashMovement
        fields = (
            "id",
            "cash_register",
            "session",
            "movement_type",
            "amount",
            "currency",
            "reference",
            "description",
            "payment",
            "refund",
            "expense",
            "created_by",
            "created_at",
        )
        read_only_fields = fields


class CashOpenSerializer(serializers.Serializer):
    opening_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True)


class CashCloseSerializer(serializers.Serializer):
    counted_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True)


class CashReopenSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class CashMovementCreateSerializer(serializers.Serializer):
    movement_type = serializers.ChoiceField(choices=CashMovement.Type.choices)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    description = serializers.CharField(max_length=500)


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ("id", "organization", "name", "code", "is_active", "created_at")
        read_only_fields = ("id", "organization", "created_at")


class ExpenseCategoryCreateSerializer(serializers.Serializer):
    organization_id = serializers.UUIDField()
    name = serializers.CharField(max_length=100)
    code = serializers.CharField(max_length=32)
    is_active = serializers.BooleanField(default=True)


class ExpenseReadSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = Expense
        fields = (
            "id",
            "organization",
            "establishment",
            "category",
            "category_name",
            "payment_method",
            "cash_session",
            "reference",
            "label",
            "description",
            "supplier",
            "amount",
            "currency",
            "expense_date",
            "status",
            "created_by",
            "approved_by",
            "paid_by",
            "paid_at",
            "cancellation_reason",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class ExpenseCreateSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    category_id = serializers.UUIDField()
    label = serializers.CharField(max_length=180)
    description = serializers.CharField(required=False, allow_blank=True)
    supplier = serializers.CharField(max_length=180, required=False, allow_blank=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField(max_length=3)
    expense_date = serializers.DateField(required=False)


class ExpenseUpdateSerializer(serializers.Serializer):
    category_id = serializers.UUIDField(required=False)
    label = serializers.CharField(max_length=180, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    supplier = serializers.CharField(max_length=180, required=False, allow_blank=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    currency = serializers.CharField(max_length=3, required=False)
    expense_date = serializers.DateField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Au moins un champ doit être fourni.")
        return attrs


class ExpenseAttachmentSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True)

    class Meta:
        model = ExpenseAttachment
        fields = ("id", "expense", "file", "original_name", "created_at")
        read_only_fields = ("id", "expense", "original_name", "created_at")


class FinancialAuditEventSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True)

    class Meta:
        model = FinancialAuditEvent
        fields = (
            "id",
            "organization",
            "establishment",
            "entity_type",
            "object_id",
            "event_type",
            "actor",
            "actor_email",
            "old_values",
            "new_values",
            "reason",
            "occurred_at",
        )
        read_only_fields = fields
