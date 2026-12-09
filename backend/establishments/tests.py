from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import override_settings
from rest_framework.test import APITestCase
from rest_framework import status

from accounts.roles import ensure_role_groups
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
