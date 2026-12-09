from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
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
from subscriptions.models import (
    Subscription,
    SubscriptionPause,
    SubscriptionPlan,
    SubscriptionPlanAvailability,
)
from subscriptions.services import (
    activate_subscription,
    create_plan_price,
    create_subscription,
)

from .models import AccessAttempt, AccessPolicy, Attendance, AttendanceEvent
from .reporting import (
    attendance_anomalies,
    attendance_dashboard,
    attendance_report,
    peak_hour_report,
)
from .services import (
    AccessControlService,
    cancel_attendance,
    check_access,
    correct_attendance,
    register_entry,
    register_exit,
)


User = get_user_model()


class AttendanceFixtureMixin:
    def setUp(self):
        super().setUp()
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(
            email="attendance-owner@gympilote.test",
            password=None,
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation présence",
        )
        self.establishment = self.make_establishment("CENTRALE")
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
        SubscriptionPlanAvailability.objects.create(
            plan=self.plan,
            establishment=self.establishment,
        )
        self.price = create_plan_price(
            plan=self.plan,
            establishment=self.establishment,
            amount=Decimal("10000.00"),
            valid_from=date(2020, 1, 1),
            actor=self.owner,
        )
        self.subscription = create_subscription(
            client=self.client_record,
            plan=self.plan,
            establishment=self.establishment,
            actor=self.owner,
            start_date=timezone.localdate() - timedelta(days=1),
        )
        self.subscription = activate_subscription(
            self.subscription.pk,
            self.owner,
            reason="Activation de test",
        )
        self.policy = AccessPolicy.objects.create(
            establishment=self.establishment,
        )

    def make_establishment(self, code, organization=None, timezone_name=None):
        organization = organization or self.organization
        establishment = Establishment.objects.create(
            organization=organization,
            name=f"Salle {code}",
            code=code,
        )
        EstablishmentSettings.objects.create(
            establishment=establishment,
            timezone=timezone_name or "Africa/Porto-Novo",
        )
        return establishment

    def create_entry(self, **overrides):
        values = {
            "establishment_id": self.establishment.pk,
            "client_id": self.client_record.pk,
            "actor": self.owner,
            "idempotency_key": f"entry-{timezone.now().timestamp()}",
        }
        values.update(overrides)
        return register_entry(**values)

    def create_attendance(self, **overrides):
        values = {
            "organization": self.organization,
            "establishment": self.establishment,
            "client": self.client_record,
            "subscription": self.subscription,
        }
        values.update(overrides)
        return Attendance.objects.create(**values)

    def create_staff(self, role_name="reception"):
        user = User.objects.create_user(
            email=f"{role_name}-{User.objects.count()}@gympilote.test",
            password=None,
        )
        role = Group.objects.get(name=role_name)
        EstablishmentMembership.objects.create(
            user=user,
            establishment=self.establishment,
            role=role,
        )
        return user


