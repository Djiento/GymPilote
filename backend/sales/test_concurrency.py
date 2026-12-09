from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone

from clients.models import Client
from establishments.models import Establishment
from finance.models import Payment, PaymentMethod, Refund
from inventory.models import (
    InventoryLine,
    InventorySession,
    Product,
    ProductCategory,
    PurchaseOrder,
    PurchaseOrderLine,
    StockBalance,
    StockMovement,
    StockTransfer,
    StockTransferLine,
    Supplier,
)
from organizations.models import Organization
from .models import Sale, SaleLine, SaleReturn, SaleReturnLine
from .services import approve_sale_return, finalize_sale
from inventory.services import receive_purchase_order, validate_inventory, validate_transfer


User = get_user_model()


class Phase8PostgreSQLConcurrencyTests(TransactionTestCase):
    reset_sequences = False

    def setUp(self):
        self.actor = User.objects.create_user(
            email="phase8-concurrency@gympilote.test", password="StrongPassword123!"
        )
        self.organization = Organization.objects.create(owner=self.actor, name="Concurrency")
        self.source = Establishment.objects.create(
            organization=self.organization, name="Source", code="CONC-SRC"
        )
        self.destination = Establishment.objects.create(
            organization=self.organization, name="Destination", code="CONC-DST"
        )
        category = ProductCategory.objects.create(organization=self.organization, name="Test")
        self.product = Product.objects.create(
            organization=self.organization,
            category=category,
            name="Dernière unité",
            sku="CONC-001",
            sale_price=Decimal("500"),
            currency="XOF",
        )

    def _race(self, operation_a, operation_b):
        barrier = Barrier(2)

        def run(operation):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                operation()
                return "ok"
            except ValidationError:
                return "rejected"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, operation) for operation in (operation_a, operation_b)]
            return [future.result(timeout=30) for future in futures]

    def _sale(self, number):
        sale = Sale.objects.create(
            organization=self.organization,
            establishment=self.source,
            cashier=self.actor,
            number=number,
            currency="XOF",
            subtotal=Decimal("500"),
            total=Decimal("500"),
        )
        SaleLine.objects.create(
            sale=sale,
            product=self.product,
            quantity=Decimal("1"),
            unit_price=Decimal("500"),
            line_total=Decimal("500"),
        )
        return sale

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_sales_cannot_consume_the_last_unit(self):
        StockBalance.objects.create(
            organization=self.organization,
            establishment=self.source,
            product=self.product,
            quantity=Decimal("1"),
            average_cost=Decimal("300"),
        )
        sales = [self._sale("CONC-SALE-A"), self._sale("CONC-SALE-B")]
        results = self._race(
            lambda: finalize_sale(sale=sales[0], actor=self.actor),
            lambda: finalize_sale(sale=sales[1], actor=self.actor),
        )
        self.assertCountEqual(results, ["ok", "rejected"])
        self.assertEqual(Sale.objects.filter(status=Sale.Status.FINALIZED).count(), 1)
        self.assertEqual(StockBalance.objects.get(establishment=self.source, product=self.product).quantity, 0)
        self.assertEqual(StockMovement.objects.filter(movement_type=StockMovement.Type.SALE).count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_purchase_receipts_cannot_receive_the_same_remaining_quantity(self):
        supplier = Supplier.objects.create(organization=self.organization, name="Supplier")
        order = PurchaseOrder.objects.create(
            organization=self.organization,
            establishment=self.source,
            supplier=supplier,
            number="CONC-PO",
            order_date=date.today(),
            currency="XOF",
            status=PurchaseOrder.Status.VALIDATED,
            created_by=self.actor,
        )
        line = PurchaseOrderLine.objects.create(
            order=order, product=self.product, quantity=Decimal("1"), unit_price=Decimal("300")
        )
        results = self._race(
            lambda: receive_purchase_order(
                order=order, quantities={str(line.pk): "1"}, actor=self.actor, idempotency_key="race-a"
            ),
            lambda: receive_purchase_order(
                order=order, quantities={str(line.pk): "1"}, actor=self.actor, idempotency_key="race-b"
            ),
        )
        self.assertCountEqual(results, ["ok", "rejected"])
        line.refresh_from_db()
        self.assertEqual(line.received_quantity, Decimal("1"))
        self.assertEqual(StockBalance.objects.get(establishment=self.source, product=self.product).quantity, 1)
        self.assertEqual(StockMovement.objects.filter(movement_type=StockMovement.Type.PURCHASE).count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_transfers_cannot_use_the_same_available_unit(self):
        StockBalance.objects.create(
            organization=self.organization,
            establishment=self.source,
            product=self.product,
            quantity=Decimal("1"),
        )
        transfers = []
        for suffix in ("A", "B"):
            transfer = StockTransfer.objects.create(
                organization=self.organization,
                source=self.source,
                destination=self.destination,
                number=f"CONC-TRANSFER-{suffix}",
                transfer_date=date.today(),
                responsible=self.actor,
            )
            StockTransferLine.objects.create(
                transfer=transfer, product=self.product, quantity=Decimal("1")
            )
            transfers.append(transfer)
        results = self._race(
            lambda: validate_transfer(transfer=transfers[0], actor=self.actor),
            lambda: validate_transfer(transfer=transfers[1], actor=self.actor),
        )
        self.assertCountEqual(results, ["ok", "rejected"])
        self.assertEqual(StockBalance.objects.get(establishment=self.source, product=self.product).quantity, 0)
        self.assertEqual(StockMovement.objects.filter(movement_type=StockMovement.Type.TRANSFER_OUT).count(), 1)
        self.assertEqual(StockTransfer.objects.filter(status=StockTransfer.Status.IN_TRANSIT).count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_inventory_is_validated_only_once_under_concurrency(self):
        StockBalance.objects.create(
            organization=self.organization,
            establishment=self.source,
            product=self.product,
            quantity=Decimal("1"),
        )
        session = InventorySession.objects.create(
            organization=self.organization,
            establishment=self.source,
            number="CONC-INV",
            status=InventorySession.Status.COUNTING,
            created_by=self.actor,
        )
        InventoryLine.objects.create(
            session=session,
            product=self.product,
            theoretical_quantity=Decimal("1"),
            counted_quantity=Decimal("0"),
        )
        results = self._race(
            lambda: validate_inventory(session=session, actor=self.actor),
            lambda: validate_inventory(session=session, actor=self.actor),
        )
        self.assertCountEqual(results, ["ok", "rejected"])
        self.assertEqual(StockMovement.objects.filter(movement_type=StockMovement.Type.INVENTORY).count(), 1)
        self.assertEqual(StockBalance.objects.get(establishment=self.source, product=self.product).quantity, 0)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_returns_cannot_exceed_sold_quantity(self):
        StockBalance.objects.create(
            organization=self.organization,
            establishment=self.source,
            product=self.product,
            quantity=Decimal("0"),
        )
        sale = self._sale("CONC-RETURN-SALE")
        client = Client.objects.create(
            organization=self.organization,
            first_name="Test",
            last_name="Client",
            phone="+22990000000",
        )
        mobile_money = PaymentMethod.objects.create(
            code="CONC_MOBILE_MONEY",
            name="Mobile Money concurrent",
            requires_reference=True,
        )
        payment = Payment.objects.create(
            organization=self.organization,
            establishment=self.source,
            client=client,
            payment_method=mobile_money,
            reference="CONC-PAYMENT",
            amount=Decimal("500"),
            currency="XOF",
            status=Payment.Status.CONFIRMED,
            recorded_by=self.actor,
            confirmed_by=self.actor,
            confirmed_at=timezone.now(),
        )
        sale.client = client
        sale.payment = payment
        sale.status = Sale.Status.FINALIZED
        sale.save(update_fields=["client", "payment", "status"])
        sold_line = sale.lines.get()
        returns = []
        for suffix in ("A", "B"):
            sale_return = SaleReturn.objects.create(
                organization=self.organization,
                establishment=self.source,
                sale=sale,
                number=f"CONC-RETURN-{suffix}",
                reason="Concurrent test",
                idempotency_key=f"return-{suffix}",
                created_by=self.actor,
            )
            SaleReturnLine.objects.create(
                sale_return=sale_return, sale_line=sold_line, quantity=Decimal("1")
            )
            returns.append(sale_return)
        results = self._race(
            lambda: approve_sale_return(sale_return=returns[0], actor=self.actor, confirm=True),
            lambda: approve_sale_return(sale_return=returns[1], actor=self.actor, confirm=True),
        )
        self.assertCountEqual(results, ["ok", "rejected"])
        self.assertEqual(StockMovement.objects.filter(movement_type=StockMovement.Type.CUSTOMER_RETURN).count(), 1)
        self.assertEqual(StockBalance.objects.get(establishment=self.source, product=self.product).quantity, 1)
        self.assertEqual(Refund.objects.filter(payment=payment, status=Refund.Status.CONFIRMED).count(), 1)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUNDED)
