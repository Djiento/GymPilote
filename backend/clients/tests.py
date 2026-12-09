from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.roles import ensure_role_groups
from establishments.models import Establishment, EstablishmentMembership
from organizations.models import Organization

from .models import Client, ClientEstablishment, EmergencyContact


User = get_user_model()


def create_png_image():
    buffer = BytesIO()
    Image.new("RGB", (2, 2), color=(30, 80, 120)).save(buffer, format="PNG")
    return buffer.getvalue()


class ClientsAPITests(APITestCase):
    def setUp(self):
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(
            email="client-owner@gympilote.test",
            password="SecurePassword123!",
        )
        self.staff = User.objects.create_user(
            email="client-staff@gympilote.test",
            password="SecurePassword123!",
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation clients",
        )
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle centrale",
            code="CENTRALE",
        )
        self.second_establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle annexe",
            code="ANNEXE",
        )
        self.foreign_owner = User.objects.create_user(
            email="foreign-client-owner@gympilote.test",
            password="SecurePassword123!",
        )
        self.foreign_organization = Organization.objects.create(
            owner=self.foreign_owner,
            name="Organisation étrangère",
        )
        self.foreign_establishment = Establishment.objects.create(
            organization=self.foreign_organization,
            name="Salle étrangère",
            code="ETRANGERE",
        )
        self.client.force_authenticate(user=self.owner)

    def create_client(self, establishment_ids=None, **extra_data):
        data = {
            "first_name": extra_data.pop("first_name", "Awa"),
            "last_name": extra_data.pop("last_name", "Mensah"),
            "phone": extra_data.pop("phone", "+229 01 23 45 67"),
            "establishment_ids": establishment_ids or [str(self.establishment.pk)],
            **extra_data,
        }
        return self.client.post("/api/clients/", data, format="json")

    def test_create_client_without_user_or_email_generates_org_unique_code(self):
        response = self.create_client()

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )
        self.assertTrue(response.data["code"].startswith("CLI-"))
        self.assertEqual(response.data["organization"], str(self.organization.pk))
        self.assertIsNone(response.data["user"])
        self.assertEqual(response.data["email"], "")
        client = Client.objects.get(pk=response.data["id"])
        self.assertEqual(client.created_by, self.owner)

        another_organization_client = Client.objects.create(
            organization=self.foreign_organization,
            code=client.code,
            first_name="Autre",
            last_name="Personne",
            phone="+229 11 22 33 44",
        )
        self.assertEqual(another_organization_client.code, client.code)

    def test_optional_account_link_requires_client_membership(self):
        account = User.objects.create_user(
            email="client-account@gympilote.test",
            password="SecurePassword123!",
        )
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=account,
            role=Group.objects.get(name="client"),
        )
        linked = self.create_client(user=str(account.pk))
        self.assertEqual(linked.status_code, status.HTTP_201_CREATED)
        self.assertEqual(linked.data["user"], account.pk)
        duplicate_link = self.create_client(
            first_name="Autre",
            user=str(account.pk),
        )
        self.assertEqual(duplicate_link.status_code, status.HTTP_400_BAD_REQUEST)

        unassigned = User.objects.create_user(
            email="unassigned-account@gympilote.test",
            password="SecurePassword123!",
        )
        rejected = self.create_client(user=str(unassigned.pk))
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

        unlinked = self.client.patch(
            f"/api/clients/{linked.data['id']}/",
            {"user": None},
            format="json",
        )
        self.assertEqual(unlinked.status_code, status.HTTP_200_OK)
        self.assertIsNone(unlinked.data["user"])

    def test_client_code_is_unique_within_organization(self):
        first = self.create_client()
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        second = self.create_client(first_name="Komi")
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(first.data["code"], second.data["code"])
        self.assertEqual(
            Client.objects.filter(organization=self.organization).count(),
            2,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Client.objects.create(
                organization=self.organization,
                code=first.data["code"],
                first_name="Doublon",
                last_name="Code",
                phone="+229 11 22 33 44",
            )

    def test_edit_client_profile_and_reject_future_birth_date(self):
        created = self.create_client()
        client_id = created.data["id"]

        response = self.client.patch(
            f"/api/clients/{client_id}/",
            {"first_name": "Aminata", "city": "Cotonou"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["first_name"], "Aminata")

        invalid = self.client.patch(
            f"/api/clients/{client_id}/",
            {"birth_date": (date.today() + timedelta(days=1)).isoformat()},
            format="json",
        )
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)

    def test_profile_photo_upload_remove_and_invalid_image_rejection(self):
        created = self.create_client()
        client_url = f"/api/clients/{created.data['id']}/"
        image = SimpleUploadedFile(
            "profile.png",
            create_png_image(),
            content_type="image/png",
        )
        response = self.client.patch(
            client_url,
            {"profile_photo": image},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertIn("/media/clients/", response.data["profile_photo"])
        self.assertNotIn("/home/", response.data["profile_photo"])
        first_photo_url = response.data["profile_photo"]

        replacement = SimpleUploadedFile(
            "replacement.png",
            create_png_image(),
            content_type="image/png",
        )
        replaced = self.client.patch(
            client_url,
            {"profile_photo": replacement},
            format="multipart",
        )
        self.assertEqual(replaced.status_code, status.HTTP_200_OK)
        self.assertNotEqual(replaced.data["profile_photo"], first_photo_url)

        invalid_image = SimpleUploadedFile(
            "malware.png",
            b"not an image",
            content_type="image/png",
        )
        rejected = self.client.patch(
            client_url,
            {"profile_photo": invalid_image},
            format="multipart",
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

        removed = self.client.patch(
            client_url,
            {"profile_photo": None},
            format="json",
        )
        self.assertEqual(removed.status_code, status.HTTP_200_OK)
        self.assertIsNone(removed.data["profile_photo"])

    def test_photo_size_limit_is_enforced(self):
        from .validators import validate_profile_photo

        upload = SimpleUploadedFile(
            "large.png",
            b"x" * (5 * 1024 * 1024 + 1),
            content_type="image/png",
        )
        with self.assertRaises(DjangoValidationError):
            validate_profile_photo(upload)

    def test_status_changes_and_archive_preserve_client(self):
        created = self.create_client()
        client_id = created.data["id"]

        blocked = self.client.post(
            f"/api/clients/{client_id}/status/",
            {"status": "BLOCKED"},
            format="json",
        )
        self.assertEqual(blocked.status_code, status.HTTP_200_OK)
        self.assertEqual(blocked.data["status"], Client.Status.BLOCKED)

        archived = self.client.post(
            f"/api/clients/{client_id}/archive/",
            {},
            format="json",
        )
        self.assertEqual(archived.status_code, status.HTTP_200_OK)
        self.assertEqual(archived.data["status"], Client.Status.ARCHIVED)
        self.assertTrue(Client.objects.filter(pk=client_id).exists())

        reactivation = self.client.post(
            f"/api/clients/{client_id}/status/",
            {"status": "ACTIVE"},
            format="json",
        )
        self.assertEqual(reactivation.status_code, status.HTTP_400_BAD_REQUEST)

    def test_archived_client_cannot_be_changed_by_regular_staff(self):
        created = self.create_client()
        client = Client.objects.get(pk=created.data["id"])
        client.status = Client.Status.ARCHIVED
        client.save(update_fields=["status", "updated_at"])
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=self.staff,
            role=Group.objects.get(name="manager"),
        )
        self.client.force_authenticate(user=self.staff)

        response = self.client.patch(
            f"/api/clients/{client.pk}/",
            {"city": "Porto-Novo"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_emergency_contacts_manage_single_primary_contact(self):
        created = self.create_client()
        collection_url = (
            f"/api/clients/{created.data['id']}/emergency-contacts/"
        )
        first = self.client.post(
            collection_url,
            {
                "full_name": "Koffi Mensah",
                "relationship": "Frère",
                "phone": "+229 90 12 34 56",
                "is_primary": True,
            },
            format="json",
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        second = self.client.post(
            collection_url,
            {
                "full_name": "Ama Mensah",
                "relationship": "Soeur",
                "phone": "+229 91 12 34 56",
                "is_primary": True,
            },
            format="json",
        )
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertFalse(
            EmergencyContact.objects.get(pk=first.data["id"]).is_primary
        )
        self.assertTrue(
            EmergencyContact.objects.get(pk=second.data["id"]).is_primary
        )

        updated = self.client.patch(
            f"{collection_url}{first.data['id']}/",
            {"phone": "+229 92 12 34 56", "is_primary": True},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertTrue(updated.data["is_primary"])
        self.assertFalse(
            EmergencyContact.objects.get(pk=second.data["id"]).is_primary
        )

        deleted = self.client.delete(f"{collection_url}{second.data['id']}/")
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)

    def test_client_can_be_associated_with_multiple_establishments(self):
        created = self.create_client()
        client_id = created.data["id"]
        response = self.client.post(
            f"/api/clients/{client_id}/establishments/",
            {"establishment_id": str(self.second_establishment.pk)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            ClientEstablishment.objects.filter(
                client_id=client_id,
                is_active=True,
            ).count(),
            2,
        )

        deactivated = self.client.delete(
            f"/api/clients/{client_id}/establishments/",
            {"establishment_id": str(self.second_establishment.pk)},
            format="json",
        )
        self.assertEqual(deactivated.status_code, status.HTTP_200_OK)
        self.assertFalse(deactivated.data["is_active"])

    def test_foreign_organization_establishment_association_is_rejected(self):
        response = self.create_client(
            establishment_ids=[str(self.foreign_establishment.pk)]
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        client_response = self.create_client()
        client = Client.objects.get(pk=client_response.data["id"])
        association = self.client.post(
            f"/api/clients/{client.pk}/establishments/",
            {"establishment_id": str(self.foreign_establishment.pk)},
            format="json",
        )
        self.assertEqual(association.status_code, status.HTTP_400_BAD_REQUEST)
        with self.assertRaises(DjangoValidationError):
            ClientEstablishment.objects.create(
                client=client,
                establishment=self.foreign_establishment,
            )

    def test_owner_access_and_foreign_organization_isolation(self):
        client_response = self.create_client()
        foreign_client = Client.objects.create(
            organization=self.foreign_organization,
            first_name="Dossier",
            last_name="Etranger",
            phone="+229 22 33 44 55",
        )
        response = self.client.get("/api/clients/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(
            client_response.data["id"],
            {item["id"] for item in response.data["results"]},
        )
        self.assertNotIn(
            str(foreign_client.pk),
            {item["id"] for item in response.data["results"]},
        )
        self.assertEqual(
            self.client.get(f"/api/clients/{foreign_client.pk}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_employee_access_is_limited_to_assigned_establishments(self):
        assigned_client = self.create_client()
        other_establishment_client = self.create_client(
            establishment_ids=[str(self.second_establishment.pk)],
            first_name="Client",
            last_name="Autre",
        )
        mixed_client = self.create_client(
            establishment_ids=[
                str(self.establishment.pk),
                str(self.second_establishment.pk),
            ],
            first_name="Client",
            last_name="Multiple",
        )
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=self.staff,
            role=Group.objects.get(name="manager"),
        )
        self.client.force_authenticate(user=self.staff)

        response = self.client.get("/api/clients/")
        visible_ids = {item["id"] for item in response.data["results"]}
        self.assertIn(assigned_client.data["id"], visible_ids)
        self.assertIn(mixed_client.data["id"], visible_ids)
        self.assertNotIn(other_establishment_client.data["id"], visible_ids)
        mixed = self.client.get(f"/api/clients/{mixed_client.data['id']}/")
        self.assertEqual(mixed.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["establishment_id"] for item in mixed.data["establishments"]],
            [str(self.establishment.pk)],
        )
        hidden_filter = self.client.get(
            f"/api/clients/?establishment_id={self.second_establishment.pk}"
        )
        self.assertEqual(hidden_filter.data["count"], 0)

    def test_internal_notes_are_hidden_without_sensitive_permission(self):
        created = self.create_client()
        client = Client.objects.get(pk=created.data["id"])
        client.internal_notes = "Information privée"
        client.save(update_fields=["internal_notes", "updated_at"])
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=self.staff,
            role=Group.objects.get(name="reception"),
        )
        self.client.force_authenticate(user=self.staff)
        response = self.client.get(f"/api/clients/{created.data['id']}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("internal_notes", response.data)

        rejected = self.client.patch(
            f"/api/clients/{created.data['id']}/",
            {"internal_notes": "Tentative"},
            format="json",
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

    def test_manager_can_access_sensitive_notes_only_in_assigned_scope(self):
        created = self.create_client(internal_notes="Note confidentielle")
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=self.staff,
            role=Group.objects.get(name="manager"),
        )
        self.client.force_authenticate(user=self.staff)

        response = self.client.get(f"/api/clients/{created.data['id']}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["internal_notes"], "Note confidentielle")

    def test_search_filters_and_history_only_return_existing_data(self):
        created = self.create_client(email="awa@example.test")
        self.create_client(first_name="Mariam", email="mariam@example.test")

        search = self.client.get("/api/clients/search/?search=awa")
        self.assertEqual(search.status_code, status.HTTP_200_OK)
        self.assertEqual(search.data["count"], 1)

        filtered = self.client.get(
            f"/api/clients/?email=awa%40example.test&"
            f"establishment_id={self.establishment.pk}"
        )
        self.assertEqual(filtered.data["count"], 1)

        history = self.client.get(
            f"/api/clients/{created.data['id']}/history/"
        )
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        self.assertIn("client", history.data)
        self.assertEqual(len(history.data["establishments"]), 1)

        invalid_date = self.client.get(
            "/api/clients/?created_after=not-a-date"
        )
        self.assertEqual(invalid_date.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_is_paginated(self):
        Client.objects.bulk_create(
            [
                Client(
                    organization=self.organization,
                    code=f"CLI-{index:032X}",
                    first_name=f"Client{index}",
                    last_name="Pagination",
                    phone="+229 90 00 00 00",
                )
                for index in range(26)
            ]
        )
        response = self.client.get("/api/clients/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 26)
        self.assertEqual(len(response.data["results"]), 25)
        self.assertIsNotNone(response.data["next"])

    def test_duplicate_detection_returns_warning_without_merging(self):
        first = self.create_client(
            first_name="Awa",
            last_name="Mensah",
            phone="+229 01 23 45 67",
            email="awa@example.test",
        )
        second = self.create_client(
            first_name="Awa",
            last_name="Mensah",
            phone="+229 01 23 45 67",
            email="awa@example.test",
        )
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        warnings = second.data["possible_duplicates"]
        self.assertTrue(warnings)
        self.assertEqual(warnings[0]["id"], first.data["id"])
        self.assertEqual(
            Client.objects.filter(organization=self.organization).count(),
            2,
        )

    def test_private_endpoints_require_authentication(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.get("/api/clients/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/clients/search/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_client_role_cannot_access_staff_client_records(self):
        created = self.create_client()
        client_account = User.objects.create_user(
            email="gym-client@gympilote.test",
            password="SecurePassword123!",
        )
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=client_account,
            role=Group.objects.get(name="client"),
        )
        self.client.force_authenticate(user=client_account)

        response = self.client.get("/api/clients/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(
            self.client.get(f"/api/clients/{created.data['id']}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