class AttendanceServiceTests(AttendanceFixtureMixin, TestCase):
    def test_entry_with_valid_active_subscription_creates_presence_and_attempt(self):
        result = self.create_entry()
        self.assertTrue(result.allowed)
        self.assertEqual(result.attendance.status, Attendance.Status.PRESENT)
        self.assertEqual(result.attempt.result, AccessAttempt.Result.ALLOWED)
        self.assertTrue(
            AttendanceEvent.objects.filter(
                attendance=result.attendance,
                event_type=AttendanceEvent.Type.ENTRY_REGISTERED,
            ).exists()
        )

    def test_entry_without_subscription_is_denied_and_logged(self):
        client_without_subscription = Client.objects.create(
            organization=self.organization,
            first_name="Sans",
            last_name="Abonnement",
            phone="+229 07776655",
        )
        ClientEstablishment.objects.create(
            client=client_without_subscription,
            establishment=self.establishment,
        )
        result = self.create_entry(client_id=client_without_subscription.pk)
        self.assertFalse(result.allowed)
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.NO_SUBSCRIPTION)

    def test_entry_with_expired_subscription_is_denied(self):
        self.subscription.end_date = timezone.localdate() - timedelta(days=1)
        self.subscription.save(update_fields=["end_date"])
        result = self.create_entry()
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.SUBSCRIPTION_EXPIRED,
        )

    def test_active_but_expired_subscription_is_not_authorized_by_status_alone(self):
        self.subscription.end_date = timezone.localdate() - timedelta(days=1)
        self.subscription.save(update_fields=["end_date"])
        decision = AccessControlService.evaluate(
            client=self.client_record,
            establishment=self.establishment,
            policy=self.policy,
            moment=timezone.now(),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, AccessAttempt.Reason.SUBSCRIPTION_EXPIRED)

    def test_paused_subscription_is_denied(self):
        self.subscription.status = Subscription.Status.PAUSED
        self.subscription.save(update_fields=["status"])
        result = self.create_entry()
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.SUBSCRIPTION_PAUSED)

    def test_open_pause_blocks_an_active_subscription(self):
        SubscriptionPause.objects.create(
            subscription=self.subscription,
            start_date=timezone.localdate(),
            reason="Pause administrative",
        )
        result = self.create_entry()
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.SUBSCRIPTION_PAUSED)

    def test_suspended_subscription_is_denied(self):
        self.subscription.status = Subscription.Status.SUSPENDED
        self.subscription.save(update_fields=["status"])
        result = self.create_entry()
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.SUBSCRIPTION_SUSPENDED,
        )

    def test_cancelled_subscription_is_denied(self):
        self.subscription.status = Subscription.Status.CANCELLED
        self.subscription.save(update_fields=["status"])
        result = self.create_entry()
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.SUBSCRIPTION_CANCELLED,
        )

    def test_subscription_that_has_not_started_is_denied(self):
        self.subscription.status = Subscription.Status.SCHEDULED
        self.subscription.start_date = timezone.localdate() + timedelta(days=3)
        self.subscription.end_date += timedelta(days=3)
        self.subscription.save(update_fields=["status", "start_date", "end_date"])
        result = self.create_entry()
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.SUBSCRIPTION_NOT_STARTED,
        )

    def test_blocked_client_is_denied(self):
        self.client_record.status = Client.Status.BLOCKED
        self.client_record.save(update_fields=["status"])
        result = self.create_entry()
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.CLIENT_BLOCKED)

    def test_inactive_client_is_denied(self):
        self.client_record.status = Client.Status.INACTIVE
        self.client_record.save(update_fields=["status"])
        result = self.create_entry()
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.CLIENT_INACTIVE)

    def test_client_from_another_organization_is_not_found(self):
        other_owner = User.objects.create_user(
            email="other-owner@gympilote.test",
            password=None,
        )
        other_org = Organization.objects.create(
            owner=other_owner,
            name="Autre organisation",
        )
        other_client = Client.objects.create(
            organization=other_org,
            first_name="Kossi",
            last_name="Doe",
            phone="+229 09080706",
        )
        result = self.create_entry(client_id=other_client.pk)
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.CLIENT_NOT_FOUND)

    def test_unassigned_client_is_denied(self):
        ClientEstablishment.objects.filter(
            client=self.client_record,
            establishment=self.establishment,
        ).update(is_active=False)
        self.subscription.establishment_access.update(is_active=False)
        result = self.create_entry()
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.CLIENT_NOT_ASSIGNED)

    def test_inactive_subscription_establishment_link_is_denied(self):
        self.subscription.establishment_access.update(is_active=False)
        result = self.create_entry()
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.ESTABLISHMENT_NOT_AUTHORIZED,
        )

    def test_subscription_link_can_authorize_a_client_not_directly_assigned(self):
        ClientEstablishment.objects.filter(
            client=self.client_record,
            establishment=self.establishment,
        ).update(is_active=False)
        result = self.create_entry()
        self.assertTrue(result.allowed)

    def test_presence_already_open_is_denied(self):
        self.create_attendance()
        result = self.create_entry()
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.ALREADY_PRESENT)

    def test_presence_conflict_creates_no_second_open_presence(self):
        self.create_attendance()
        result = self.create_entry()
        self.assertFalse(result.allowed)
        self.assertEqual(
            Attendance.objects.filter(status=Attendance.Status.PRESENT).count(),
            1,
        )

    def test_multiple_entries_can_be_disabled_per_day(self):
        self.policy.allow_multiple_daily_entries = False
        self.policy.save()
        local_now = datetime.combine(
            timezone.localdate(),
            time(18, 0),
            tzinfo=ZoneInfo("Africa/Porto-Novo"),
        )
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=local_now - timedelta(minutes=60),
            checked_out_at=local_now - timedelta(minutes=30),
        )
        result = self.create_entry(moment=local_now)
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.MULTIPLE_DAILY_ENTRIES_DISABLED,
        )

    def test_new_entry_is_allowed_after_previous_visit_is_closed(self):
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=timezone.now() - timedelta(minutes=120),
            checked_out_at=timezone.now() - timedelta(minutes=60),
        )
        result = self.create_entry()
        self.assertTrue(result.allowed)

    def test_entry_cooldown_is_enforced(self):
        self.policy.minimum_minutes_between_entries = 30
        self.policy.save()
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=timezone.now() - timedelta(minutes=20),
            checked_out_at=timezone.now() - timedelta(minutes=10),
        )
        result = self.create_entry()
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.ENTRY_COOLDOWN)

    def test_entry_is_allowed_after_cooldown(self):
        self.policy.minimum_minutes_between_entries = 30
        self.policy.save()
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=timezone.now() - timedelta(minutes=60),
            checked_out_at=timezone.now() - timedelta(minutes=31),
        )
        self.assertTrue(self.create_entry().allowed)

    def test_opening_hours_reject_an_entry_outside_the_window(self):
        self.policy.enforce_opening_hours = True
        self.policy.opening_time = time(13, 0)
        self.policy.closing_time = time(14, 0)
        self.policy.save()
        local_now = datetime.combine(
            timezone.localdate(),
            time(12, 0),
            tzinfo=ZoneInfo("Africa/Porto-Novo"),
        )
        result = self.create_entry(moment=local_now)
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.OUTSIDE_OPENING_HOURS,
        )

    def test_opening_hours_support_a_window_crossing_midnight(self):
        self.policy.enforce_opening_hours = True
        self.policy.opening_time = time(22, 0)
        self.policy.closing_time = time(6, 0)
        self.policy.save()
        local_now = timezone.now().astimezone(
            timezone.get_current_timezone()
        )
        decision = AccessControlService.evaluate(
            client=self.client_record,
            establishment=self.establishment,
            policy=self.policy,
            moment=local_now,
        )
        self.assertEqual(
            decision.allowed,
            local_now.time().replace(tzinfo=None) >= time(22, 0)
            or local_now.time().replace(tzinfo=None) < time(6, 0),
        )

    def test_invalid_establishment_timezone_denies_access_with_audit(self):
        self.establishment.settings.timezone = "Invalid/Zone"
        self.establishment.settings.save(update_fields=["timezone"])
        result = self.create_entry()
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.CONFIGURATION_ERROR,
        )

    def test_naive_entry_datetime_is_denied(self):
        result = self.create_entry(moment=datetime(2026, 1, 1, 10, 0))
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.CONFIGURATION_ERROR,
        )

    def test_repeated_idempotency_key_returns_the_same_entry(self):
        key = "same-entry-operation"
        first = self.create_entry(idempotency_key=key)
        second = self.create_entry(idempotency_key=key)
        self.assertFalse(first.idempotent_replay)
        self.assertTrue(second.idempotent_replay)
        self.assertEqual(first.attendance.pk, second.attendance.pk)
        self.assertEqual(Attendance.objects.count(), 1)

    def test_reusing_idempotency_key_for_changed_payload_is_rejected(self):
        self.create_entry(idempotency_key="fixed-key")
        with self.assertRaises(ValidationError):
            self.create_entry(
                idempotency_key="fixed-key",
                comment="Payload différent",
            )

    def test_denied_access_attempt_is_persisted(self):
        self.client_record.status = Client.Status.BLOCKED
        self.client_record.save(update_fields=["status"])
        result = self.create_entry()
        self.assertTrue(
            AccessAttempt.objects.filter(
                pk=result.attempt.pk,
                result=AccessAttempt.Result.DENIED,
            ).exists()
        )

    def test_denied_access_does_not_create_presence(self):
        self.subscription.status = Subscription.Status.SUSPENDED
        self.subscription.save(update_fields=["status"])
        result = self.create_entry()
        self.assertIsNone(result.attendance)
        self.assertFalse(
            Attendance.objects.filter(status=Attendance.Status.PRESENT).exists()
        )

    def test_exceptional_entry_allows_expired_subscription(self):
        self.subscription.end_date = timezone.localdate() - timedelta(days=1)
        self.subscription.save(update_fields=["end_date"])
        self.policy.allow_exceptional_entries = True
        self.policy.save()
        result = self.create_entry(
            exceptional=True,
            exceptional_reason="Renouvellement en cours",
        )
        self.assertTrue(result.allowed)
        self.assertTrue(result.attendance.is_exceptional)

    def test_exceptional_entry_is_disabled_by_default(self):
        result = self.create_entry(
            exceptional=True,
            exceptional_reason="Motif",
        )
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.EXCEPTIONAL_ACCESS_DISABLED,
        )

    def test_exceptional_entry_requires_reason_by_default(self):
        self.policy.allow_exceptional_entries = True
        self.policy.save()
        result = self.create_entry(exceptional=True, exceptional_reason="")
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.EXCEPTIONAL_REASON_REQUIRED,
        )

    def test_exceptional_reason_can_be_optional_when_policy_allows_it(self):
        self.subscription.end_date = timezone.localdate() - timedelta(days=1)
        self.subscription.save(update_fields=["end_date"])
        self.policy.allow_exceptional_entries = True
        self.policy.exceptional_reason_required = False
        self.policy.save()
        result = self.create_entry(exceptional=True, exceptional_reason="")
        self.assertTrue(result.allowed)
        self.assertEqual(result.attendance.exceptional_reason, "")

    def test_exceptional_entry_requires_specific_permission(self):
        self.policy.allow_exceptional_entries = True
        self.policy.save()
        receptionist = self.create_staff()
        result = self.create_entry(
            actor=receptionist,
            exceptional=True,
            exceptional_reason="Accord responsable",
        )
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.EXCEPTIONAL_PERMISSION_REQUIRED,
        )

    def test_exceptional_entry_cannot_bypass_a_blocked_client(self):
        self.policy.allow_exceptional_entries = True
        self.policy.save()
        self.client_record.status = Client.Status.BLOCKED
        self.client_record.save(update_fields=["status"])
        result = self.create_entry(
            exceptional=True,
            exceptional_reason="Direction",
        )
        self.assertEqual(result.attempt.reason, AccessAttempt.Reason.CLIENT_BLOCKED)

    def test_valid_membership_used_exceptionally_is_marked_as_exceptional(self):
        self.policy.allow_exceptional_entries = True
        self.policy.save()
        result = self.create_entry(
            exceptional=True,
            exceptional_reason="Contrôle manuel",
        )
        self.assertEqual(
            result.attempt.reason,
            AccessAttempt.Reason.EXCEPTIONAL_ACCESS,
        )
        self.assertTrue(result.attempt.is_exceptional)

    def test_exceptional_entry_does_not_change_subscription(self):
        original_status = self.subscription.status
        self.subscription.end_date = timezone.localdate() - timedelta(days=1)
        self.subscription.save(update_fields=["end_date"])
        self.policy.allow_exceptional_entries = True
        self.policy.save()
        self.create_entry(
            exceptional=True,
            exceptional_reason="Renouvellement",
        )
        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.status, original_status)
        self.assertEqual(
            self.subscription.end_date,
            timezone.localdate() - timedelta(days=1),
        )

    def test_normal_exit_completes_presence_and_records_event(self):
        attendance = self.create_attendance()
        exited = register_exit(
            establishment_id=self.establishment.pk,
            client_id=self.client_record.pk,
            actor=self.owner,
        )
        self.assertEqual(exited.pk, attendance.pk)
        self.assertEqual(exited.status, Attendance.Status.COMPLETED)
        self.assertTrue(
            AttendanceEvent.objects.filter(
                attendance=attendance,
                event_type=AttendanceEvent.Type.EXIT_REGISTERED,
            ).exists()
        )

    def test_exit_without_open_presence_is_rejected(self):
        with self.assertRaises(ValidationError):
            register_exit(
                establishment_id=self.establishment.pk,
                client_id=self.client_record.pk,
                actor=self.owner,
            )

    def test_double_exit_is_rejected_without_new_event(self):
        attendance = self.create_attendance()
        register_exit(
            establishment_id=self.establishment.pk,
            client_id=self.client_record.pk,
            actor=self.owner,
        )
        with self.assertRaises(ValidationError):
            register_exit(
                establishment_id=self.establishment.pk,
                client_id=self.client_record.pk,
                actor=self.owner,
            )
        self.assertEqual(attendance.events.count(), 1)

    def test_exit_from_unassigned_establishment_is_rejected(self):
        other = self.make_establishment("ANNEXE")
        self.create_attendance()
        with self.assertRaises(ValidationError):
            register_exit(
                establishment_id=other.pk,
                client_id=self.client_record.pk,
                actor=self.owner,
            )

    def test_exit_rejects_an_unauthorized_agent(self):
        self.create_attendance()
        receptionist = self.create_staff()
        with self.assertRaises(ValidationError):
            register_exit(
                establishment_id=self.establishment.pk,
                client_id=self.client_record.pk,
                actor=User.objects.create_user(
                    email="outsider@gympilote.test",
                    password=None,
                ),
            )
        self.assertIsNotNone(receptionist)

    def test_exit_rejects_naive_datetime(self):
        self.create_attendance()
        with self.assertRaises(ValidationError):
            register_exit(
                establishment_id=self.establishment.pk,
                client_id=self.client_record.pk,
                actor=self.owner,
                moment=datetime(2026, 1, 1, 10, 0),
            )

    def test_exit_before_entry_is_rejected(self):
        entry_time = timezone.now()
        self.create_attendance(checked_in_at=entry_time)
        with self.assertRaises(ValidationError):
            register_exit(
                establishment_id=self.establishment.pk,
                client_id=self.client_record.pk,
                actor=self.owner,
                moment=entry_time - timedelta(minutes=1),
            )

    def test_correction_closes_open_presence_with_audit(self):
        attendance = self.create_attendance()
        exit_at = timezone.now()
        corrected = correct_attendance(
            attendance_id=attendance.pk,
            corrected_exit_at=exit_at,
            reason="Sortie oubliée",
            actor=self.owner,
        )
        self.assertEqual(corrected.status, Attendance.Status.COMPLETED)
        event = attendance.events.get(
            event_type=AttendanceEvent.Type.ATTENDANCE_CORRECTED
        )
        self.assertEqual(event.reason, "Sortie oubliée")
        self.assertIsNone(event.old_values["checked_out_at"])

    def test_correction_requires_reason(self):
        attendance = self.create_attendance()
        with self.assertRaises(ValidationError):
            correct_attendance(
                attendance_id=attendance.pk,
                corrected_exit_at=timezone.now(),
                reason=" ",
                actor=self.owner,
            )

    def test_correction_rejects_future_exit(self):
        attendance = self.create_attendance()
        with self.assertRaises(ValidationError):
            correct_attendance(
                attendance_id=attendance.pk,
                corrected_exit_at=timezone.now() + timedelta(days=1),
                reason="Correction",
                actor=self.owner,
            )

    def test_correction_rejects_exit_before_entry(self):
        attendance = self.create_attendance()
        with self.assertRaises(ValidationError):
            correct_attendance(
                attendance_id=attendance.pk,
                corrected_exit_at=attendance.checked_in_at - timedelta(seconds=1),
                reason="Correction",
                actor=self.owner,
            )

    def test_correction_rejects_cancelled_presence(self):
        attendance = self.create_attendance(status=Attendance.Status.CANCELLED)
        with self.assertRaises(ValidationError):
            correct_attendance(
                attendance_id=attendance.pk,
                corrected_exit_at=timezone.now(),
                reason="Correction",
                actor=self.owner,
            )

    def test_correction_requires_specific_permission(self):
        attendance = self.create_attendance()
        coach = self.create_staff("coach")
        with self.assertRaises(ValidationError):
            correct_attendance(
                attendance_id=attendance.pk,
                corrected_exit_at=timezone.now(),
                reason="Correction",
                actor=coach,
            )

    def test_cancellation_requires_reason_and_keeps_history(self):
        attendance = self.create_attendance()
        with self.assertRaises(ValidationError):
            cancel_attendance(
                attendance_id=attendance.pk,
                reason=" ",
                actor=self.owner,
            )
        cancelled = cancel_attendance(
            attendance_id=attendance.pk,
            reason="Entrée erronée",
            actor=self.owner,
        )
        self.assertEqual(cancelled.status, Attendance.Status.CANCELLED)
        self.assertTrue(attendance.events.filter(
            event_type=AttendanceEvent.Type.ENTRY_CANCELLED
        ).exists())

    def test_attendance_cannot_be_physically_deleted(self):
        attendance = self.create_attendance()
        with self.assertRaises(ValidationError):
            attendance.delete()
        self.assertTrue(Attendance.objects.filter(pk=attendance.pk).exists())

    def test_attendance_queryset_cannot_be_physically_deleted(self):
        attendance = self.create_attendance()
        with self.assertRaises(ValidationError):
            Attendance.objects.filter(pk=attendance.pk).delete()
        self.assertTrue(Attendance.objects.filter(pk=attendance.pk).exists())

    def test_access_attempt_cannot_be_physically_deleted(self):
        attempt = self.create_entry().attempt
        with self.assertRaises(ValidationError):
            attempt.delete()
        self.assertTrue(AccessAttempt.objects.filter(pk=attempt.pk).exists())

    def test_access_attempt_queryset_cannot_be_physically_deleted(self):
        attempt = self.create_entry().attempt
        with self.assertRaises(ValidationError):
            AccessAttempt.objects.filter(pk=attempt.pk).delete()
        self.assertTrue(AccessAttempt.objects.filter(pk=attempt.pk).exists())

    def test_attendance_event_is_immutable(self):
        event = self.create_entry().attendance.events.first()
        event.reason = "Modification"
        with self.assertRaises(ValidationError):
            event.save()

    def test_model_rejects_cross_organization_establishment(self):
        other_owner = User.objects.create_user(
            email="other-org-owner@gympilote.test",
            password=None,
        )
        other_org = Organization.objects.create(
            owner=other_owner,
            name="Organisation étrangère",
        )
        other_establishment = self.make_establishment("EXTERNE", other_org)
        with self.assertRaises(ValidationError):
            Attendance(
                organization=self.organization,
                establishment=other_establishment,
                client=self.client_record,
            ).save()

    def test_check_access_logs_allowed_attempt_without_creating_presence(self):
        attempt = check_access(
            establishment_id=self.establishment.pk,
            client_id=self.client_record.pk,
            actor=self.owner,
        )
        self.assertEqual(attempt.result, AccessAttempt.Result.ALLOWED)
        self.assertFalse(Attendance.objects.exists())

    def test_check_access_logs_unknown_member(self):
        attempt = check_access(
            establishment_id=self.establishment.pk,
            client_id="not-a-uuid",
            actor=self.owner,
        )
        self.assertEqual(attempt.reason, AccessAttempt.Reason.CLIENT_NOT_FOUND)
        self.assertIsNone(attempt.client_id)

    def test_check_access_requires_permission(self):
        receptionist = self.create_staff()
        with self.assertRaises(ValidationError):
            check_access(
                establishment_id=self.establishment.pk,
                client_id=self.client_record.pk,
                actor=User.objects.create_user(
                    email="no-permission@gympilote.test",
                    password=None,
                ),
            )
        self.assertIsNotNone(receptionist)


