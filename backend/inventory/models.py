import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from establishments.models import CURRENCY_CHOICES


class ProductCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="product_categories")
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="unique_inventory_category_org")]
        ordering = ["name"]


class Product(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(ProductCategory, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=180)
    sku = models.CharField(max_length=80)
    barcode = models.CharField(max_length=80, blank=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=30, default="UNIT")
    purchase_price = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    sale_price = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    alert_quantity = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="inventory/products/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        permissions = [
            ("view_inventory", "Peut consulter les stocks"),
            ("manage_inventory", "Peut gérer les stocks"),
            ("manage_suppliers", "Peut gérer les fournisseurs"),
            ("manage_purchase_orders", "Peut gérer les achats"),
            ("manage_stock_transfers", "Peut gérer les transferts"),
            ("manage_inventory_counts", "Peut valider les inventaires"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["organization", "sku"], name="unique_product_sku_org"),
            models.UniqueConstraint(fields=["organization", "barcode"], condition=~Q(barcode=""), name="unique_product_barcode_org"),
            models.CheckConstraint(condition=Q(sale_price__gte=0), name="product_sale_price_nonnegative"),
            models.CheckConstraint(condition=Q(purchase_price__isnull=True) | Q(purchase_price__gte=0), name="product_purchase_price_nonnegative"),
        ]


class Supplier(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="suppliers")
    name = models.CharField(max_length=180)
    legal_name = models.CharField(max_length=220, blank=True)
    contact_name = models.CharField(max_length=180, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    country = models.CharField(max_length=100, blank=True)
    tax_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="unique_supplier_name_org")]


class PurchaseOrder(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        VALIDATED = "VALIDATED", "Validée"
        PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED", "Partiellement réceptionnée"
        RECEIVED = "RECEIVED", "Réceptionnée"
        CANCELLED = "CANCELLED", "Annulée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="purchase_orders")
    establishment = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT, related_name="purchase_orders")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    number = models.CharField(max_length=40)
    order_date = models.DateField()
    expected_date = models.DateField(blank=True, null=True)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="created_purchase_orders")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="unique_purchase_number_org"),
            models.CheckConstraint(condition=Q(expected_date__isnull=True) | Q(expected_date__gte=models.F("order_date")), name="purchase_expected_date_valid"),
        ]


class PurchaseOrderLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_lines")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    received_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "product"], name="unique_purchase_line"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="purchase_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="purchase_unit_price_nonnegative"),
            models.CheckConstraint(condition=Q(received_quantity__gte=0), name="purchase_received_nonnegative"),
        ]


class PurchaseReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    received_at = models.DateTimeField(auto_now_add=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    idempotency_key = models.CharField(max_length=100)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "idempotency_key"], name="unique_purchase_receipt_key")]


class PurchaseReceiptLine(models.Model):
    receipt = models.ForeignKey(PurchaseReceipt, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(PurchaseOrderLine, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="purchase_receipt_quantity_positive")]


class StockBalance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    establishment = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    reserved_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    average_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["establishment", "product"], name="unique_stock_establishment_product"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="stock_quantity_no_overdraft"),
            models.CheckConstraint(condition=Q(reserved_quantity__gte=0), name="stock_reserved_quantity_nonnegative"),
        ]


class StockMovement(models.Model):
    class Type(models.TextChoices):
        PURCHASE = "PURCHASE", "Entrée achat"
        SALE = "SALE", "Sortie vente"
        CUSTOMER_RETURN = "CUSTOMER_RETURN", "Retour client"
        SUPPLIER_RETURN = "SUPPLIER_RETURN", "Retour fournisseur"
        ADJUSTMENT_POSITIVE = "ADJUSTMENT_POSITIVE", "Ajustement positif"
        ADJUSTMENT_NEGATIVE = "ADJUSTMENT_NEGATIVE", "Ajustement négatif"
        TRANSFER_OUT = "TRANSFER_OUT", "Transfert sortant"
        TRANSFER_IN = "TRANSFER_IN", "Transfert entrant"
        INVENTORY = "INVENTORY", "Correction inventaire"
        CORRECTION = "CORRECTION", "Correction"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    establishment = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    movement_type = models.CharField(max_length=24, choices=Type.choices)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.UUIDField(blank=True, null=True)
    reason = models.CharField(max_length=500, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class StockTransfer(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        VALIDATED = "VALIDATED", "Validé"
        IN_TRANSIT = "IN_TRANSIT", "En transit"
        RECEIVED = "RECEIVED", "Réceptionné"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    source = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT, related_name="outgoing_transfers")
    destination = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT, related_name="incoming_transfers")
    number = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    transfer_date = models.DateField()
    observations = models.TextField(blank=True)
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    idempotency_key = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="unique_stock_transfer_number"),
            models.UniqueConstraint(fields=["organization", "idempotency_key"], condition=~Q(idempotency_key=""), name="unique_stock_transfer_key"),
        ]


class StockTransferLine(models.Model):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="transfer_quantity_positive")]


class InventorySession(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        COUNTING = "COUNTING", "Comptage"
        VALIDATED = "VALIDATED", "Validé"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    establishment = models.ForeignKey("establishments.Establishment", on_delete=models.PROTECT)
    number = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    counted_at = models.DateTimeField(blank=True, null=True)
    comments = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    validated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    validated_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="unique_inventory_number_org")]


class InventoryLine(models.Model):
    session = models.ForeignKey(InventorySession, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    theoretical_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    counted_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    comment = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "product"], name="unique_inventory_session_product")]
