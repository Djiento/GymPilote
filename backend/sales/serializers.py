from rest_framework import serializers
from .models import *


class SaleFinalizeSerializer(serializers.Serializer):
    payment_method_code = serializers.CharField(max_length=32, required=False)
    cash_session_id = serializers.UUIDField(required=False, allow_null=True)
    idempotency_key = serializers.CharField(max_length=100, required=False, allow_blank=True)
    auto_confirm = serializers.BooleanField(required=False, default=False)


class SaleReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True)


class SaleReturnApprovalSerializer(serializers.Serializer):
    cash_session_id = serializers.UUIDField(required=False, allow_null=True)
    confirm = serializers.BooleanField(required=False, default=True)


class SaleLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleLine
        fields = "__all__"
        read_only_fields = [
            "id",
            "sale",
            "unit_price",
            "discount",
            "tax",
            "line_total",
        ]


class SaleSerializer(serializers.ModelSerializer):
    lines = SaleLineSerializer(many=True)
    class Meta:
        model = Sale
        fields = "__all__"
        read_only_fields = [
            "id",
            "organization",
            "cashier",
            "status",
            "subtotal",
            "discount",
            "tax",
            "total",
            "payment",
            "created_at",
            "updated_at",
        ]


class SaleReturnLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleReturnLine
        fields = "__all__"
        read_only_fields = ["id", "sale_return"]


class SaleReturnSerializer(serializers.ModelSerializer):
    lines = SaleReturnLineSerializer(many=True)
    class Meta:
        model = SaleReturn
        fields = "__all__"
        read_only_fields = [
            "id",
            "organization",
            "status",
            "refund",
            "created_by",
            "created_at",
        ]