class AttendanceReportingTests(AttendanceFixtureMixin, TestCase):
    def test_dashboard_counts_visits(self):
        self.create_attendance()
        self.assertEqual(
            attendance_dashboard(Establishment.objects.filter(pk=self.establishment.pk))[
                "entries_today"
            ],
            1,
        )

    def test_dashboard_counts_unique_members_separately_from_visits(self):
        other_client = Client.objects.create(
            organization=self.organization,
            first_name="Kossi",
            last_name="Mensah",
            phone="+229 09112233",
        )
        ClientEstablishment.objects.create(
            client=other_client,
            establishment=self.establishment,
        )
        local_now = datetime.combine(
            timezone.localdate(),
            time(12, 0),
            tzinfo=ZoneInfo("Africa/Porto-Novo"),
        )
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=local_now,
            checked_out_at=local_now + timedelta(minutes=5),
        )
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=local_now + timedelta(minutes=10),
            checked_out_at=local_now + timedelta(minutes=15),
        )
        Attendance.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            client=other_client,
            checked_in_at=local_now + timedelta(minutes=20),
        )
        dashboard = attendance_dashboard(
            Establishment.objects.filter(pk=self.establishment.pk),
            moment=local_now + timedelta(minutes=25),
        )
        self.assertEqual(dashboard["visits_today"], 3)
        self.assertEqual(dashboard["unique_members_today"], 2)

    def test_dashboard_counts_current_presence(self):
        self.create_attendance()
        dashboard = attendance_dashboard(
            Establishment.objects.filter(pk=self.establishment.pk)
        )
        self.assertEqual(dashboard["currently_present"], 1)

    def test_report_counts_distinct_members_and_visits(self):
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=timezone.now() - timedelta(minutes=30),
            checked_out_at=timezone.now(),
        )
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=timezone.now() - timedelta(hours=2),
            checked_out_at=timezone.now(),
        )
        report = attendance_report(
            Establishment.objects.filter(pk=self.establishment.pk),
            start_date=timezone.localdate() - timedelta(days=1),
            end_date=timezone.localdate() + timedelta(days=1),
        )
        self.assertEqual(report["visits"], 2)
        self.assertEqual(report["unique_members"], 1)

    def test_average_duration_ignores_open_presence(self):
        now = timezone.now()
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=now - timedelta(hours=2),
            checked_out_at=now - timedelta(hours=1),
        )
        self.create_attendance(checked_in_at=now - timedelta(hours=10))
        report = attendance_report(
            Establishment.objects.filter(pk=self.establishment.pk),
            start_date=timezone.localdate() - timedelta(days=1),
            end_date=timezone.localdate() + timedelta(days=1),
        )
        self.assertAlmostEqual(report["average_visit_seconds"], 3600, delta=1)

    def test_report_separates_establishments(self):
        second = self.make_establishment("ANNEXE")
        second_client = Client.objects.create(
            organization=self.organization,
            first_name="Mina",
            last_name="Doe",
            phone="+229 08887766",
        )
        ClientEstablishment.objects.create(
            client=second_client,
            establishment=second,
        )
        self.create_attendance()
        Attendance.objects.create(
            organization=self.organization,
            establishment=second,
            client=second_client,
        )
        report = attendance_report(
            Establishment.objects.filter(pk__in=[self.establishment.pk, second.pk])
        )
        self.assertEqual(len(report["by_establishment"]), 2)

    def test_previous_period_comparison_uses_the_same_member_filter(self):
        other_client = Client.objects.create(
            organization=self.organization,
            first_name="Mina",
            last_name="Doe",
            phone="+229 09998877",
        )
        ClientEstablishment.objects.create(
            client=other_client,
            establishment=self.establishment,
        )
        zone = ZoneInfo("Africa/Porto-Novo")
        today = timezone.localdate()
        current_day = datetime.combine(today, time(12, 0), tzinfo=zone)
        previous_day = current_day - timedelta(days=1)
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=current_day,
            checked_out_at=current_day + timedelta(minutes=5),
        )
        self.create_attendance(
            status=Attendance.Status.COMPLETED,
            checked_in_at=previous_day,
            checked_out_at=previous_day + timedelta(minutes=5),
        )
        Attendance.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            client=other_client,
            checked_in_at=previous_day,
        )
        report = attendance_report(
            Establishment.objects.filter(pk=self.establishment.pk),
            start_date=today,
            end_date=today,
            client_id=self.client_record.pk,
        )
        self.assertEqual(report["visits"], 1)
        self.assertEqual(report["previous_period"]["visits"], 1)
        self.assertEqual(report["previous_period"]["unique_members"], 1)

    def test_peak_hours_use_establishment_local_time(self):
        self.create_attendance()
        peaks = peak_hour_report(
            Establishment.objects.filter(pk=self.establishment.pk),
            start_date=timezone.localdate() - timedelta(days=1),
            end_date=timezone.localdate() + timedelta(days=1),
        )
        self.assertEqual(sum(item["visits"] for item in peaks), 1)

    def test_long_open_presence_is_reported_as_anomaly(self):
        self.policy.max_presence_minutes = 5
        self.policy.save()
        self.create_attendance(checked_in_at=timezone.now() - timedelta(minutes=6))
        anomalies = attendance_anomalies(
            Establishment.objects.filter(pk=self.establishment.pk)
        )
        self.assertEqual(len(anomalies), 1)
        self.assertEqual(anomalies[0]["reason"], "EXIT_NOT_RECORDED")

    def test_open_presence_below_anomaly_threshold_is_not_reported(self):
        self.policy.max_presence_minutes = 5
        self.policy.save()
        self.create_attendance(checked_in_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(
            attendance_anomalies(
                Establishment.objects.filter(pk=self.establishment.pk)
            ),
            [],
        )

    def test_anomaly_detection_respects_disabled_exit_requirement(self):
        self.policy.max_presence_minutes = 5
        self.policy.require_exit_recording = False
        self.policy.save()
        self.create_attendance(checked_in_at=timezone.now() - timedelta(minutes=6))
        anomaly = attendance_anomalies(
            Establishment.objects.filter(pk=self.establishment.pk)
        )[0]
        self.assertEqual(
            anomaly["reason"],
            "PRESENCE_EXCEEDS_EXPECTED_DURATION",
        )

    def test_access_denials_are_counted(self):
        self.client_record.status = Client.Status.BLOCKED
        self.client_record.save(update_fields=["status"])
        self.create_entry()
        dashboard = attendance_dashboard(
            Establishment.objects.filter(pk=self.establishment.pk)
        )
        self.assertEqual(dashboard["denied_access_today"], 1)


class AttendanceAPITests(AttendanceFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.owner)

    def test_entry_endpoint_creates_presence(self):
        response = self.client.post(
            "/api/attendance/entry/",
            {
                "establishment_id": str(self.establishment.pk),
                "client_id": str(self.client_record.pk),
                "idempotency_key": "api-entry-1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(response.data["allowed"])

    def test_entry_endpoint_replays_same_idempotency_key(self):
        payload = {
            "establishment_id": str(self.establishment.pk),
            "client_id": str(self.client_record.pk),
            "idempotency_key": "api-entry-repeat",
        }
        first = self.client.post("/api/attendance/entry/", payload, format="json")
        second = self.client.post("/api/attendance/entry/", payload, format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertTrue(second.data["idempotent_replay"])

    def test_entry_endpoint_requires_idempotency_key(self):
        response = self.client.post(
            "/api/attendance/entry/",
            {
                "establishment_id": str(self.establishment.pk),
                "client_id": str(self.client_record.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_denied_entry_endpoint_returns_reason(self):
        self.client_record.status = Client.Status.BLOCKED
        self.client_record.save(update_fields=["status"])
        response = self.client.post(
            "/api/attendance/entry/",
            {
                "establishment_id": str(self.establishment.pk),
                "client_id": str(self.client_record.pk),
                "idempotency_key": "api-entry-denied",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["reason"], AccessAttempt.Reason.CLIENT_BLOCKED)

    def test_entry_endpoint_hides_unassigned_establishment(self):
        other_owner = User.objects.create_user(
            email="other-api-owner@gympilote.test",
            password=None,
        )
        other_org = Organization.objects.create(
            owner=other_owner,
            name="Autre organisation",
        )
        other = self.make_establishment("OTHER", other_org)
        response = self.client.post(
            "/api/attendance/entry/",
            {
                "establishment_id": str(other.pk),
                "client_id": str(self.client_record.pk),
                "idempotency_key": "api-entry-outside",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_exit_endpoint_closes_open_presence(self):
        self.create_attendance()
        response = self.client.post(
            "/api/attendance/exit/",
            {
                "establishment_id": str(self.establishment.pk),
                "client_id": str(self.client_record.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["status"], Attendance.Status.COMPLETED)

    def test_check_access_endpoint_does_not_create_presence(self):
        response = self.client.post(
            "/api/attendance/check-access/",
            {
                "establishment_id": str(self.establishment.pk),
                "client_id": str(self.client_record.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["allowed"])
        self.assertFalse(Attendance.objects.exists())

    def test_currently_present_endpoint_is_establishment_scoped(self):
        self.create_attendance()
        response = self.client.get(
            "/api/attendance/currently-present/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_member_history_endpoint_returns_accessible_history(self):
        self.create_attendance()
        response = self.client.get(
            f"/api/attendance/member-history/{self.client_record.pk}/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_access_attempt_endpoint_lists_only_authorized_establishments(self):
        self.create_entry()
        response = self.client.get("/api/attendance/access-attempts/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_denied_access_attempt_endpoint_filters_denials(self):
        self.client_record.status = Client.Status.BLOCKED
        self.client_record.save(update_fields=["status"])
        self.create_entry()
        response = self.client.get(
            "/api/attendance/access-attempts/denied/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_anomalies_endpoint_lists_long_presence(self):
        self.policy.max_presence_minutes = 1
        self.policy.save()
        self.create_attendance(checked_in_at=timezone.now() - timedelta(minutes=2))
        response = self.client.get("/api/attendance/anomalies/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_correction_endpoint_requires_reason(self):
        attendance = self.create_attendance()
        response = self.client.post(
            f"/api/attendance/{attendance.pk}/correct/",
            {"checked_out_at": timezone.now().isoformat(), "reason": " "},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_policy_get_returns_defaults(self):
        response = self.client.get(
            "/api/attendance/policy/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["max_presence_minutes"], 720)

    def test_policy_patch_updates_access_configuration(self):
        response = self.client.patch(
            "/api/attendance/policy/",
            {
                "establishment_id": str(self.establishment.pk),
                "allow_exceptional_entries": True,
                "minimum_minutes_between_entries": 15,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data["allow_exceptional_entries"])
        self.assertEqual(response.data["minimum_minutes_between_entries"], 15)

    def test_policy_patch_validates_opening_hours(self):
        response = self.client.patch(
            "/api/attendance/policy/",
            {
                "establishment_id": str(self.establishment.pk),
                "enforce_opening_hours": True,
                "opening_time": "08:00:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_member_search_returns_only_minimal_profile_and_access_state(self):
        response = self.client.get(
            "/api/attendance/member-search/",
            {
                "establishment_id": str(self.establishment.pk),
                "q": "Awa",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertNotIn("phone", response.data[0])
        self.assertIn("access_allowed", response.data[0])

    def test_dashboard_endpoint_returns_attendance_counts(self):
        self.create_attendance()
        response = self.client.get(
            "/api/attendance/dashboard/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["currently_present"], 1)

    def test_report_endpoint_applies_period_filter(self):
        self.create_attendance(checked_in_at=timezone.now() - timedelta(days=10))
        response = self.client.get(
            "/api/attendance/reports/",
            {
                "start_date": (timezone.localdate() - timedelta(days=2)).isoformat(),
                "end_date": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["visits"], 0)

    def test_peak_hours_endpoint_returns_aggregate(self):
        self.create_attendance()
        response = self.client.get(
            "/api/attendance/peak-hours/",
            {
                "start_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
                "end_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(sum(row["visits"] for row in response.data), 1)

    def test_staff_without_attendance_permission_cannot_list_records(self):
        coach = self.create_staff("coach")
        self.client.force_authenticate(user=coach)
        response = self.client.get("/api/attendance/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)

    def test_staff_without_exception_permission_cannot_use_exception_route(self):
        self.policy.allow_exceptional_entries = True
        self.policy.save()
        receptionist = self.create_staff()
        self.client.force_authenticate(user=receptionist)
        response = self.client.post(
            "/api/attendance/exceptional-entry/",
            {
                "establishment_id": str(self.establishment.pk),
                "client_id": str(self.client_record.pk),
                "idempotency_key": "exception-not-authorized",
                "exceptional_reason": "Exception",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class AttendanceConstraintTests(AttendanceFixtureMixin, TestCase):
    def test_database_constraint_prevents_two_open_visits_for_one_member(self):
        self.create_attendance()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Attendance.objects.bulk_create(
                    [
                        Attendance(
                            organization=self.organization,
                            establishment=self.establishment,
                            client=self.client_record,
                            subscription=self.subscription,
                        )
                    ]
                )
