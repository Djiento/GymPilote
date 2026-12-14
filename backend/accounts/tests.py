from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core import mail
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from accounts.admin import GymPiloteUserCreationForm
from accounts.roles import ensure_role_groups
from establishments.models import (
    Establishment,
    EstablishmentMembership,
    EstablishmentSettings,
)
from organizations.models import Organization


User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccountsAPITests(APITestCase):
    def setUp(self):
        ensure_role_groups()
        self.owner = User.objects.create_user(
            email="owner@gympilote.test",
            password="SecurePassword123!",
            first_name="Owner",
        )
        self.other_owner = User.objects.create_user(
            email="other-owner@gympilote.test",
            password="SecurePassword123!",
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Gym Owner",
        )
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle centrale",
            code="CENTRALE",
        )
        self.client.force_authenticate(user=self.owner)

    def test_login_csrf_profile_and_logout_use_session_auth(self):
        client = APIClient(enforce_csrf_checks=True)
        csrf_response = client.get("/api/auth/csrf/")
        csrf_token = csrf_response.data["csrfToken"]

        rejected = client.post(
            "/api/auth/login/",
            {
                "email": self.owner.email,
                "password": "SecurePassword123!",
            },
            format="json",
        )
        self.assertEqual(rejected.status_code, status.HTTP_403_FORBIDDEN)

        response = client.post(
            "/api/auth/login/",
            {
                "email": self.owner.email,
                "password": "SecurePassword123!",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("password", response.data)
        self.assertTrue(response.cookies["sessionid"]["httponly"])
        csrf_token = response.data["csrfToken"]

        profile = client.get("/api/auth/me/")
        self.assertEqual(profile.status_code, status.HTTP_200_OK)
        self.assertEqual(profile.data["email"], self.owner.email)
        self.assertEqual(profile.data["roles"], ["OWNER"])
        self.assertEqual(
            profile.data["establishments"][0]["id"],
            str(self.establishment.pk),
        )

        logout_response = client.post(
            "/api/auth/logout/",
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(logout_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            client.get("/api/auth/me/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_profile_update_does_not_change_email_or_account_status(self):
        response = self.client.patch(
            "/api/auth/me/",
            {
                "first_name": "Nouveau",
                "phone": "+229 01020304",
                "email": "intruder@gympilote.test",
                "is_active": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.first_name, "Nouveau")
        self.assertEqual(self.owner.email, "owner@gympilote.test")
        self.assertTrue(self.owner.is_active)
        self.assertNotIn("password", response.data)

    def test_active_establishment_selection_is_server_scoped(self):
        foreign = Establishment.objects.create(
            organization=Organization.objects.create(
                owner=self.other_owner,
                name="Organisation distante",
            ),
            name="Salle distante",
            code="DISTANTE",
        )
        allowed = self.client.post(
            "/api/auth/active-establishment/",
            {"establishment_id": str(self.establishment.pk)},
            format="json",
        )
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)
        denied = self.client.post(
            "/api/auth/active-establishment/",
            {"establishment_id": str(foreign.pk)},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.get("/api/auth/me/").data["active_establishment_id"],
            str(self.establishment.pk),
        )

    def test_change_password_validates_current_password(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            "/api/auth/change-password/",
            {
                "current_password": "incorrect",
                "new_password": "DifferentPassword456!",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        response = self.client.post(
            "/api/auth/change-password/",
            {
                "current_password": "SecurePassword123!",
                "new_password": "DifferentPassword456!",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("csrfToken", response.data)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password("DifferentPassword456!"))

    def test_password_reset_sends_one_time_token_and_updates_password(self):
        response = self.client.post(
            "/api/auth/password-reset/",
            {"email": self.owner.email},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("reset-password", mail.outbox[0].body)

        uid = urlsafe_base64_encode(force_bytes(self.owner.pk))
        token = default_token_generator.make_token(self.owner)
        response = self.client.post(
            "/api/auth/password-reset/confirm/",
            {
                "uid": uid,
                "token": token,
                "new_password": "ResetPassword456!",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password("ResetPassword456!"))
        self.assertTrue(self.owner.email_verified)

        replay = self.client.post(
            "/api/auth/password-reset/confirm/",
            {
                "uid": uid,
                "token": token,
                "new_password": "AnotherPassword789!",
            },
            format="json",
        )
        self.assertEqual(replay.status_code, status.HTTP_400_BAD_REQUEST)

    def test_account_list_and_deactivation_are_limited_to_owned_organizations(self):
        staff_user = User.objects.create_user(
            email="staff@gympilote.test",
            password="SecurePassword123!",
        )
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=staff_user,
            role=Group.objects.get(name="manager"),
        )

        foreign_org = Organization.objects.create(
            owner=self.other_owner,
            name="Organisation étrangère",
        )
        foreign_establishment = Establishment.objects.create(
            organization=foreign_org,
            name="Salle étrangère",
            code="ETRANGERE",
        )
        foreign_user = User.objects.create_user(
            email="foreign-staff@gympilote.test",
            password="SecurePassword123!",
        )
        EstablishmentMembership.objects.create(
            establishment=foreign_establishment,
            user=foreign_user,
            role=Group.objects.get(name="manager"),
        )

        response = self.client.get("/api/accounts/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        listed_emails = {item["email"] for item in response.data["results"]}
        self.assertIn(staff_user.email, listed_emails)
        self.assertNotIn(foreign_user.email, listed_emails)

        response = self.client.post(
            f"/api/accounts/{staff_user.pk}/deactivate/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        staff_user.refresh_from_db()
        self.assertFalse(staff_user.is_active)

        response = self.client.get(f"/api/accounts/{foreign_user.pk}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_manager_cannot_deactivate_admin_but_admin_can_manage_manager(self):
        # Keep this authorization test independent of stale groups in a reused
        # PostgreSQL test database (--keepdb).
        ensure_role_groups(update_existing=True)
        manager = User.objects.create_user(
            email="rank-manager@gympilote.test", password="SecurePassword123!"
        )
        admin = User.objects.create_user(
            email="rank-admin@gympilote.test", password="SecurePassword123!"
        )
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=manager,
            role=Group.objects.get(name="manager"),
        )
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=admin,
            role=Group.objects.get(name="admin"),
        )

        self.client.force_authenticate(user=manager)
        self.assertEqual(
            self.client.get(f"/api/accounts/{admin.pk}/").status_code,
            status.HTTP_200_OK,
        )
        response = self.client.post(f"/api/accounts/{admin.pk}/deactivate/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        admin.refresh_from_db()
        self.assertTrue(admin.is_active)

        self.client.force_authenticate(user=admin)
        response = self.client.post(f"/api/accounts/{manager.pk}/deactivate/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        manager.refresh_from_db()
        self.assertFalse(manager.is_active)

    def test_direct_user_creation_creates_memberships_invitations_and_history(self):
        from accounts.models import UserActionEvent

        response = self.client.post(
            "/api/accounts/create/",
            {
                "email": "direct.user@gympilote.test",
                "first_name": "Direct",
                "last_name": "Utilisateur",
                "phone": "+22901000001",
                "is_active": True,
                "assignments": [
                    {"establishment_id": str(self.establishment.pk), "role": "MANAGER"},
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        created = User.objects.get(email="direct.user@gympilote.test")
        self.assertFalse(created.has_usable_password())
        self.assertTrue(
            EstablishmentMembership.objects.filter(
                establishment=self.establishment,
                user=created,
                is_active=True,
            ).exists()
        )
        self.assertTrue(
            UserActionEvent.objects.filter(
                target_user=created,
                action=UserActionEvent.Action.ACCOUNT_CREATED,
            ).exists()
        )

    def test_default_establishment_is_validated_on_profile_update_and_login(self):
        foreign = Establishment.objects.create(
            organization=Organization.objects.create(
                owner=User.objects.create_user(
                    email="foreign-owner-preference@gympilote.test",
                    password="SecurePassword123!",
                ),
                name="Organisation étrangère",
            ),
            name="Étranger",
            code="ETRANGER",
        )
        response = self.client.patch(
            f"/api/accounts/{self.owner.pk}/",
            {"default_establishment": str(foreign.pk)},
            format="json",
        )
        self.assertIn(response.status_code, (400, 403, 404))

        response = self.client.patch(
            f"/api/accounts/{self.owner.pk}/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_private_account_endpoints_require_authentication(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.get("/api/accounts/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/auth/me/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_login_endpoint_throttles_repeated_anonymous_requests(self):
        cache.clear()
        client = APIClient(enforce_csrf_checks=True)
        client.defaults["REMOTE_ADDR"] = "198.51.100.10"
        client.defaults["HTTP_HOST"] = "localhost"
        csrf_token = client.get("/api/auth/csrf/").data["csrfToken"]
        responses = [
            client.post(
                "/api/auth/login/",
                {"email": "unknown@gympilote.test", "password": "invalid"},
                format="json",
                HTTP_X_CSRFTOKEN=csrf_token,
            )
            for _ in range(31)
        ]
        self.assertTrue(
            all(
                response.status_code == status.HTTP_403_FORBIDDEN
                for response in responses[:30]
            ),
            [response.status_code for response in responses],
        )
        self.assertEqual(responses[-1].status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        cache.clear()

    @override_settings(DEBUG=True)
    def test_openapi_json_and_docs_are_generated_only_for_authenticated_dev_users(self):
        schema = self.client.get("/api/schema/")
        self.assertEqual(
            schema.status_code,
            status.HTTP_200_OK,
            schema.content[:1000],
        )
        self.assertEqual(schema.data["swagger"], "2.0")
        self.assertEqual(schema.data["basePath"], "/api")
        self.assertIn("/accounts/", schema.data["paths"])
        self.assertIn("/auth/active-establishment/", schema.data["paths"])
        self.assertTrue(
            schema.data["definitions"]["InventorySession"]["properties"]["status"]["readOnly"]
        )
        self.assertTrue(
            schema.data["definitions"]["InventoryLine"]["properties"]["theoretical_quantity"]["readOnly"]
        )
        self.assertTrue(
            schema.data["definitions"]["SaleLine"]["properties"]["unit_price"]["readOnly"]
        )
        sale_finalize_path = next(
            path
            for path in schema.data["paths"]
            if path.startswith("/sales/sales/") and path.endswith("/finalize/")
        )
        sale_finalize_request = next(
            parameter
            for parameter in schema.data["paths"][sale_finalize_path]["post"]["parameters"]
            if parameter.get("in") == "body"
        )
        self.assertEqual(
            sale_finalize_request["schema"]["$ref"],
            "#/definitions/SaleFinalize",
        )
        purchase_receive_path = next(
            path
            for path in schema.data["paths"]
            if path.startswith("/inventory/purchase-orders/")
            and path.endswith("/receive/")
        )
        purchase_receive_request = next(
            parameter
            for parameter in schema.data["paths"][purchase_receive_path]["post"]["parameters"]
            if parameter.get("in") == "body"
        )
        self.assertEqual(
            purchase_receive_request["schema"]["$ref"],
            "#/definitions/PurchaseReceiptRequest",
        )
        operation_ids = [
            operation["operationId"]
            for path_item in schema.data["paths"].values()
            for method, operation in path_item.items()
            if method != "parameters"
        ]
        self.assertEqual(len(operation_ids), len(set(operation_ids)))

        swagger = self.client.get("/api/docs/swagger/")
        redoc = self.client.get("/api/docs/redoc/")
        self.assertEqual(swagger.status_code, status.HTTP_200_OK)
        self.assertEqual(redoc.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.get("/api/schema/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        with override_settings(DEBUG=False):
            self.client.force_authenticate(user=self.owner)
            self.assertEqual(
                self.client.get("/api/schema/").status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.owner.is_staff = True
            self.owner.save(update_fields=["is_staff"])
            self.client.force_authenticate(user=self.owner)
            self.assertEqual(
                self.client.get("/api/schema/").status_code,
                status.HTTP_200_OK,
            )

    def test_stock_movements_and_notification_deliveries_are_read_only_serializers(self):
        from inventory.serializers import StockMovementSerializer
        from notifications.serializers import NotificationDeliverySerializer

        for serializer_class in (
            StockMovementSerializer,
            NotificationDeliverySerializer,
        ):
            serializer = serializer_class()
            self.assertTrue(serializer.fields)
            self.assertTrue(all(field.read_only for field in serializer.fields.values()))

    def test_roles_receive_only_their_default_permissions(self):
        manager_permissions = set(
            Group.objects.get(name="manager")
            .permissions.values_list("codename", flat=True)
        )
        cashier_permissions = set(
            Group.objects.get(name="cashier")
            .permissions.values_list("codename", flat=True)
        )
        self.assertIn("manage_staff", manager_permissions)
        self.assertNotIn("view_financial_reports", manager_permissions)
        self.assertIn("manage_payments", cashier_permissions)
        self.assertNotIn("manage_staff", cashier_permissions)

    def test_admin_user_creation_form_hashes_password(self):
        form = GymPiloteUserCreationForm(
            data={
                "email": "Admin-Created@gympilote.test",
                "first_name": "Admin",
                "last_name": "Created",
                "phone": "+229 01020304",
                "is_staff": False,
                "is_active": True,
                "password1": "AdminFormPassword456!",
                "password2": "AdminFormPassword456!",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.email, "admin-created@gympilote.test")
        self.assertTrue(user.check_password("AdminFormPassword456!"))


class InitialSetupAPITests(APITestCase):
    password = "VeryStrong-Gym!2026-Welcome"

    def payload(self, **overrides):
        return {
            "full_name": "Awa Mensah",
            "email": "owner@example.test",
            "password": self.password,
            "password_confirmation": self.password,
            "organization_name": "Fitness Group",
            "establishment_name": "Gym Cotonou",
            **overrides,
        }

    def post_setup(self, client=None, payload=None):
        client = client or APIClient(enforce_csrf_checks=True)
        csrf = client.get("/api/auth/csrf/").data["csrfToken"]
        return client.post(
            "/api/auth/initial-setup/",
            payload or self.payload(),
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

    def test_status_reports_installation_without_exposing_account_data(self):
        response = self.client.get("/api/auth/initial-setup/status/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {"initialized": False})

    def test_first_owner_organization_and_establishment_are_created_atomically_and_logged_in(self):
        client = APIClient(enforce_csrf_checks=True)
        response = self.post_setup(client)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertNotIn("password", response.data)
        self.assertNotIn("is_superuser", response.data["account"])
        self.assertTrue(response.cookies["sessionid"]["httponly"])
        self.assertTrue(response.data["csrfToken"])

        user = User.objects.get(email="owner@example.test")
        organization = Organization.objects.get(owner=user)
        establishment = Establishment.objects.get(organization=organization)
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(organization.name, "Fitness Group")
        self.assertEqual(establishment.name, "Gym Cotonou")
        self.assertTrue(hasattr(organization, "settings"))
        self.assertTrue(hasattr(establishment, "settings"))
        self.assertEqual(
            EstablishmentSettings.objects.filter(establishment=establishment).count(),
            1,
        )
        self.assertEqual(
            self.client.get("/api/auth/initial-setup/status/").data,
            {"initialized": True},
        )

        profile = client.get("/api/auth/me/")
        self.assertEqual(profile.status_code, status.HTTP_200_OK)
        self.assertEqual(profile.data["roles"], ["OWNER"])
        self.assertEqual(profile.data["active_establishment_id"], str(establishment.pk))
        self.assertEqual(profile.data["establishments"][0]["id"], str(establishment.pk))

    def test_first_owner_requires_csrf(self):
        response = APIClient(enforce_csrf_checks=True).post(
            "/api/auth/initial-setup/", self.payload(), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Organization.objects.exists())

    def test_setup_is_closed_once_an_owner_organization_exists(self):
        existing_owner = User.objects.create_user(
            email="existing@example.test", password=self.password
        )
        Organization.objects.create(owner=existing_owner, name="Déjà en place")

        response = self.post_setup()

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(Organization.objects.count(), 1)

    def test_duplicate_email_is_normalized_and_rejected(self):
        User.objects.create_user(email="owner@example.test", password=self.password)

        response = self.post_setup(payload=self.payload(email=" OWNER@EXAMPLE.TEST "))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)
        self.assertFalse(Organization.objects.exists())

    def test_invalid_password_is_rejected_by_django_validators(self):
        response = self.post_setup(
            payload=self.payload(password="password", password_confirmation="password")
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)
        self.assertFalse(User.objects.exists())

    def test_password_confirmation_must_match(self):
        response = self.post_setup(
            payload=self.payload(password_confirmation="Different-Password-2026!")
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password_confirmation", response.data)
        self.assertFalse(User.objects.exists())

    def test_client_cannot_assign_roles_permissions_or_other_privileges(self):
        payload = self.payload(
            role="ADMIN",
            permissions=["__all__"],
            is_staff=True,
            is_superuser=True,
            organization_id="foreign-org-id",
            establishment_id="foreign-establishment-id",
        )

        response = self.post_setup(payload=payload)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        user = User.objects.get(email="owner@example.test")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.groups.count(), 0)
        organization = Organization.objects.get(owner=user)
        self.assertEqual(organization.name, "Fitness Group")
        self.assertEqual(
            Establishment.objects.get(organization=organization).name,
            "Gym Cotonou",
        )


class InitialSetupConcurrencyTests(TransactionTestCase):
    reset_sequences = True
    password = "VeryStrong-Gym!2026-Welcome"

    def test_simultaneous_first_install_requests_create_exactly_one_owner(self):
        barrier = Barrier(2)

        def submit(email):
            close_old_connections()
            try:
                client = APIClient(enforce_csrf_checks=True)
                csrf = client.get("/api/auth/csrf/").data["csrfToken"]
                barrier.wait(timeout=10)
                return client.post(
                    "/api/auth/initial-setup/",
                    {
                        "full_name": "Gym Owner",
                        "email": email,
                        "password": self.password,
                        "password_confirmation": self.password,
                        "organization_name": f"Organisation {email}",
                        "establishment_name": "Salle initiale",
                    },
                    format="json",
                    HTTP_X_CSRFTOKEN=csrf,
                ).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(
                executor.map(submit, ["first@example.test", "second@example.test"])
            )

        self.assertEqual(sorted(responses), [status.HTTP_201_CREATED, status.HTTP_409_CONFLICT])
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(Organization.objects.count(), 1)
        self.assertEqual(Establishment.objects.count(), 1)
