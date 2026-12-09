import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from establishments.models import CURRENCY_CHOICES


class Sale(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        PENDING_PAYMENT = "PENDING_PAYMENT", "Paiement en attente"
        FINALIZED = "FINALIZED", "Finalisée"
        CANCELLED = "CANCELLED", "Annulée"
        REFUNDED = "REFUNDED", "Remboursée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="sales")
    establishment = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT, related_name="sales")
    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="sales", blank=True, null=True)
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales")
    number = models.CharField(max_length=40)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment = models.ForeignKey("finance.Payment", on_delete=models.PROTECT, related_name="sales", blank=True, null=True)
    idempotency_key = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("view_sales", "Peut consulter les ventes"),
            ("manage_sales", "Peut effectuer les ventes"),
            ("process_returns", "Peut traiter les retours"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="unique_sale_number_org"),
            models.UniqueConstraint(fields=["organization", "idempotency_key"], condition=~Q(idempotency_key=""), name="unique_sale_idempotency_org"),
            models.CheckConstraint(condition=Q(total__gte=0), name="sale_total_nonnegative"),
        ]


class SaleLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sale", "product"], name="unique_sale_product"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sale_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="sale_unit_price_nonnegative"),
        ]


class SaleReturn(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        APPROVED = "APPROVED", "Approuvé"
        REJECTED = "REJECTED", "Refusé"
        REFUNDED = "REFUNDED", "Remboursé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    establishment = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT)
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    number = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reason = models.CharField(max_length=500)
    refund = models.ForeignKey("finance.Refund", on_delete=models.PROTECT, related_name="sale_returns", blank=True, null=True)
    idempotency_key = models.CharField(max_length=100)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="unique_sale_return_number"),
            models.UniqueConstraint(fields=["organization", "idempotency_key"], name="unique_sale_return_idempotency"),
        ]


class SaleReturnLine(models.Model):
    sale_return = models.ForeignKey(SaleReturn, on_delete=models.CASCADE, related_name="lines")
    sale_line = models.ForeignKey(SaleLine, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="sale_return_quantity_positive")]
