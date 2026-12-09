from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.roles import ensure_role_groups
from clients.models import Client, ClientEstablishment
from establishments.models import (
    Establishment,
    EstablishmentMembership,
    EstablishmentSettings,
)
from organizations.models import Organization

from .dates import calculate_end_date
from .models import (
    Subscription,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionPlanAvailability,
    SubscriptionPlanPrice,
)
from .services import (
    activate_subscription,
    cancel_subscription,
    create_plan_price,
    pause_subscription,
    resume_subscription,
    sync_subscription_statuses,
)


User = get_user_model()


class SubscriptionDateTests(TestCase):
    def test_calendar_duration_uses_inclusive_end_dates(self):
        self.assertEqual(
            calculate_end_date(
                date(2024, 1, 31),
                1,
                SubscriptionPlan.DurationUnit.MONTHS,
            ),
            date(2024, 2, 28),
        )
        self.assertEqual(
            calculate_end_date(
                date(2024, 2, 29),
                1,
                SubscriptionPlan.DurationUnit.YEARS,
            ),
            date(2025, 2, 27),
        )
        self.assertEqual(
            calculate_end_date(
                date(2024, 3, 10),
                1,
                SubscriptionPlan.DurationUnit.DAYS,
            ),
            date(2024, 3, 10),
        )
        self.assertEqual(
            calculate_end_date(
                date(2024, 3, 10),
                1,
                SubscriptionPlan.DurationUnit.WEEKS,
            ),
            date(2024, 3, 16),
        )


