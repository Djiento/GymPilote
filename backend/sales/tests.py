from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.roles import ensure_role_groups
from establishments.models import Establishment, EstablishmentSettings
from inventory.models import Product, ProductCategory, StockBalance
from organizations.models import Organization

from .models import Sale, SaleLine
from .services import finalize_sale


User = get_user_model()


class SalesPhase8Tests(TestCase):
    def setUp(self):
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(email="sales-owner@gympilote.test", password="SecurePassword123!")
        self.organization = Organization.objects.create(owner=self.owner, name="Ventes")
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle vente",
            code="SALE001",
        )
        category = ProductCategory.objects.create(organization=self.organization, name="Boissons")
        self.product = Product.objects.create(
            organization=self.organization,
            category=category,
            name="Eau",
            sku="SALE-EAU",
            sale_price=Decimal("500"),
            currency="XOF",
        )
        StockBalance.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            product=self.product,
            quantity=Decimal("5"),
            average_cost=Decimal("300"),
        )
        EstablishmentSettings.objects.create(
            establishment=self.establishment,
            currency="XOF",
        )

    def test_finalize_sale_creates_stock_out_and_is_not_repeatable(self):
        sale = Sale.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            cashier=self.owner,
            number="SALE-001",
            currency="XOF",
            status=Sale.Status.DRAFT,
            idempotency_key="sale-one",
            subtotal=Decimal("500"),
            total=Decimal("500"),
        )
        SaleLine.objects.create(
            sale=sale,
            product=self.product,
            quantity=Decimal("2"),
            unit_price=Decimal("500"),
            line_total=Decimal("1000"),
        )
        sale.subtotal = Decimal("1000")
        sale.total = Decimal("1000")
        sale.save(update_fields=["subtotal", "total"])
        finalized = finalize_sale(sale=sale, actor=self.owner)
        finalized = Sale.objects.get(pk=finalized.pk)
        balance = StockBalance.objects.get(establishment=self.establishment, product=self.product)
        self.assertEqual(finalized.status, Sale.Status.FINALIZED)
        self.assertEqual(balance.quantity, Decimal("3"))
        with self.assertRaises(Exception):
            finalize_sale(sale=finalized, actor=self.owner)

    def test_sale_api_uses_catalog_price_and_ignores_client_totals(self):
        api = APIClient()
        api.force_authenticate(user=self.owner)
        response = api.post(
            "/api/sales/sales/",
            {
                "establishment": str(self.establishment.pk),
                "number": "SALE-SEC-001",
                "currency": "XOF",
                "idempotency_key": "sale-security-test",
                "discount": "499",
                "tax": "999",
                "status": "FINALIZED",
                "total": "1",
                "lines": [
                    {
                        "product": str(self.product.pk),
                        "quantity": "1",
                        "unit_price": "1",
                        "discount": "499",
                        "tax": "999",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        sale = Sale.objects.get(pk=response.data["id"])
        line = sale.lines.get()
        self.assertEqual(sale.status, Sale.Status.DRAFT)
        self.assertEqual(sale.total, Decimal("500"))
        self.assertEqual(line.unit_price, self.product.sale_price)
        self.assertEqual(line.discount, Decimal("0"))
        self.assertEqual(line.tax, Decimal("0"))

    def test_sale_return_api_rejects_a_line_from_another_sale(self):
        foreign_owner = User.objects.create_user(
            email="sales-foreign-owner@gympilote.test",
            password="SecurePassword123!",
        )
        foreign_org = Organization.objects.create(
            owner=foreign_owner,
            name="Ventes autre organisation",
        )
        foreign_establishment = Establishment.objects.create(
            organization=foreign_org,
            name="Salle autre organisation",
            code="SALE-FOREIGN",
        )
        foreign_category = ProductCategory.objects.create(
            organization=foreign_org,
            name="Produits étrangers",
        )
        foreign_product = Product.objects.create(
            organization=foreign_org,
            category=foreign_category,
            name="Produit étranger",
            sku="SALE-FOREIGN-001",
            sale_price=Decimal("700"),
            currency="XOF",
        )
        foreign_sale = Sale.objects.create(
            organization=foreign_org,
            establishment=foreign_establishment,
            cashier=foreign_owner,
            number="SALE-FOREIGN-001",
            currency="XOF",
            status=Sale.Status.FINALIZED,
            total=Decimal("700"),
        )
        foreign_line = SaleLine.objects.create(
            sale=foreign_sale,
            product=foreign_product,
            quantity=Decimal("1"),
            unit_price=Decimal("700"),
            line_total=Decimal("700"),
        )
        sale = Sale.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            cashier=self.owner,
            number="SALE-SEC-002",
            currency="XOF",
            status=Sale.Status.FINALIZED,
            total=Decimal("500"),
        )
        api = APIClient()
        api.force_authenticate(user=self.owner)
        response = api.post(
            "/api/sales/returns/",
            {
                "establishment": str(self.establishment.pk),
                "sale": str(sale.pk),
                "number": "RETURN-SEC-001",
                "reason": "Test d'isolation",
                "idempotency_key": "return-security-test",
                "lines": [
                    {"sale_line": str(foreign_line.pk), "quantity": "1"}
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
