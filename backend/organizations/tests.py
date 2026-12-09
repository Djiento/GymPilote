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