class SubscriptionAPITests(APITestCase):
    def setUp(self):
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(
            email="subscription-owner@gympilote.test",
            password="SecurePassword123!",
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation abonnements",
        )
        self.establishment = self.make_establishment("CENTRALE")
        self.second_establishment = self.make_establishment("ANNEXE")
        self.client_record = Client.objects.create(
            organization=self.organization,
            first_name="Awa",
            last_name="Mensah",
            phone="+229 01020304",
        )
        ClientEstablishment.objects.create(
            client=self.client_record,
            establishment=self.establishment,
        )
        self.plan = SubscriptionPlan.objects.create(
            organization=self.organization,
            name="Mensuel",
            code="MONTHLY",
            duration_value=1,
            duration_unit=SubscriptionPlan.DurationUnit.MONTHS,
        )
        for establishment in (self.establishment, self.second_establishment):
            SubscriptionPlanAvailability.objects.create(
                plan=self.plan,
                establishment=establishment,
            )
        self.today = timezone.localdate()
        self.price = create_plan_price(
            plan=self.plan,
            establishment=self.establishment,
            amount=Decimal("10000.00"),
            valid_from=date(2020, 1, 1),
            actor=self.owner,
        )
        self.client.force_authenticate(user=self.owner)

    def make_establishment(self, code, organization=None):
        organization = organization or self.organization
        establishment = Establishment.objects.create(
            organization=organization,
            name=f"Salle {code}",
            code=code,
        )
        EstablishmentSettings.objects.create(establishment=establishment)
        return establishment

    def create_subscription(self, **overrides):
        payload = {
            "client_id": str(self.client_record.pk),
            "plan_id": str(self.plan.pk),
            "establishment_id": str(self.establishment.pk),
            "discount_amount": "0.00",
        }
        payload.update(overrides)
        response = self.client.post(
            "/api/subscriptions/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response

    def test_create_subscription_keeps_sale_snapshot_and_stays_pending(self):
        response = self.create_subscription(
            discount_amount="500.00",
            discount_reason="Offre lancement",
        )

        subscription = Subscription.objects.get(pk=response.data["id"])
        self.assertEqual(subscription.status, Subscription.Status.PENDING_PAYMENT)
        self.assertTrue(subscription.number.startswith("SUB-"))
        self.assertEqual(subscription.original_amount, Decimal("10000.00"))
        self.assertEqual(subscription.amount_due, Decimal("9500.00"))
        self.assertEqual(subscription.plan_name_snapshot, "Mensuel")
        self.assertEqual(
            subscription.end_date,
            calculate_end_date(
                self.today,
                1,
                SubscriptionPlan.DurationUnit.MONTHS,
            ),
        )
        self.assertTrue(
            subscription.establishment_access.filter(
                establishment=self.establishment,
                is_active=True,
            ).exists()
        )

        self.plan.name = "Nouvelle formule"
        self.plan.save(update_fields=["name", "updated_at"])
        subscription.refresh_from_db()
        self.assertEqual(subscription.plan_name_snapshot, "Mensuel")

    def test_activation_requires_manual_reason_and_records_event(self):
        created = self.create_subscription()
        subscription = Subscription.objects.get(pk=created.data["id"])

        with self.assertRaises(ValidationError):
            activate_subscription(subscription.pk, self.owner, reason="")

        activated = activate_subscription(
            subscription.pk,
            self.owner,
            reason="Offert par la direction",
        )
        self.assertEqual(activated.status, Subscription.Status.ACTIVE)
        event = SubscriptionEvent.objects.get(
            subscription=subscription,
            event_type=SubscriptionEvent.Type.ACTIVATED,
        )
        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.new_values["source"], "MANUAL")

    def test_monthly_subscription_ends_using_calendar_rule(self):
        response = self.create_subscription(start_date="2024-01-31")
        self.assertEqual(response.data["end_date"], "2024-02-28")

    def test_price_is_per_establishment_and_foreign_org_is_rejected(self):
        second_price = create_plan_price(
            plan=self.plan,
            establishment=self.second_establishment,
            amount=Decimal("12000.00"),
            valid_from=date(2020, 1, 1),
            actor=self.owner,
        )
        self.assertEqual(second_price.currency, "XOF")
        self.assertEqual(second_price.amount, Decimal("12000.00"))

        foreign_owner = User.objects.create_user(
            email="subscription-foreign@gympilote.test",
            password="SecurePassword123!",
        )
        foreign_org = Organization.objects.create(
            owner=foreign_owner,
            name="Autre organisation",
        )
        foreign_establishment = self.make_establishment("FOREIGN", foreign_org)
        with self.assertRaises(ValidationError):
            create_plan_price(
                plan=self.plan,
                establishment=foreign_establishment,
                amount=Decimal("5000.00"),
                valid_from=self.today,
                actor=self.owner,
            )

    def test_plan_code_is_unique_and_availability_controls_new_sales(self):
        created = self.client.post(
            "/api/subscription-plans/",
            {
                "organization": str(self.organization.pk),
                "name": "Hebdomadaire",
                "code": "WEEK",
                "duration_value": 1,
                "duration_unit": "WEEKS",
                "benefits": ["Accès salle"],
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        duplicate = self.client.post(
            "/api/subscription-plans/",
            {
                "organization": str(self.organization.pk),
                "name": "Semaine",
                "code": "week",
                "duration_value": 1,
                "duration_unit": "WEEKS",
            },
            format="json",
        )
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)

        unavailable = self.client.post(
            f"/api/subscription-plans/{self.plan.pk}/availability/",
            {
                "establishment_id": str(self.establishment.pk),
                "is_available": False,
            },
            format="json",
        )
        self.assertEqual(unavailable.status_code, status.HTTP_200_OK)
        rejected = self.client.post(
            "/api/subscriptions/",
            {
                "client_id": str(self.client_record.pk),
                "plan_id": str(self.plan.pk),
                "establishment_id": str(self.establishment.pk),
            },
            format="json",
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

    def test_new_price_period_does_not_rewrite_a_finite_tariff(self):
        future = self.today + timedelta(days=30)
        replacement = create_plan_price(
            plan=self.plan,
            establishment=self.establishment,
            amount=Decimal("11000.00"),
            valid_from=future,
            valid_until=future + timedelta(days=10),
            actor=self.owner,
        )
        self.price.refresh_from_db()
        self.assertEqual(self.price.valid_until, future - timedelta(days=1))
        with self.assertRaises(ValidationError):
            create_plan_price(
                plan=self.plan,
                establishment=self.establishment,
                amount=Decimal("12000.00"),
                valid_from=future + timedelta(days=5),
                valid_until=future + timedelta(days=20),
                actor=self.owner,
            )
        replacement.refresh_from_db()
        self.assertEqual(replacement.valid_until, future + timedelta(days=10))

    def test_renewal_creates_a_linked_subscription_and_prevents_duplicates(self):
        created = self.create_subscription()
        previous = activate_subscription(
            created.data["id"],
            self.owner,
            reason="Activation manuelle",
        )
        response = self.client.post(
            f"/api/subscriptions/{previous.pk}/renew/",
            {
                "plan_id": str(self.plan.pk),
                "establishment_id": str(self.establishment.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        successor = Subscription.objects.get(pk=response.data["id"])
        self.assertEqual(successor.previous_subscription, previous)
        self.assertEqual(
            successor.start_date,
            previous.end_date + timedelta(days=1),
        )
        duplicate = self.client.post(
            f"/api/subscriptions/{previous.pk}/renew/",
            {
                "plan_id": str(self.plan.pk),
                "establishment_id": str(self.establishment.pk),
            },
            format="json",
        )
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)

    def test_statistics_are_scoped_and_count_statuses(self):
        self.create_subscription()
        response = self.client.get("/api/subscriptions/statistics/")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(
            response.data["counts"][Subscription.Status.PENDING_PAYMENT],
            1,
        )
        self.assertEqual(response.data["by_establishment"][0]["total"], 1)

    def test_client_subscription_history_includes_current_subscription(self):
        created = self.create_subscription()
        activate_subscription(
            created.data["id"],
            self.owner,
            reason="Activation manuelle",
        )
        response = self.client.get(
            f"/api/clients/{self.client_record.pk}/subscriptions/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(
            response.data["current_subscription"]["id"],
            created.data["id"],
        )
        self.assertEqual(response.data["history"]["count"], 1)

    def test_price_can_be_deactivated_without_deleting_it(self):
        response = self.client.post(
            f"/api/subscription-plans/{self.plan.pk}/prices/{self.price.pk}/deactivate/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.price.refresh_from_db()
        self.assertFalse(self.price.is_active)
        self.assertTrue(SubscriptionPlanPrice.objects.filter(pk=self.price.pk).exists())

    def test_synchronization_activates_scheduled_and_expires_ended_subscriptions(self):
        scheduled_response = self.create_subscription(
            start_date=(self.today + timedelta(days=2)).isoformat(),
        )
        activate_subscription(
            scheduled_response.data["id"],
            self.owner,
            reason="Activation anticipée autorisée",
        )
        scheduled = Subscription.objects.get(pk=scheduled_response.data["id"])
        self.assertEqual(scheduled.status, Subscription.Status.SCHEDULED)

        expired_response = self.create_subscription(
            start_date=(self.today - timedelta(days=10)).isoformat(),
        )
        expired = Subscription.objects.get(pk=expired_response.data["id"])
        expired.start_date = self.today - timedelta(days=10)
        expired.end_date = self.today - timedelta(days=1)
        expired.status = Subscription.Status.ACTIVE
        expired.save(update_fields=["start_date", "end_date", "status", "updated_at"])

        updated = sync_subscription_statuses(
            {self.establishment.pk: self.today + timedelta(days=2)}
        )
        self.assertEqual(updated, 2)
        scheduled.refresh_from_db()
        expired.refresh_from_db()
        self.assertEqual(scheduled.status, Subscription.Status.ACTIVE)
        self.assertEqual(expired.status, Subscription.Status.EXPIRED)

    def test_other_organization_cannot_list_or_create_subscriptions(self):
        outsider = User.objects.create_user(
            email="subscription-outsider@gympilote.test",
            password="SecurePassword123!",
        )
        self.client.force_authenticate(user=outsider)
        listing = self.client.get("/api/subscriptions/")
        self.assertEqual(listing.status_code, status.HTTP_403_FORBIDDEN)
        denied = self.client.post(
            "/api/subscriptions/",
            {
                "client_id": str(self.client_record.pk),
                "plan_id": str(self.plan.pk),
                "establishment_id": str(self.establishment.pk),
            },
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    def test_receptionist_can_view_but_cannot_manually_activate(self):
        created = self.create_subscription()
        staff = User.objects.create_user(
            email="subscription-reception@gympilote.test",
            password="SecurePassword123!",
        )
        EstablishmentMembership.objects.create(
            user=staff,
            establishment=self.establishment,
            role=Group.objects.get(name="reception"),
        )
        self.client.force_authenticate(user=staff)
        visible = self.client.get(f"/api/subscriptions/{created.data['id']}/")
        self.assertEqual(visible.status_code, status.HTTP_200_OK)
        activation = self.client.post(
            f"/api/subscriptions/{created.data['id']}/activate/",
            {"reason": "Autorisation"},
            format="json",
        )
        self.assertEqual(activation.status_code, status.HTTP_403_FORBIDDEN)

    def test_pause_resume_and_cancel_are_audited(self):
        created = self.create_subscription()
        subscription = activate_subscription(
            created.data["id"],
            self.owner,
            reason="Activation manuelle",
        )
        pause = pause_subscription(
            subscription.pk,
            actor=self.owner,
            reason="Déplacement temporaire",
        )
        pause.start_date = self.today - timedelta(days=2)
        pause.save(update_fields=["start_date", "updated_at"])
        resumed, pause = resume_subscription(
            subscription.pk,
            actor=self.owner,
            actual_resume_date=self.today,
        )
        self.assertEqual(pause.extension_days, 2)
        self.assertEqual(
            resumed.end_date,
            subscription.end_date + timedelta(days=2),
        )

        pause_subscription(
            subscription.pk,
            actor=self.owner,
            reason="Nouvelle pause",
        )
        cancelled = cancel_subscription(
            subscription.pk,
            actor=self.owner,
            reason="Fin de contrat",
        )
        self.assertEqual(cancelled.status, Subscription.Status.CANCELLED)
        self.assertIsNotNone(
            cancelled.pauses.filter(closed_at__isnull=False).first()
        )
        self.assertEqual(
            cancelled.events.count(),
            6,
        )

