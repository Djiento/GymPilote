from io import BytesIO
from decimal import Decimal
import tempfile
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import mail
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase
from rest_framework import status

from accounts.roles import ensure_role_groups
from clients.models import Client
from finance.models import Payment, PaymentMethod
from organizations.models import Organization
from .models import (
    Establishment,
    EstablishmentMembership,
    EstablishmentSettings,
)

User = get_user_model()


class EstablishmentAPITests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner@gympilote.test",
            password="TestPassword123!",
        )
        self.other_owner = User.objects.create_user(
            email="other@gympilote.test",
            password="TestPassword123!",
        )

        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Gym Excellence",
            slug="gym-excellence",
        )

        self.client.force_authenticate(user=self.owner)

    def create_establishment(self, organization=None, name="Salle principale", code="PRINCIPALE"):
        establishment = Establishment.objects.create(
            organization=organization or self.organization,
            name=name,
            code=code,
        )
        EstablishmentSettings.objects.get_or_create(establishment=establishment)
        return establishment

    def test_create_establishment(self):
        response = self.client.post(
            f"/api/establishments/?organization_id={self.organization.id}",
            {
                "name": "Salle principale",
                "code": "PRINCIPALE",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            Establishment.objects.filter(
                organization=self.organization
            ).exists()
        )
        self.assertTrue(
            EstablishmentSettings.objects.filter(
                establishment__organization=self.organization
            ).exists()
        )

    def test_cannot_create_establishment_for_another_owner(self):
        other_org = Organization.objects.create(
            owner=self.other_owner,
            name="Autre salle",
            slug="autre-salle",
        )

        response = self.client.post(
            f"/api/establishments/?organization_id={other_org.id}",
            {
                "name": "Salle non autorisée",
                "code": "INTERDITE",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_establishment_list_is_scoped_to_owner(self):
        Establishment.objects.create(
            organization=self.organization,
            name="Salle principale",
            slug="salle-principale",
            code="PRINCIPALE",
        )

        response = self.client.get("/api/establishments/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(len(response.data["results"]), 1)

    def test_owner_updates_establishment_settings_without_changing_other_sites(self):
        first = self.create_establishment()
        second = self.create_establishment(name="Deuxième salle", code="DEUXIEME")
        client = Client.objects.create(
            organization=self.organization,
            first_name="Awa",
            last_name="Mensah",
            phone="+22901234567",
        )
        payment_method = PaymentMethod.objects.order_by("pk").first()
        if payment_method is None:
            payment_method = PaymentMethod.objects.create(code="SETTINGS_TEST", name="Test paramètres")
        historical_payment = Payment.objects.create(
            organization=self.organization,
            establishment=first,
            client=client,
            payment_method=payment_method,
            reference="PHASE116-HISTORIC",
            amount="1250.00",
            currency="XOF",
        )
        response = self.client.patch(
            f"/api/establishments/{first.pk}/settings/",
            {"currency": "GHS", "timezone": "Africa/Accra", "primary_color": "#ab12CD"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        first.settings.refresh_from_db()
        second.settings.refresh_from_db()
        self.assertEqual(first.settings.currency, "GHS")
        self.assertEqual(first.settings.timezone, "Africa/Accra")
        self.assertEqual(first.settings.primary_color, "#AB12CD")
        self.assertEqual(second.settings.currency, "XOF")
        self.assertEqual(second.settings.primary_color, "#2563EB")
        historical_payment.refresh_from_db()
        self.assertEqual(historical_payment.amount, Decimal("1250.00"))
        self.assertEqual(historical_payment.currency, "XOF")

    def test_establishment_settings_reject_invalid_color_and_timezone(self):
        establishment = self.create_establishment()
        for data in ({"primary_color": "red"}, {"timezone": "Not/A_Zone"}):
            with self.subTest(data=data):
                response = self.client.patch(
                    f"/api/establishments/{establishment.pk}/settings/",
                    data,
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_can_deactivate_and_reactivate_establishment(self):
        establishment = self.create_establishment()
        response = self.client.post(f"/api/establishments/{establishment.pk}/deactivate/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        establishment.refresh_from_db()
        self.assertFalse(establishment.is_active)

        response = self.client.post(f"/api/establishments/{establishment.pk}/activate/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        establishment.refresh_from_db()
        self.assertTrue(establishment.is_active)

    def test_establishment_settings_reject_non_image_logo(self):
        establishment = self.create_establishment()
        response = self.client.patch(
            f"/api/establishments/{establishment.pk}/settings/",
            {"logo": SimpleUploadedFile("logo.png", b"not-an-image", content_type="image/png")},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_establishment_settings_reject_logo_over_two_megabytes(self):
        establishment = self.create_establishment()
        image_buffer = BytesIO()
        Image.new("RGB", (2, 2), "white").save(image_buffer, format="PNG")
        image_bytes = image_buffer.getvalue()
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.patch(
                f"/api/establishments/{establishment.pk}/settings/",
                {"logo": SimpleUploadedFile("logo.png", image_bytes + b" " * (2 * 1024 * 1024), content_type="image/png")},
                format="multipart",
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_establishment_settings_reject_oversized_logo_dimensions(self):
        establishment = self.create_establishment()
        image_buffer = BytesIO()
        Image.new("RGB", (2049, 1), "white").save(image_buffer, format="PNG")
        response = self.client.patch(
            f"/api/establishments/{establishment.pk}/settings/",
            {"logo": SimpleUploadedFile("logo.png", image_buffer.getvalue(), content_type="image/png")},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_establishment_logo_can_be_replaced_and_removed(self):
        establishment = self.create_establishment()
        image_buffer = BytesIO()
        Image.new("RGB", (12, 12), "orange").save(image_buffer, format="PNG")
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.patch(
                f"/api/establishments/{establishment.pk}/settings/",
                {"logo": SimpleUploadedFile("brand.png", image_buffer.getvalue(), content_type="image/png")},
                format="multipart",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            establishment.settings.refresh_from_db()
            logo_name = establishment.settings.logo.name
            self.assertTrue(establishment.settings.logo.storage.exists(logo_name))

            with self.captureOnCommitCallbacks(execute=True):
                cleared = self.client.patch(
                    f"/api/establishments/{establishment.pk}/settings/",
                    {"logo": None},
                    format="json",
                )
            self.assertEqual(cleared.status_code, status.HTTP_200_OK)
            establishment.settings.refresh_from_db()
            self.assertFalse(establishment.settings.logo)
            self.assertFalse(establishment.settings.logo.storage.exists(logo_name))

    def test_member_without_settings_permission_cannot_change_branding(self):
        ensure_role_groups(update_existing=True)
        establishment = self.create_establishment()
        staff = User.objects.create_user(email="reception-settings@gympilote.test", password="TestPassword123!")
        EstablishmentMembership.objects.create(
            establishment=establishment,
            user=staff,
            role=Group.objects.get(name="reception"),
        )
        self.client.force_authenticate(user=staff)
        read_response = self.client.get(f"/api/establishments/{establishment.pk}/settings/")
        self.assertEqual(read_response.status_code, status.HTTP_200_OK)
        response = self.client.patch(
            f"/api/establishments/{establishment.pk}/settings/",
            {"primary_color": "#FF0000"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EstablishmentMembershipAPITests(APITestCase):
    def setUp(self):
        ensure_role_groups()
        self.owner = User.objects.create_user(
            email="membership-owner@gympilote.test",
            password="SecurePassword123!",
        )
        self.staff = User.objects.create_user(
            email="membership-staff@gympilote.test",
            password="SecurePassword123!",
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation membre",
        )
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle membre",
            code="MEMBRE",
        )
        self.client.force_authenticate(user=self.owner)

    def test_owner_assigns_member_and_changes_role(self):
        response = self.client.post(
            f"/api/establishments/{self.establishment.pk}/members/",
            {"email": self.staff.email, "role": "MANAGER"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], "MANAGER")
        membership_id = response.data["id"]

        response = self.client.patch(
            (
                f"/api/establishments/{self.establishment.pk}/members/"
                f"{membership_id}/"
            ),
            {"role": "CASHIER"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["role"], "CASHIER")

        membership = EstablishmentMembership.objects.get(pk=membership_id)
        self.assertEqual(membership.role.name, "cashier")

        response = self.client.delete(
            (
                f"/api/establishments/{self.establishment.pk}/members/"
                f"{membership_id}/"
            )
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)

    def test_member_cannot_access_an_unassigned_establishment(self):
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=self.staff,
            role=Group.objects.get(name="reception"),
        )
        foreign_owner = User.objects.create_user(
            email="foreign-owner@gympilote.test",
            password="SecurePassword123!",
        )
        foreign_organization = Organization.objects.create(
            owner=foreign_owner,
            name="Organisation étrangère",
        )
        foreign_establishment = Establishment.objects.create(
            organization=foreign_organization,
            name="Salle étrangère",
            code="ETRANGERE",
        )
        self.client.force_authenticate(user=self.staff)

        response = self.client.get(
            f"/api/establishments/{foreign_establishment.pk}/members/"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        response = self.client.get(
            f"/api/establishments/{foreign_establishment.pk}/"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        response = self.client.get("/api/establishments/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(self.establishment.pk),
        )

    def test_client_role_does_not_grant_staff_establishment_access(self):
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=self.staff,
            role=Group.objects.get(name="client"),
        )
        self.client.force_authenticate(user=self.staff)

        response = self.client.get("/api/establishments/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)

        response = self.client.get(f"/api/establishments/{self.establishment.pk}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_manager_cannot_grant_admin_role(self):
        manager = EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=self.staff,
            role=Group.objects.get(name="manager"),
        )
        target = User.objects.create_user(
            email="new-staff@gympilote.test",
            password="SecurePassword123!",
        )
        self.client.force_authenticate(user=self.staff)

        response = self.client.post(
            f"/api/establishments/{self.establishment.pk}/members/",
            {"email": target.email, "role": "ADMIN"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(
            EstablishmentMembership.objects.filter(
                pk=manager.pk,
                is_active=True,
            ).exists()
        )

    def test_invitation_creates_account_and_is_single_use(self):
        response = self.client.post(
            f"/api/establishments/{self.establishment.pk}/invitations/",
            {
                "email": "invited@gympilote.test",
                "first_name": "Employé",
                "last_name": "Invité",
                "role": "RECEPTIONIST",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("token", response.data)
        self.assertEqual(len(mail.outbox), 1)

        accept_url = next(
            word
            for word in mail.outbox[0].body.split()
            if "accept-invitation?" in word
        )
        token = parse_qs(urlparse(accept_url).query)["token"][0]
        anonymous_client = self.client_class()
        accept_response = anonymous_client.post(
            "/api/auth/accept-invitation/",
            {
                "token": token,
                "password": "InvitedAccountPassword123!",
            },
            format="json",
        )
        self.assertEqual(
            accept_response.status_code,
            status.HTTP_201_CREATED,
        )
        invited_user = User.objects.get(email="invited@gympilote.test")
        self.assertTrue(invited_user.email_verified)
        self.assertTrue(invited_user.check_password("InvitedAccountPassword123!"))
        membership = EstablishmentMembership.objects.get(user=invited_user)
        self.assertEqual(membership.role.name, "reception")

        replay_response = anonymous_client.post(
            "/api/auth/accept-invitation/",
            {
                "token": token,
                "password": "InvitedAccountPassword123!",
            },
            format="json",
        )
        self.assertEqual(
            replay_response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_resend_invitation_invalidates_old_token_and_creates_new_invitation(self):
        created = self.client.post(
            f"/api/establishments/{self.establishment.pk}/invitations/",
            {
                "email": "resent@gympilote.test",
                "first_name": "Ren",
                "last_name": "Voyée",
                "role": "RECEPTIONIST",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        old_invitation_id = created.data["id"]
        old_url = next(
            word
            for word in mail.outbox[-1].body.split()
            if "accept-invitation?" in word
        )
        old_token = parse_qs(urlparse(old_url).query)["token"][0]

        resent = self.client.post(
            (
                f"/api/establishments/{self.establishment.pk}/invitations/"
                f"{old_invitation_id}/resend/"
            ),
            {},
            format="json",
        )
        self.assertEqual(resent.status_code, status.HTTP_201_CREATED, resent.data)
        replay = self.client_class().post(
            "/api/auth/accept-invitation/",
            {"token": old_token, "password": "OldInvitationPassword123!"},
            format="json",
        )
        self.assertEqual(replay.status_code, status.HTTP_400_BAD_REQUEST)

    def test_revoked_invitation_cannot_create_an_account(self):
        response = self.client.post(
            f"/api/establishments/{self.establishment.pk}/invitations/",
            {
                "email": "revoked@gympilote.test",
                "role": "COACH",
            },
            format="json",
        )
        invitation_id = response.data["id"]
        invitation_url = next(
            word
            for word in mail.outbox[0].body.split()
            if "accept-invitation?" in word
        )
        token = parse_qs(urlparse(invitation_url).query)["token"][0]

        revoke_response = self.client.post(
            (
                f"/api/establishments/{self.establishment.pk}/invitations/"
                f"{invitation_id}/revoke/"
            ),
            {},
            format="json",
        )
        self.assertEqual(revoke_response.status_code, status.HTTP_200_OK)

        response = self.client_class().post(
            "/api/auth/accept-invitation/",
            {"token": token, "password": "RevokedInvitePassword123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(email="revoked@gympilote.test").exists())

    def test_private_membership_endpoint_rejects_anonymous_user(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(
            f"/api/establishments/{self.establishment.pk}/members/"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
