from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.roles import ensure_role_groups
from establishments.models import Establishment
from organizations.models import Organization

from .models import (
    InventorySession,
    Product,
    ProductCategory,
    PurchaseOrder,
    PurchaseOrderLine,
    StockBalance,
)
from .services import adjust_stock, receive_purchase_order


User = get_user_model()


class InventoryPhase8Tests(TestCase):
    def setUp(self):
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(email="inventory-owner@gympilote.test", password="SecurePassword123!")
        self.organization = Organization.objects.create(owner=self.owner, name="Inventaire")
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle inventaire",
            code="INV001",
        )
        self.category = ProductCategory.objects.create(
            organization=self.organization,
            name="Boissons",
        )
        self.product = Product.objects.create(
            organization=self.organization,
            category=self.category,
            name="Eau",
            sku="EAU-001",
            sale_price=Decimal("500"),
            currency="XOF",
        )

    def test_partial_purchase_reception_is_stocked_only_for_received_quantity(self):
        from .models import Supplier

        supplier = Supplier.objects.create(organization=self.organization, name="Fournisseur")
        order = PurchaseOrder.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            supplier=supplier,
            number="ACH-001",
            order_date=date.today(),
            currency="XOF",
            status=PurchaseOrder.Status.VALIDATED,
            created_by=self.owner,
        )
        line = PurchaseOrderLine.objects.create(
            order=order,
            product=self.product,
            quantity=Decimal("10"),
            unit_price=Decimal("300"),
        )
        receipt = receive_purchase_order(
            order=order,
            quantities={str(line.pk): "4"},
            actor=self.owner,
            idempotency_key="receipt-one",
        )
        balance = StockBalance.objects.get(establishment=self.establishment, product=self.product)
        line.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(balance.quantity, Decimal("4"))
        self.assertEqual(line.received_quantity, Decimal("4"))
        self.assertEqual(order.status, PurchaseOrder.Status.PARTIALLY_RECEIVED)
        replay = receive_purchase_order(
            order=order,
            quantities={str(line.pk): "4"},
            actor=self.owner,
            idempotency_key="receipt-one",
        )
        self.assertEqual(replay.pk, receipt.pk)
        balance.refresh_from_db()
        self.assertEqual(balance.quantity, Decimal("4"))

    def test_negative_stock_adjustment_is_rejected(self):
        from django.core.exceptions import ValidationError
        from .models import StockMovement

        with self.assertRaises(ValidationError):
            adjust_stock(
                establishment=self.establishment,
                product=self.product,
                quantity=Decimal("1"),
                movement_type=StockMovement.Type.ADJUSTMENT_NEGATIVE,
                actor=self.owner,
                reason="Correction",
            )
