from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from django.db.models import Sum, Count
from drf_yasg.utils import no_body, swagger_auto_schema

from accounts.permissions import has_establishment_permission
from clients.models import Client
from inventory.models import Product
from .models import *
from .permissions import sales_establishments
from .serializers import *
from .services import finalize_sale, confirm_sale_payment, cancel_sale


def _establishment(user, establishment_id, codename="manage_sales"):
    return get_object_or_404(
        sales_establishments(user, codename),
        pk=establishment_id,
        is_active=True,
    )


def _call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail) from exc


class SaleViewSet(viewsets.ModelViewSet):
    serializer_class = SaleSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        scope = sales_establishments(self.request.user, "view_sales")
        return Sale.objects.filter(establishment__in=scope).prefetch_related("lines")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment = data["establishment"]
        if not has_establishment_permission(request.user, establishment, "manage_sales"):
            raise PermissionDenied()
        try:
            operational_currency = establishment.settings.currency
        except Exception:
            raise ValidationError({"establishment": "La devise opérationnelle n'est pas configurée."})
        if data["currency"] != operational_currency:
            raise ValidationError({"currency": "La devise doit correspondre à celle de l'établissement."})
        lines = data.pop("lines")
        client = data.get("client")
        if client and client.organization_id != establishment.organization_id:
            raise ValidationError({"client": "Le client appartient à une autre organisation."})
        subtotal = Decimal("0")
        tax = Decimal("0")
        total_discount = Decimal(str(data.get("discount", "0")))
        sale = Sale.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            cashier=request.user,
            client=client,
            number=data["number"],
            currency=data["currency"],
            status=Sale.Status.DRAFT,
            idempotency_key=data.get("idempotency_key", ""),
            discount=total_discount,
        )
        for item in lines:
            product = item["product"]
            if not product.is_active:
                raise ValidationError({"product": "Un produit archivé ne peut pas être vendu."})
            if product.organization_id != establishment.organization_id:
                raise ValidationError({"product": "Le produit appartient à une autre organisation."})
            quantity = item["quantity"]
            unit_price = item.get("unit_price", product.sale_price)
            # The catalog price is authoritative. The POS API does not expose
            # an override/discount approval workflow, so clients cannot alter
            # the financial basis by posting arbitrary line amounts.
            unit_price = product.sale_price
            line_discount = Decimal("0")
            line_tax = Decimal("0")
            line_total = quantity * unit_price - line_discount + line_tax
            if line_total < 0:
                raise ValidationError({"lines": "Le total d'une ligne ne peut pas être négatif."})
            SaleLine.objects.create(
                sale=sale,
                product=product,
                quantity=quantity,
                unit_price=unit_price,
                discount=line_discount,
                tax=line_tax,
                line_total=line_total,
            )
            subtotal += quantity * unit_price
            tax += line_tax
        sale.subtotal = subtotal
        sale.tax = tax
        sale.total = max(Decimal("0"), subtotal - total_discount + tax)
        sale.save(update_fields=["subtotal", "tax", "total", "updated_at"])
        return Response(SaleSerializer(sale).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=SaleFinalizeSerializer)
    def finalize(self, request, pk=None):
        serializer = SaleFinalizeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sale = get_object_or_404(self.get_queryset(), pk=pk)
        sale = _call(finalize_sale,
            sale=sale,
            actor=request.user,
            payment_method_code=data.get("payment_method_code"),
            cash_session_id=data.get("cash_session_id"),
            idempotency_key=data.get("idempotency_key", ""),
            auto_confirm=data.get("auto_confirm", False),
        )
        return Response(SaleSerializer(sale).data)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=no_body)
    def confirm_payment(self, request, pk=None):
        sale = get_object_or_404(self.get_queryset(), pk=pk)
        sale = _call(confirm_sale_payment, sale=sale, actor=request.user)
        return Response(SaleSerializer(sale).data)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=SaleReasonSerializer)
    def cancel(self, request, pk=None):
        serializer = SaleReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sale = get_object_or_404(self.get_queryset(), pk=pk)
        sale = _call(
            cancel_sale,
            sale=sale,
            actor=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(SaleSerializer(sale).data)

    @action(detail=True, methods=["get"])
    def ticket(self, request, pk=None):
        sale = get_object_or_404(self.get_queryset(), pk=pk)
        settings_obj = getattr(sale.establishment, "settings", None)
        return Response({
            "establishment": {
                "name": getattr(settings_obj, "display_name", "") or sale.establishment.name,
                "address": getattr(settings_obj, "address", ""),
                "phone": getattr(settings_obj, "phone", ""),
            },
            "number": sale.number,
            "created_at": sale.created_at,
            "cashier": sale.cashier.email,
            "client_id": sale.client_id,
            "lines": [
                {
                    "product": line.product.name,
                    "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price),
                    "discount": str(line.discount),
                    "tax": str(line.tax),
                    "line_total": str(line.line_total),
                }
                for line in sale.lines.select_related("product")
            ],
            "subtotal": str(sale.subtotal),
            "discount": str(sale.discount),
            "tax": str(sale.tax),
            "total": str(sale.total),
            "currency": sale.currency,
            "status": sale.status,
        })


class SaleReturnViewSet(viewsets.ModelViewSet):
    serializer_class = SaleReturnSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        scope = sales_establishments(self.request.user, "view_sales")
        return SaleReturn.objects.filter(establishment__in=scope).prefetch_related("lines")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        sale = data["sale"]
        establishment = data["establishment"]
        if sale.establishment_id != establishment.pk:
            raise ValidationError({"sale": "La vente appartient à un autre établissement."})
        if not has_establishment_permission(request.user, establishment, "process_returns"):
            raise PermissionDenied()
        lines = data.pop("lines")
        if any(line["sale_line"].sale_id != sale.pk for line in lines):
            raise ValidationError(
                {"lines": "Chaque ligne retournée doit appartenir à la vente sélectionnée."}
            )
        sale_return = SaleReturn.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            sale=sale,
            number=data["number"],
            reason=data["reason"],
            idempotency_key=data["idempotency_key"],
            created_by=request.user,
        )
        for line in lines:
            SaleReturnLine.objects.create(sale_return=sale_return, **line)
        return Response(SaleReturnSerializer(sale_return).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    @swagger_auto_schema(request_body=SaleReturnApprovalSerializer)
    def approve(self, request, pk=None):
        serializer = SaleReturnApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        from .services import approve_sale_return
        sale_return = get_object_or_404(self.get_queryset(), pk=pk)
        sale_return = _call(
            approve_sale_return,
            sale_return=sale_return,
            actor=request.user,
            cash_session_id=data.get("cash_session_id"),
            confirm=data.get("confirm", True),
        )
        return Response(SaleReturnSerializer(sale_return).data)


class SalesReportView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "reports"

    def get(self, request):
        establishment_id = request.query_params.get("establishment_id")
        if not establishment_id:
            raise ValidationError({"establishment_id": "Ce paramètre est requis."})
        establishment = get_object_or_404(
            sales_establishments(request.user, "view_sales"),
            pk=establishment_id,
            is_active=True,
        )
        queryset = Sale.objects.filter(establishment=establishment)
        start = request.query_params.get("start_date")
        end = request.query_params.get("end_date")
        if start:
            queryset = queryset.filter(created_at__date__gte=start)
        if end:
            queryset = queryset.filter(created_at__date__lte=end)
        finalized = queryset.filter(status=Sale.Status.FINALIZED)
        return Response({
            "establishment_id": establishment.pk,
            "currency": getattr(establishment.settings, "currency", ""),
            "sales_count": finalized.count(),
            "revenue": str(finalized.aggregate(total=Sum("total"))["total"] or Decimal("0")),
            "best_selling_products": list(
                finalized.filter(lines__isnull=False)
                .values("lines__product__name")
                .annotate(quantity=Sum("lines__quantity"))
                .order_by("-quantity")[:10]
            ),
            "returns_count": SaleReturn.objects.filter(establishment=establishment).count(),
        })
