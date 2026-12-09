from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from drf_yasg.utils import no_body, swagger_auto_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError as APIValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import has_establishment_permission
from establishments.models import Establishment
from .models import *
from .permissions import inventory_establishments
from .serializers import *
from .services import receive_purchase_order, validate_purchase_order, validate_transfer, receive_transfer, validate_inventory, adjust_stock


def _establishment(user, establishment_id, codename="manage_inventory"):
    return get_object_or_404(
        inventory_establishments(user, codename),
        pk=establishment_id,
        is_active=True,
    )


def _call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        if isinstance(detail, dict) and "permission" in detail:
            raise PermissionDenied(detail["permission"]) from exc
        raise APIValidationError(detail) from exc


class ProductCategoryViewSet(viewsets.ModelViewSet):
    serializer_class = ProductCategorySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return ProductCategory.objects.filter(organization__establishments__in=scope).distinct()

    def _require_org_write(self, organization):
        if not inventory_establishments(self.request.user, "manage_inventory").filter(
            organization=organization
        ).exists():
            raise PermissionDenied()

    def perform_create(self, serializer):
        self._require_org_write(serializer.validated_data["organization"])
        serializer.save()

    def perform_update(self, serializer):
        self._require_org_write(serializer.instance.organization)
        serializer.save(organization=serializer.instance.organization)

    def perform_destroy(self, instance):
        self._require_org_write(instance.organization)
        instance.delete()


class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return Product.objects.filter(
            organization__establishments__in=scope
        ).distinct()

    def perform_create(self, serializer):
        establishment_id = self.request.data.get("establishment_id")
        establishment = _establishment(self.request.user, establishment_id, "manage_inventory")
        category = serializer.validated_data["category"]
        if category.organization_id != establishment.organization_id:
            raise PermissionDenied("La catégorie appartient à une autre organisation.")
        serializer.save(organization=establishment.organization)

    def perform_update(self, serializer):
        product = serializer.instance
        if not inventory_establishments(self.request.user, "manage_inventory").filter(
            organization=product.organization
        ).exists():
            raise PermissionDenied()
        category = serializer.validated_data.get("category", product.category)
        if category.organization_id != product.organization_id:
            raise PermissionDenied("La catégorie appartient à une autre organisation.")
        serializer.save(organization=product.organization)

    def perform_destroy(self, instance):
        if not inventory_establishments(self.request.user, "manage_inventory").filter(
            organization=instance.organization
        ).exists():
            raise PermissionDenied()
        instance.delete()


class SupplierViewSet(viewsets.ModelViewSet):
    serializer_class = SupplierSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return Supplier.objects.filter(organization__establishments__in=scope).distinct()

    def perform_create(self, serializer):
        establishment = _establishment(self.request.user, self.request.data.get("establishment_id"), "manage_suppliers")
        serializer.save(organization=establishment.organization)

    def perform_update(self, serializer):
        supplier = serializer.instance
        if not inventory_establishments(self.request.user, "manage_suppliers").filter(
            organization=supplier.organization
        ).exists():
            raise PermissionDenied()
        serializer.save(organization=supplier.organization)

    def perform_destroy(self, instance):
        if not inventory_establishments(self.request.user, "manage_suppliers").filter(
            organization=instance.organization
        ).exists():
            raise PermissionDenied()
        instance.delete()


class PurchaseOrderViewSet(viewsets.ModelViewSet):
    serializer_class = PurchaseOrderSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return PurchaseOrder.objects.filter(establishment__in=scope).prefetch_related("lines")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment = _establishment(request.user, request.data.get("establishment_id"), "manage_purchase_orders")
        lines = data.pop("lines")
        supplier = data["supplier"]
        if supplier.organization_id != establishment.organization_id:
            raise PermissionDenied("Le fournisseur appartient à une autre organisation.")
        order = PurchaseOrder.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            created_by=request.user,
            supplier=supplier,
            **{key: value for key, value in data.items() if key not in {"supplier", "establishment"}},
        )
        for line in lines:
            product = line["product"]
            if product.organization_id != establishment.organization_id:
                raise PermissionDenied("Le produit appartient à une autre organisation.")
            PurchaseOrderLine.objects.create(order=order, **line)
        return Response(PurchaseOrderSerializer(order).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        order = serializer.instance
        if order.status != PurchaseOrder.Status.DRAFT:
            raise APIValidationError({"status": "Seule une commande brouillon peut être modifiée."})
        if not has_establishment_permission(self.request.user, order.establishment, "manage_purchase_orders"):
            raise PermissionDenied()
        serializer.save(
            organization=order.organization,
            establishment=order.establishment,
            created_by=order.created_by,
        )

    def perform_destroy(self, instance):
        if instance.status != PurchaseOrder.Status.DRAFT:
            raise APIValidationError({"status": "Seule une commande brouillon peut être supprimée."})
        if not has_establishment_permission(self.request.user, instance.establishment, "manage_purchase_orders"):
            raise PermissionDenied()
        instance.delete()

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=no_body)
    def validate_order(self, request, pk=None):
        order = get_object_or_404(self.get_queryset(), pk=pk)
        order = _call(validate_purchase_order, order=order, actor=request.user)
        return Response(PurchaseOrderSerializer(order).data)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=PurchaseReceiptRequestSerializer)
    def receive(self, request, pk=None):
        serializer = PurchaseReceiptRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = get_object_or_404(self.get_queryset(), pk=pk)
        receipt = _call(
            receive_purchase_order,
            order=order,
            quantities=data["quantities"],
            actor=request.user,
            idempotency_key=data["idempotency_key"],
            notes=data.get("notes", ""),
        )
        return Response({"id": receipt.pk, "order_status": order.status}, status=status.HTTP_201_CREATED)


class StockBalanceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockBalanceSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return StockBalance.objects.filter(establishment__in=scope).select_related("product", "establishment")

    @action(detail=False, methods=["get"])
    def valuation(self, request):
        establishment_id = request.query_params.get("establishment_id")
        if not establishment_id:
            raise APIValidationError({"establishment_id": "Ce paramètre est requis."})
        establishment = _establishment(request.user, establishment_id, "view_inventory")
        balances = StockBalance.objects.filter(establishment=establishment)
        total = sum((balance.quantity * balance.average_cost for balance in balances), Decimal("0"))
        return Response({
            "establishment_id": establishment.pk,
            "currency": establishment.settings.currency,
            "method": "CUMP",
            "valuation": str(total),
        })

    @action(detail=False, methods=["get"])
    def alerts(self, request):
        establishment_id = request.query_params.get("establishment_id")
        if not establishment_id:
            raise APIValidationError({"establishment_id": "Ce paramètre est requis."})
        establishment = _establishment(request.user, establishment_id, "view_inventory")
        alert_balances = StockBalance.objects.filter(
            establishment=establishment,
            quantity__lte=F("product__alert_quantity"),
        ).select_related("product")
        return Response({
            "results": [
                {
                    "product_id": balance.product_id,
                    "name": balance.product.name,
                    "quantity": str(balance.quantity),
                    "alert_quantity": balance.product.alert_quantity,
                    "status": "OUT_OF_STOCK" if balance.quantity <= 0 else "LOW_STOCK",
                }
                for balance in alert_balances
            ]
        })


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockMovementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return StockMovement.objects.filter(establishment__in=scope).select_related("product", "actor")


class StockTransferViewSet(viewsets.ModelViewSet):
    serializer_class = StockTransferSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return StockTransfer.objects.filter(source__in=scope).prefetch_related("lines")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        lines = data.pop("lines")
        source = data["source"]
        destination = data["destination"]
        if source.organization_id != destination.organization_id:
            raise APIValidationError({"destination": "Les établissements doivent appartenir à la même organisation."})
        if not has_establishment_permission(request.user, source, "manage_stock_transfers"):
            raise PermissionDenied()
        if any(
            line["product"].organization_id != source.organization_id
            for line in lines
        ):
            raise APIValidationError(
                {"lines": "Chaque produit doit appartenir à l'organisation du transfert."}
            )
        transfer = StockTransfer.objects.create(
            organization=source.organization,
            responsible=request.user,
            source=source,
            destination=destination,
            **{key: value for key, value in data.items() if key not in {"source", "destination"}},
        )
        for line in lines:
            StockTransferLine.objects.create(transfer=transfer, **line)
        return Response(StockTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=no_body)
    def validate_transfer(self, request, pk=None):
        transfer = get_object_or_404(self.get_queryset(), pk=pk)
        transfer = _call(validate_transfer, transfer=transfer, actor=request.user)
        return Response(StockTransferSerializer(transfer).data)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=no_body)
    def receive(self, request, pk=None):
        incoming_scope = inventory_establishments(
            request.user,
            "manage_stock_transfers",
        )
        transfer = get_object_or_404(
            StockTransfer.objects.filter(destination__in=incoming_scope),
            pk=pk,
        )
        transfer = _call(receive_transfer, transfer=transfer, actor=request.user)
        return Response(StockTransferSerializer(transfer).data)


class InventorySessionViewSet(viewsets.ModelViewSet):
    serializer_class = InventorySessionSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        scope = inventory_establishments(self.request.user, "view_inventory")
        return InventorySession.objects.filter(establishment__in=scope).prefetch_related("lines")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment = data["establishment"]
        if not has_establishment_permission(request.user, establishment, "manage_inventory_counts"):
            raise PermissionDenied()
        lines = data.pop("lines")
        if any(
            line["product"].organization_id != establishment.organization_id
            for line in lines
        ):
            raise APIValidationError(
                {"lines": "Chaque produit doit appartenir à l'organisation de l'établissement."}
            )
        data.pop("establishment")
        session = InventorySession.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            created_by=request.user,
            **data,
        )
        for line in lines:
            balance = StockBalance.objects.filter(establishment=establishment, product=line["product"]).first()
            theoretical = balance.quantity if balance else 0
            InventoryLine.objects.create(
                session=session,
                product=line["product"],
                theoretical_quantity=theoretical,
                counted_quantity=line["counted_quantity"],
                comment=line.get("comment", ""),
            )
        return Response(InventorySessionSerializer(session).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=no_body)
    def validate_inventory(self, request, pk=None):
        session = get_object_or_404(self.get_queryset(), pk=pk)
        session = _call(validate_inventory, session=session, actor=request.user)
        return Response(InventorySessionSerializer(session).data)
