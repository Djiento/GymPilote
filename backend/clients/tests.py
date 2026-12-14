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


class ClientPortalSecurityTests(APITestCase):
    def setUp(self):
        from accounts.roles import ensure_role_groups
        from clients.models import ClientEstablishment
        from establishments.models import Establishment, EstablishmentMembership
        from organizations.models import Organization

        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(email="portal-owner@example.test", password="SafePass123!")
        self.organization = Organization.objects.create(owner=self.owner, name="Portail test")
        self.establishment = Establishment.objects.create(
            organization=self.organization, name="Salle portail", code="PORTAIL"
        )
        self.account_a = User.objects.create_user(email="client-a@example.test", password="SafePass123!")
        self.account_b = User.objects.create_user(email="client-b@example.test", password="SafePass123!")
        client_role = Group.objects.get(name="client")
        EstablishmentMembership.objects.create(user=self.account_a, establishment=self.establishment, role=client_role)
        EstablishmentMembership.objects.create(user=self.account_b, establishment=self.establishment, role=client_role)
        self.member_a = Client.objects.create(
            organization=self.organization,
            user=self.account_a,
            first_name="Awa",
            last_name="A",
            phone="+22901000001",
        )
        self.member_b = Client.objects.create(
            organization=self.organization,
            user=self.account_b,
            first_name="Komi",
            last_name="B",
            phone="+22901000002",
        )
        ClientEstablishment.objects.create(client=self.member_a, establishment=self.establishment)
        ClientEstablishment.objects.create(client=self.member_b, establishment=self.establishment)

    def test_portal_rejects_anonymous_and_unlinked_staff_accounts(self):
        paths = (
            "/api/portal/dashboard/",
            "/api/portal/profile/",
            "/api/portal/subscriptions/",
            "/api/portal/payments/",
            "/api/portal/attendance/",
            "/api/portal/training/assignments/",
            "/api/portal/training/workouts/",
            "/api/portal/nutrition/assignments/",
            "/api/portal/nutrition/diary/",
            "/api/portal/bookings/",
        )
        for path in paths:
            with self.subTest(path=path):
                self.client.force_authenticate(user=None)
                self.assertIn(self.client.get(path).status_code, (401, 403))
                self.client.force_authenticate(user=self.owner)
                self.assertIn(self.client.get(path).status_code, (403, 404))

    def test_linked_profile_requires_matching_active_client_membership(self):
        from clients.models import ClientEstablishment
        from establishments.models import EstablishmentMembership

        account = User.objects.create_user(
            email="linked-without-client-role@example.test",
            password="SafePass123!",
        )
        member = Client.objects.create(
            organization=self.organization,
            user=account,
            first_name="Sans",
            last_name="Rôle client",
            phone="+22901000004",
        )
        ClientEstablishment.objects.create(
            client=member,
            establishment=self.establishment,
        )
        staff_membership = EstablishmentMembership.objects.create(
            user=account,
            establishment=self.establishment,
            role=Group.objects.get(name="reception"),
            is_active=True,
        )

        self.client.force_authenticate(user=account)
        response = self.client.get("/api/portal/dashboard/")
        self.assertIn(response.status_code, (403, 404))

        staff_membership.role = Group.objects.get(name="client")
        staff_membership.save(update_fields=["role"])
        response = self.client.get("/api/portal/dashboard/")
        self.assertEqual(response.status_code, 200, response.data)

    def test_portal_resolves_self_and_only_updates_allowed_profile_fields(self):
        self.client.force_authenticate(user=self.account_a)
        response = self.client.get("/api/portal/profile/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(self.member_a.pk))
        self.assertNotEqual(response.data["id"], str(self.member_b.pk))

        updated = self.client.patch(
            "/api/portal/profile/",
            {
                "first_name": "Awa mise à jour",
                "id": str(self.member_b.pk),
                "user": str(self.account_b.pk),
                "status": "BLOCKED",
                "organization": str(self.member_b.organization_id),
            },
            format="json",
        )
        self.assertEqual(updated.status_code, 200, updated.data)
        self.member_a.refresh_from_db()
        self.assertEqual(self.member_a.first_name, "Awa mise à jour")
        self.assertEqual(self.member_a.user_id, self.account_a.pk)
        self.assertEqual(self.member_a.status, Client.Status.ACTIVE)
        self.assertEqual(self.member_b.first_name, "Komi")

    def test_personal_lists_and_direct_details_are_isolated(self):
        from django.utils import timezone
        from attendance.models import Attendance
        from establishments.models import EstablishmentSettings
        from finance.models import Payment, PaymentMethod
        from notifications.models import Notification
        from subscriptions.models import Subscription, SubscriptionPlan, SubscriptionPlanPrice
        from training.models import (
            CoachProfile,
            FoodDiaryEntry,
            NutritionAssignment,
            NutritionProgram,
            TrainingAssignment,
            TrainingProgram,
            WorkoutLog,
        )

        now = timezone.now()
        EstablishmentSettings.objects.create(establishment=self.establishment, currency="XOF")
        plan = SubscriptionPlan.objects.create(
            organization=self.organization,
            name="Formule portail",
            code="PORTAIL-PLAN",
            duration_value=1,
            duration_unit=SubscriptionPlan.DurationUnit.MONTHS,
        )
        price = SubscriptionPlanPrice.objects.create(
            plan=plan,
            establishment=self.establishment,
            amount="12000.00",
            currency="XOF",
            valid_from=now.date() - timedelta(days=5),
            is_active=True,
        )
        subscription = Subscription.objects.create(
            organization=self.organization,
            client=self.member_b,
            plan=plan,
            establishment=self.establishment,
            price=price,
            start_date=now.date(),
            end_date=now.date() + timedelta(days=30),
            duration_value_snapshot=1,
            duration_unit_snapshot=SubscriptionPlan.DurationUnit.MONTHS,
            plan_name_snapshot=plan.name,
            plan_code_snapshot=plan.code,
            original_amount="12000.00",
            currency="XOF",
            discount_amount="0.00",
            amount_due="12000.00",
            status=Subscription.Status.ACTIVE,
        )
        payment = Payment.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            client=self.member_b,
            payment_method=PaymentMethod.objects.get(code="CASH"),
            reference="PORTAL-FOREIGN-PAY",
            amount="12000.00",
            currency="XOF",
            status=Payment.Status.CONFIRMED,
            confirmed_at=now,
        )
        Attendance.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            client=self.member_b,
            checked_in_at=now,
            status=Attendance.Status.PRESENT,
        )
        FoodDiaryEntry.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            member=self.member_b,
            meal_date=now.date(),
            meal_name="Entrée privée",
        )
        coach = CoachProfile.objects.create(organization=self.organization, user=self.owner)
        training_program = TrainingProgram.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            coach=coach,
            name="Programme privé",
            goal=TrainingProgram.Goal.STRENGTH,
            level=TrainingProgram.Level.BEGINNER,
        )
        TrainingAssignment.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            client=self.member_b,
            coach=coach,
            source_program=training_program,
            snapshot_program=training_program,
            start_date=now.date(),
            status=TrainingAssignment.Status.ACTIVE,
        )
        WorkoutLog.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            client=self.member_b,
            performed_at=now,
        )
        nutrition_program = NutritionProgram.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            coach=coach,
            member=self.member_b,
            name="Nutrition privée",
            goal=NutritionProgram.Goal.HABITS,
            status=NutritionProgram.Status.ACTIVE,
            is_template=False,
            snapshot_for_member=self.member_b,
        )
        NutritionAssignment.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            member=self.member_b,
            coach=coach,
            source_program=nutrition_program,
            snapshot_program=nutrition_program,
            starts_on=now.date(),
            status=NutritionAssignment.Status.ACTIVE,
        )
        private_notification = Notification.objects.create(
            organization=self.organization,
            recipient=self.account_b,
            title="Message privé",
            message="Notification pour B",
        )
        self.client.force_authenticate(user=self.account_a)
        for path in (
            "/api/portal/subscriptions/",
            "/api/portal/payments/",
            "/api/portal/attendance/",
            "/api/portal/training/assignments/",
            "/api/portal/training/workouts/",
            "/api/portal/nutrition/assignments/",
            "/api/portal/nutrition/diary/",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["count"], 0)
        self.assertEqual(
            self.client.get(f"/api/portal/subscriptions/{subscription.pk}/").status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/api/portal/payments/{payment.pk}/").status_code,
            404,
        )
        self.assertEqual(self.client.get("/api/notifications/notifications/").data["count"], 0)
        self.assertEqual(
            self.client.get(f"/api/notifications/notifications/{private_notification.pk}/").status_code,
            404,
        )
        self.client.force_authenticate(user=self.account_b)
        for path in (
            "/api/portal/subscriptions/",
            "/api/portal/payments/",
            "/api/portal/attendance/",
            "/api/portal/training/assignments/",
            "/api/portal/training/workouts/",
            "/api/portal/nutrition/assignments/",
            "/api/portal/nutrition/diary/",
        ):
            with self.subTest(member="B", path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["count"], 1)
        self.assertEqual(self.client.get("/api/notifications/notifications/").data["count"], 1)
        self.assertEqual(
            self.client.get(f"/api/portal/subscriptions/{subscription.pk}/").status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/portal/payments/{payment.pk}/").status_code,
            200,
        )

    def test_bookings_use_backend_capacity_waitlist_and_self_cancellation(self):
        from datetime import timedelta
        from django.utils import timezone
        from training.models import CoachProfile, SessionRegistration, TrainingSession

        coach = CoachProfile.objects.create(organization=self.organization, user=self.owner)
        starts_at = timezone.now() + timedelta(days=3)
        session = TrainingSession.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            coach=coach,
            kind=TrainingSession.Kind.GROUP,
            title="Circuit du soir",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=1),
            capacity=1,
            waitlist_enabled=True,
        )

        self.client.force_authenticate(user=self.account_a)
        available = self.client.get("/api/portal/bookings/")
        self.assertEqual(available.status_code, 200, available.data)
        self.assertEqual(available.data["count"], 1)
        self.assertEqual(available.data["results"][0]["booked_count"], 0)
        booked = self.client.post(
            "/api/portal/bookings/create/",
            {"session_id": str(session.pk)},
            format="json",
        )
        self.assertEqual(booked.status_code, 201, booked.data)
        self.assertEqual(booked.data["status"], SessionRegistration.Status.BOOKED)

        self.client.force_authenticate(user=self.account_b)
        waiting = self.client.post(
            "/api/portal/bookings/create/",
            {"session_id": str(session.pk)},
            format="json",
        )
        self.assertEqual(waiting.status_code, 201, waiting.data)
        self.assertEqual(waiting.data["status"], SessionRegistration.Status.WAITLISTED)
        self.assertEqual(waiting.data["waitlist_position"], 1)

        self.client.force_authenticate(user=self.account_a)
        cancelled = self.client.post(
            f"/api/portal/bookings/{session.pk}/cancel/",
            {},
            format="json",
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.data)
        promoted = SessionRegistration.objects.get(pk=waiting.data["id"])
        self.assertEqual(promoted.status, SessionRegistration.Status.BOOKED)

        self.client.force_authenticate(user=self.account_b)
        listed = self.client.get("/api/portal/bookings/")
        self.assertEqual(listed.status_code, 200, listed.data)
        self.assertEqual(
            listed.data["results"][0]["registration"]["status"],
            SessionRegistration.Status.BOOKED,
        )
        dashboard = self.client.get("/api/portal/dashboard/")
        self.assertEqual(dashboard.status_code, 200, dashboard.data)
        self.assertEqual(len(dashboard.data["upcoming_sessions"]), 1)
        self.assertEqual(
            dashboard.data["upcoming_sessions"][0]["session_id"],
            str(session.pk),
        )
        self.assertEqual(
            dashboard.data["upcoming_sessions"][0]["registration_status"],
            SessionRegistration.Status.BOOKED,
        )

    def test_staff_invitation_activates_only_the_unique_matching_client_profile(self):
        from urllib.parse import parse_qs, urlparse
        from django.core import mail
        from clients.models import ClientEstablishment

        member = Client.objects.create(
            organization=self.organization,
            first_name="Mina",
            last_name="Invitée",
            phone="+22901000003",
            email="mina.portal@example.test",
        )
        ClientEstablishment.objects.create(client=member, establishment=self.establishment)
        self.client.force_authenticate(user=self.owner)
        invited = self.client.post(
            f"/api/clients/{member.pk}/portal-invitation/",
            {},
            format="json",
        )
        self.assertEqual(invited.status_code, 201, invited.data)
        self.assertEqual(invited.data["role"], "CLIENT")
        self.assertNotIn("token", invited.data)
        self.assertEqual(len(mail.outbox), 1)

        accept_url = next(
            word for word in mail.outbox[0].body.split()
            if "accept-invitation?" in word
        )
        token = parse_qs(urlparse(accept_url).query)["token"][0]
        anonymous_client = self.client_class()
        accepted = anonymous_client.post(
            "/api/auth/accept-invitation/",
            {"token": token, "password": "MemberPortalPassword123!"},
            format="json",
        )
        self.assertEqual(accepted.status_code, 201, accepted.data)
        self.assertTrue(accepted.data["client_portal_linked"])
        member.refresh_from_db()
        self.assertEqual(member.user.email, "mina.portal@example.test")
        logged_in = anonymous_client.post(
            "/api/auth/login/",
            {"email": "mina.portal@example.test", "password": "MemberPortalPassword123!"},
            format="json",
        )
        self.assertEqual(logged_in.status_code, 200, logged_in.data)
        self.assertEqual(
            anonymous_client.get("/api/portal/profile/").data["id"],
            str(member.pk),
        )
