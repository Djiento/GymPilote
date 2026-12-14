from django.test import TestCase


from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status

from .models import Organization, OrganizationSettings

User = get_user_model()


class OrganizationAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="owner1@gympilote.test",
            password="TestPassword123!",
        )
        self.other_user = User.objects.create_user(
            email="owner2@gympilote.test",
            password="TestPassword123!",
        )
        self.client.force_authenticate(user=self.user)

    def test_create_organization(self):
        response = self.client.post(
            "/api/organizations/",
            {"name": "Gym Excellence"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            Organization.objects.filter(owner=self.user).count(),
            1,
        )
        self.assertTrue(
            OrganizationSettings.objects.filter(
                organization__owner=self.user
            ).exists()
        )

    def test_owner_cannot_see_other_organizations(self):
        Organization.objects.create(
            owner=self.other_user,
            name="Organisation privée",
            slug="organisation-privee",
        )

        response = self.client.get("/api/organizations/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_owner_can_update_organization(self):
        organization = Organization.objects.create(
            owner=self.user,
            name="Ancien nom",
            slug="ancien-nom",
        )

        response = self.client.patch(
            f"/api/organizations/{organization.id}/",
            {"name": "Nouveau nom"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        organization.refresh_from_db()
        self.assertEqual(organization.name, "Nouveau nom")

    def test_owner_can_update_organization_contact_settings(self):
        organization = Organization.objects.create(
            owner=self.user,
            name="Organisation locale",
        )
        response = self.client.patch(
            f"/api/organizations/{organization.pk}/settings/",
            {
                "legal_name": "Gym Excellence SARL",
                "email": "contact@gympilote.test",
                "phone": "+22900000000",
                "city": "Cotonou",
                "country": "Bénin",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        organization.settings.refresh_from_db()
        self.assertEqual(organization.settings.legal_name, "Gym Excellence SARL")
        self.assertEqual(organization.settings.email, "contact@gympilote.test")
        self.assertEqual(organization.settings.city, "Cotonou")

    def test_other_owner_cannot_access_organization_contact_settings(self):
        organization = Organization.objects.create(
            owner=self.other_user,
            name="Organisation privée",
        )
        response = self.client.patch(
            f"/api/organizations/{organization.pk}/settings/",
            {"phone": "+22900000000"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_cannot_access_another_owner_organization(self):
        organization = Organization.objects.create(
            owner=self.other_user,
            name="Organisation privée",
            slug="organisation-privee",
        )

        response = self.client.get(
            f"/api/organizations/{organization.id}/"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
