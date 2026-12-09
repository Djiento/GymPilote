from rest_framework import serializers
from .models import *


class PurchaseReceiptRequestSerializer(serializers.Serializer):
    quantities = serializers.DictField(
        child=serializers.DecimalField(max_digits=12, decimal_places=3)
    )
    idempotency_key = serializers.CharField(max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True)


class ProductCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = "__all__"
        read_only_fields = ["id"]


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = "__all__"
        read_only_fields = ["id", "organization", "created_at", "updated_at"]

    def validate_sale_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Le prix de vente ne peut pas être négatif.")
        return value


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"
        read_only_fields = ["id", "organization"]


class PurchaseOrderLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseOrderLine
        fields = "__all__"
        read_only_fields = ["id", "order", "received_quantity"]


class PurchaseOrderSerializer(serializers.ModelSerializer):
    lines = PurchaseOrderLineSerializer(many=True)
    class Meta:
        model = PurchaseOrder
        fields = "__all__"
        read_only_fields = ["id", "organization", "created_by", "created_at", "updated_at", "status"]


class StockBalanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockBalance
        fields = "__all__"
        read_only_fields = ["id", "organization"]


class StockMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockMovement
        fields = "__all__"
        read_only_fields = (
            "id",
            "organization",
            "establishment",
            "product",
            "movement_type",
            "quantity",
            "unit_cost",
            "source_type",
            "source_id",
            "reason",
            "actor",
            "created_at",
        )


class StockTransferLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockTransferLine
        fields = "__all__"
        read_only_fields = ["id", "transfer"]


class StockTransferSerializer(serializers.ModelSerializer):
    lines = StockTransferLineSerializer(many=True)
    class Meta:
        model = StockTransfer
        fields = "__all__"
        read_only_fields = ["id", "organization", "responsible"]


class InventoryLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InventoryLine
        fields = "__all__"
        read_only_fields = ["id", "session", "theoretical_quantity"]


class InventorySessionSerializer(serializers.ModelSerializer):
    lines = InventoryLineSerializer(many=True)
    class Meta:
        model = InventorySession
        fields = "__all__"
        read_only_fields = [
            "id",
            "organization",
            "created_by",
            "validated_by",
            "validated_at",
            "status",
        ]
