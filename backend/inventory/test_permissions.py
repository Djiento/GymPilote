from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.roles import ROLE_GROUPS, ensure_role_groups
from establishments.models import Establishment, EstablishmentMembership, EstablishmentSettings
from inventory.models import (
    InventoryLine,
    InventorySession,
    Product,
    ProductCategory,
    StockBalance,
    StockMovement,
    StockTransfer,
)
from organizations.models import Organization
from sales.models import Sale


User = get_user_model()


class Phase8RoleAndIsolationTests(TestCase):
    def setUp(self):
        self.groups = ensure_role_groups(update_existing=True)
        self.owner_a = User.objects.create_user(email="phase8-owner-a@test.invalid", password="StrongPass123!")
        self.owner_b = User.objects.create_user(email="phase8-owner-b@test.invalid", password="StrongPass123!")
        self.org_a = Organization.objects.create(owner=self.owner_a, name="Organisation A")
        self.org_b = Organization.objects.create(owner=self.owner_b, name="Organisation B")
        self.est_a1 = Establishment.objects.create(organization=self.org_a, name="A1", code="P8-A1")
        self.est_a2 = Establishment.objects.create(organization=self.org_a, name="A2", code="P8-A2")
        self.est_b = Establishment.objects.create(organization=self.org_b, name="B1", code="P8-B1")
        self.category_a = ProductCategory.objects.create(organization=self.org_a, name="Catégorie A")
        self.category_b = ProductCategory.objects.create(organization=self.org_b, name="Catégorie B")
        self.product_a = Product.objects.create(
            organization=self.org_a, category=self.category_a, name="Produit A", sku="P8-A",
            sale_price=Decimal("100"), currency="XOF",
        )
        self.product_b = Product.objects.create(
            organization=self.org_b, category=self.category_b, name="Produit B", sku="P8-B",
            sale_price=Decimal("100"), currency="XOF",
        )
        self.balance_a1 = StockBalance.objects.create(
            organization=self.org_a, establishment=self.est_a1, product=self.product_a,
            quantity=Decimal("2"),
        )
        self.balance_a2 = StockBalance.objects.create(
            organization=self.org_a, establishment=self.est_a2, product=self.product_a,
            quantity=Decimal("3"),
        )
        EstablishmentSettings.objects.create(establishment=self.est_a1, currency="XOF")
        self.sale_a = Sale.objects.create(
            organization=self.org_a,
            establishment=self.est_a1,
            cashier=self.owner_a,
            number="P8-ROLE-SALE",
            currency="XOF",
            status=Sale.Status.FINALIZED,
            total=Decimal("100"),
        )
        self.staff = {}
        for role_code in ROLE_GROUPS:
            if role_code == "OWNER":
                continue
            user = User.objects.create_user(
                email=f"phase8-{role_code.lower()}@test.invalid", password="StrongPass123!"
            )
            EstablishmentMembership.objects.create(
                user=user, establishment=self.est_a1, role=self.groups[role_code]
            )
            self.staff[role_code] = user

    def api_for(self, user):
        api = APIClient()
        api.force_authenticate(user=user)
        return api

    def test_role_matrix_limits_inventory_mutations_and_sales_reports(self):
        can_manage_inventory = {"ADMIN", "MANAGER"}
        can_view_stock = {"ADMIN", "MANAGER", "CASHIER"}
        can_view_sales = {"ADMIN", "MANAGER", "CASHIER"}
        from accounts.permissions import has_establishment_permission

        self.assertTrue(has_establishment_permission(self.owner_a, self.est_a1, "manage_inventory"))
        self.assertTrue(has_establishment_permission(self.owner_a, self.est_a1, "view_sales"))

        for role, user in self.staff.items():
            with self.subTest(role=role):
                self.assertEqual(
                    has_establishment_permission(user, self.est_a1, "manage_inventory"),
                    role in can_manage_inventory,
                )
                self.assertEqual(
                    has_establishment_permission(user, self.est_a1, "view_inventory"),
                    role in can_view_stock,
                )
                self.assertEqual(
                    has_establishment_permission(user, self.est_a1, "view_sales"),
                    role in can_view_sales,
                )

    def test_api_read_scope_matrix_for_stock_sales_and_notifications(self):
        from notifications.models import ExternalProvider

        provider = ExternalProvider.objects.create(
            organization=self.org_a,
            name="Role matrix provider",
            channel=ExternalProvider.Channel.SMS,
            adapter="simulation",
        )
        roles_with_stock = {"ADMIN", "MANAGER", "CASHIER"}
        roles_with_sales = {"ADMIN", "MANAGER", "CASHIER"}
        roles_with_notifications = {"ADMIN", "MANAGER", "CASHIER"}
        for role, user in self.staff.items():
            with self.subTest(role=role):
                api = self.api_for(user)
                products = api.get("/api/inventory/products/")
                self.assertEqual(products.status_code, 200)
                self.assertEqual(
                    any(row["id"] == str(self.product_a.pk) for row in products.data["results"]),
                    role in roles_with_stock,
                )
                report = api.get(
                    "/api/sales/reports/", {"establishment_id": str(self.est_a1.pk)}
                )
                self.assertEqual(report.status_code == 200, role in roles_with_sales)
                providers = api.get("/api/notifications/providers/")
                self.assertEqual(providers.status_code, 200)
                self.assertEqual(
                    any(row["id"] == str(provider.pk) for row in providers.data["results"]),
                    role in roles_with_notifications,
                )

    def test_product_uuid_is_scoped_by_organization_and_write_permissions(self):
        manager = self.api_for(self.staff["MANAGER"])
        cashier = self.api_for(self.staff["CASHIER"])
        receptionist = self.api_for(self.staff["RECEPTIONIST"])
        owner_b = self.api_for(self.owner_b)
        product_url = f"/api/inventory/products/{self.product_a.pk}/"

        self.assertEqual(manager.get(product_url).status_code, 200)
        self.assertEqual(owner_b.get(product_url).status_code, 404)
        self.assertEqual(receptionist.get(product_url).status_code, 404)
        self.assertEqual(cashier.patch(product_url, {"name": "Altéré"}, format="json").status_code, 403)

        payload = {
            "establishment_id": str(self.est_a1.pk),
            "category": str(self.category_a.pk),
            "name": "Création autorisée",
            "sku": "P8-NEW",
            "sale_price": "250",
            "currency": "XOF",
        }
        self.assertEqual(manager.post("/api/inventory/products/", payload, format="json").status_code, 201)
        denied = cashier.post("/api/inventory/products/", {**payload, "sku": "P8-CASH"}, format="json")
        self.assertIn(denied.status_code, (403, 404))

    def test_stock_uuid_is_scoped_to_assigned_establishment(self):
        api = self.api_for(self.staff["MANAGER"])
        self.assertEqual(api.get(f"/api/inventory/stocks/{self.balance_a1.pk}/").status_code, 200)
        self.assertEqual(api.get(f"/api/inventory/stocks/{self.balance_a2.pk}/").status_code, 404)

    def test_inventory_api_ignores_forged_status_and_theoretical_quantity(self):
        api = self.api_for(self.owner_a)
        response = api.post(
            "/api/inventory/inventories/",
            {
                "establishment": str(self.est_a1.pk),
                "number": "SEC-INV-001",
                "status": "VALIDATED",
                "lines": [
                    {
                        "product": str(self.product_a.pk),
                        "theoretical_quantity": "999",
                        "counted_quantity": "1",
                        "comment": "Comptage réel",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        session = InventorySession.objects.get(pk=response.data["id"])
        line = InventoryLine.objects.get(session=session)
        self.assertEqual(session.status, InventorySession.Status.DRAFT)
        self.assertEqual(line.theoretical_quantity, Decimal("2"))

        validated = api.post(
            f"/api/inventory/inventories/{session.pk}/validate_inventory/",
            {},
            format="json",
        )
        self.assertEqual(validated.status_code, 200, validated.data)
        self.balance_a1.refresh_from_db()
        self.assertEqual(self.balance_a1.quantity, Decimal("1"))
        movement = StockMovement.objects.get(source_id=session.pk)
        self.assertEqual(movement.quantity, Decimal("-1"))

    def test_inventory_api_rejects_product_from_another_organization(self):
        api = self.api_for(self.owner_a)
        response = api.post(
            "/api/inventory/inventories/",
            {
                "establishment": str(self.est_a1.pk),
                "number": "SEC-INV-FOREIGN",
                "lines": [
                    {
                        "product": str(self.product_b.pk),
                        "counted_quantity": "1",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            InventorySession.objects.filter(number="SEC-INV-FOREIGN").exists()
        )

    def test_transfer_api_rejects_product_from_another_organization(self):
        from inventory.models import StockTransfer

        api = self.api_for(self.owner_a)
        response = api.post(
            "/api/inventory/transfers/",
            {
                "source": str(self.est_a1.pk),
                "destination": str(self.est_a2.pk),
                "number": "SEC-TRANSFER-FOREIGN",
                "transfer_date": date.today().isoformat(),
                "lines": [
                    {"product": str(self.product_b.pk), "quantity": "1"}
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            StockTransfer.objects.filter(number="SEC-TRANSFER-FOREIGN").exists()
        )

    def test_transfer_receive_uuid_requires_destination_access(self):
        transfer = StockTransfer.objects.create(
            organization=self.org_a,
            source=self.est_a1,
            destination=self.est_a2,
            number="SEC-TRANSFER-SCOPE",
            status=StockTransfer.Status.IN_TRANSIT,
            transfer_date=date.today(),
            responsible=self.staff["MANAGER"],
        )
        api = self.api_for(self.staff["MANAGER"])
        response = api.post(
            f"/api/inventory/transfers/{transfer.pk}/receive/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 404)

    def test_notification_provider_write_requires_manage_notifications(self):
        manager = self.api_for(self.staff["MANAGER"])
        cashier = self.api_for(self.staff["CASHIER"])
        owner_b = self.api_for(self.owner_b)
        payload = {"name": "Provider test", "channel": "SMS", "adapter": "simulation", "configuration": {}}

        allowed = manager.post("/api/notifications/providers/", payload, format="json")
        self.assertEqual(allowed.status_code, 201, allowed.data)
        denied = cashier.post(
            "/api/notifications/providers/", {**payload, "name": "Cashier provider"}, format="json"
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(
            owner_b.get(f"/api/notifications/providers/{allowed.data['id']}/").status_code,
            404,
        )

    def test_notification_provider_rejects_nested_secret_fields(self):
        from notifications.models import ExternalProvider

        manager = self.api_for(self.staff["MANAGER"])
        payload = {
            "name": "Provider with secret payload",
            "channel": "SMS",
            "adapter": "simulation",
            "configuration": {"transport": {"clientSecret": "must-not-persist"}},
        }
        response = manager.post(
            "/api/notifications/providers/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            ExternalProvider.objects.filter(name=payload["name"]).exists()
        )
