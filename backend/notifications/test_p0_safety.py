from datetime import timedelta
import threading

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import close_old_connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from unittest.mock import patch

from accounts.roles import ensure_role_groups
from clients.models import Client, ClientEstablishment
from establishments.models import Establishment, EstablishmentMembership
from notifications.automation import _delivery_key, enqueue_event, schedule_due_automations
from notifications.models import (
    EstablishmentNotificationSettings,
    ExternalProvider,
    MessageTemplate,
    NotificationAutomationRule,
    NotificationDelivery,
    NotificationEventType,
    NotificationMessageKind,
)
from notifications.services import process_notification_delivery
from organizations.models import Organization
from training.models import CoachProfile, SessionRegistration, TrainingSession
from training.services.sessions import (
    cancel_training_session,
    register_session_member,
    unregister_session_member,
    update_training_session,
)


User = get_user_model()


class NotificationSafetyFixtureMixin:
    def setUp(self):
        super().setUp()
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(
            email=f"safety-owner-{User.objects.count()}@gympilote.test"
        )
        self.manager = User.objects.create_user(
            email=f"safety-manager-{User.objects.count()}@gympilote.test"
        )
        self.member_user = User.objects.create_user(
            email=f"safety-member-{User.objects.count()}@gympilote.test"
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation sécurité notifications",
        )
        self.establishment = self.make_establishment("Salle A", "SAFETY-A")
        self.other_establishment = self.make_establishment("Salle B", "SAFETY-B")
        self.other_owner = User.objects.create_user(
            email=f"safety-other-owner-{User.objects.count()}@gympilote.test"
        )
        self.other_organization = Organization.objects.create(
            owner=self.other_owner,
            name="Autre organisation",
        )
        self.foreign_establishment = Establishment.objects.create(
            organization=self.other_organization,
            name="Salle étrangère",
            code="SAFETY-FOREIGN",
        )
        manager_role = Group.objects.get(name="manager")
        EstablishmentMembership.objects.create(
            user=self.manager,
            establishment=self.establishment,
            role=manager_role,
        )
        EstablishmentMembership.objects.create(
            user=self.member_user,
            establishment=self.establishment,
            role=Group.objects.get(name="client"),
        )
        self.client_record = Client.objects.create(
            organization=self.organization,
            user=self.member_user,
            first_name="Awa",
            last_name="Mensah",
            phone="+22961000000",
            email="awa@example.test",
        )
        ClientEstablishment.objects.create(
            client=self.client_record,
            establishment=self.establishment,
        )
        self.coach = CoachProfile.objects.create(
            organization=self.organization,
            user=self.owner,
        )
        self.provider = ExternalProvider.objects.create(
            organization=self.organization,
            name="SMTP de test",
            channel=ExternalProvider.Channel.EMAIL,
            adapter="smtp",
            configuration={
                "host": "smtp.example.test",
                "from_email": "noreply@example.test",
            },
        )
        self.template = MessageTemplate.objects.create(
            organization=self.organization,
            channel=ExternalProvider.Channel.EMAIL,
            code=f"booking-reminder-{self.organization.pk.hex[:8]}",
            event_type=NotificationEventType.BOOKING_REMINDER,
            subject_fr="Rappel de séance",
            body_fr="Votre séance approche.",
            subject_en="Session reminder",
            body_en="Your session is coming up.",
        )
        self.settings = EstablishmentNotificationSettings.objects.create(
            establishment=self.establishment,
            is_enabled=True,
        )
        self.rule = NotificationAutomationRule.objects.create(
            establishment=self.establishment,
            event_type=NotificationEventType.BOOKING_REMINDER,
            channel=ExternalProvider.Channel.EMAIL,
            template=self.template,
            lead_minutes=60,
        )

    def make_establishment(self, name, code):
        return Establishment.objects.create(
            organization=self.organization,
            name=name,
            code=code,
        )

    def make_delivery(
        self,
        *,
        establishment=None,
        organization=None,
        client=None,
        event_type=NotificationEventType.PAYMENT_CONFIRMED,
        status_value=NotificationDelivery.Status.PENDING,
        registration=None,
        **overrides,
    ):
        organization = organization or (
            establishment.organization if establishment else self.organization
        )
        provider = self.provider
        template = self.template
        if organization != self.organization:
            provider = ExternalProvider.objects.create(
                organization=organization,
                name=f"SMTP {organization.pk}",
                channel=ExternalProvider.Channel.EMAIL,
                adapter="smtp",
            )
            template = MessageTemplate.objects.create(
                organization=organization,
                channel=ExternalProvider.Channel.EMAIL,
                code=f"foreign-{organization.pk.hex[:8]}",
                event_type=event_type,
                body="Message",
            )
        values = {
            "organization": organization,
            "establishment": establishment,
            "client": client,
            "recipient": client.user if client else None,
            "provider": provider,
            "template": template,
            "channel": ExternalProvider.Channel.EMAIL,
            "event_type": event_type,
            "message_kind": NotificationMessageKind.REMINDER,
            "destination": client.email if client else "unknown@example.test",
            "payload": {"subject": "Rappel", "body": "Votre séance approche."},
            "status": status_value,
        }
        if registration:
            values.update(
                booking_registration=registration,
                booking_registered_at=registration.registered_at,
                booking_session_starts_at=registration.session.starts_at,
            )
        values.update(overrides)
        return NotificationDelivery.objects.create(**values)

    def make_session(self, *, starts_at=None):
        starts_at = starts_at or timezone.now() + timedelta(minutes=30)
        return TrainingSession.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            coach=self.coach,
            kind=TrainingSession.Kind.GROUP,
            title="Séance de test",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=1),
            capacity=10,
            override_availability=True,
            availability_override_reason="Test contrôlé",
        )

    def make_registration(self, *, session=None):
        return SessionRegistration.objects.create(
            session=session or self.make_session(),
            client=self.client_record,
            status=SessionRegistration.Status.BOOKED,
        )

    def make_reminder_delivery(self, registration, **overrides):
        return self.make_delivery(
            establishment=registration.session.establishment,
            client=registration.client,
            event_type=NotificationEventType.BOOKING_REMINDER,
            registration=registration,
            **overrides,
        )


class NotificationDeliveryScopeAndQuarantineTests(
    NotificationSafetyFixtureMixin,
    APITestCase,
):
    def test_delivery_list_is_scoped_to_establishment_and_organization_owner(self):
        scoped = self.make_delivery(establishment=self.establishment)
        other_site = self.make_delivery(establishment=self.other_establishment)
        legacy = self.make_delivery(establishment=None)
        foreign = self.make_delivery(
            establishment=self.foreign_establishment,
            organization=self.other_organization,
        )
        self.client.force_authenticate(user=self.manager)

        response = self.client.get("/api/notifications/deliveries/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_ids = {row["id"] for row in response.data["results"]}
        self.assertEqual(returned_ids, {str(scoped.pk)})
        self.assertNotIn(str(other_site.pk), returned_ids)
        self.assertNotIn(str(legacy.pk), returned_ids)
        self.assertNotIn(str(foreign.pk), returned_ids)

        self.client.force_authenticate(user=self.owner)
        owner_response = self.client.get(
            f"/api/notifications/deliveries/?establishment_id={self.establishment.pk}"
        )
        owner_ids = {row["id"] for row in owner_response.data["results"]}
        self.assertIn(str(legacy.pk), owner_ids)
        self.assertNotIn(str(foreign.pk), owner_ids)

    @patch("notifications.services._send_smtp_email")
    def test_legacy_delivery_is_quarantined_and_never_sent(self, send_email):
        next_attempt = timezone.now() + timedelta(minutes=10)
        delivery = self.make_delivery(
            establishment=None,
            client=None,
            event_type="",
            status_value=NotificationDelivery.Status.FAILED,
            attempts=1,
            next_attempt_at=next_attempt,
        )

        result = process_notification_delivery(delivery.pk)

        self.assertEqual(result.status, NotificationDelivery.Status.FAILED)
        self.assertIsNotNone(result.quarantined_at)
        self.assertIn("Établissement", result.quarantine_reason)
        self.assertEqual(result.next_attempt_at, next_attempt)
        send_email.assert_not_called()

    @patch("notifications.services._send_smtp_email")
    def test_delivery_without_client_is_quarantined_and_never_sent(self, send_email):
        delivery = self.make_delivery(
            establishment=self.establishment,
            client=None,
            event_type=NotificationEventType.PAYMENT_CONFIRMED,
        )

        result = process_notification_delivery(delivery.pk)

        self.assertIsNotNone(result.quarantined_at)
        self.assertIn("Client", result.quarantine_reason)
        send_email.assert_not_called()

    def test_legacy_retry_is_quarantined_for_owner_and_denied_to_site_manager(self):
        delivery = self.make_delivery(
            establishment=None,
            client=None,
            event_type="",
            status_value=NotificationDelivery.Status.FAILED,
            attempts=1,
        )
        self.client.force_authenticate(user=self.manager)
        denied = self.client.post(
            f"/api/notifications/deliveries/{delivery.pk}/retry/",
            {},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(user=self.owner)
        quarantined = self.client.post(
            f"/api/notifications/deliveries/{delivery.pk}/retry/",
            {},
            format="json",
        )
        self.assertEqual(quarantined.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(quarantined.data["quarantined_at"])
        self.assertIn("Établissement", quarantined.data["quarantine_reason"])
        history = self.client.get(
            f"/api/notifications/deliveries/?establishment_id={self.establishment.pk}"
        )
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        self.assertTrue(
            any(
                row["quarantine_reason"]
                for row in history.data["results"]
                if row["id"] == str(delivery.pk)
            )
        )
        retry_again = self.client.post(
            f"/api/notifications/deliveries/{delivery.pk}/retry/",
            {},
            format="json",
        )
        self.assertEqual(retry_again.status_code, status.HTTP_400_BAD_REQUEST)

    def test_internal_notifications_require_same_establishment_membership(self):
        recipient_other_site = User.objects.create_user(
            email=f"other-site-{User.objects.count()}@gympilote.test"
        )
        EstablishmentMembership.objects.create(
            user=recipient_other_site,
            establishment=self.other_establishment,
            role=Group.objects.get(name="client"),
        )
        same_site_recipient = User.objects.create_user(
            email=f"same-site-{User.objects.count()}@gympilote.test"
        )
        EstablishmentMembership.objects.create(
            user=same_site_recipient,
            establishment=self.establishment,
            role=Group.objects.get(name="client"),
        )
        self.client.force_authenticate(user=self.manager)
        base_payload = {
            "establishment_id": str(self.establishment.pk),
            "title": "Information",
            "message": "Message de test",
        }
        cross_site = self.client.post(
            "/api/notifications/notifications/",
            {**base_payload, "recipient": str(recipient_other_site.pk)},
            format="json",
        )
        self.assertEqual(cross_site.status_code, status.HTTP_404_NOT_FOUND)
        same_site = self.client.post(
            "/api/notifications/notifications/",
            {**base_payload, "recipient": str(same_site_recipient.pk)},
            format="json",
        )
        self.assertEqual(same_site.status_code, status.HTTP_201_CREATED)
        foreign_site = self.client.post(
            "/api/notifications/notifications/",
            {
                **base_payload,
                "establishment_id": str(self.foreign_establishment.pk),
                "recipient": str(same_site_recipient.pk),
            },
            format="json",
        )
        self.assertEqual(foreign_site.status_code, status.HTTP_404_NOT_FOUND)


class BookingReminderSafetyTests(NotificationSafetyFixtureMixin, TransactionTestCase):
    def test_cancelled_session_cancels_pending_and_retryable_failed_reminders(self):
        registration = self.make_registration()
        pending = self.make_reminder_delivery(registration)
        failed = self.make_reminder_delivery(
            registration,
            status_value=NotificationDelivery.Status.FAILED,
            deduplication_key="failed-reminder-occurrence",
            attempts=1,
            next_attempt_at=timezone.now(),
        )

        cancel_training_session(
            session=registration.session,
            actor=self.owner,
            reason="Séance annulée",
        )

        pending.refresh_from_db()
        failed.refresh_from_db()
        self.assertEqual(pending.status, NotificationDelivery.Status.CANCELLED)
        self.assertEqual(failed.status, NotificationDelivery.Status.CANCELLED)
        self.assertIsNone(failed.next_attempt_at)

    def test_moving_session_cancels_old_reminder(self):
        registration = self.make_registration()
        delivery = self.make_reminder_delivery(registration)
        new_start = registration.session.starts_at + timedelta(days=1)

        update_training_session(
            session=registration.session,
            actor=self.owner,
            fields={
                "starts_at": new_start,
                "ends_at": new_start + timedelta(hours=1),
            },
        )

        delivery.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.CANCELLED)

    def test_unregistration_and_reregistration_create_distinct_reminder_occurrences(self):
        session = self.make_session(starts_at=timezone.now() + timedelta(minutes=20))
        registration = self.make_registration(session=session)
        now = timezone.now()
        self.assertEqual(schedule_due_automations(now=now), 1)
        old_delivery = NotificationDelivery.objects.get(
            event_type=NotificationEventType.BOOKING_REMINDER,
        )

        unregister_session_member(
            session_id=session.pk,
            client=self.client_record,
            actor=self.member_user,
        )
        registration.refresh_from_db()
        register_session_member(
            session_id=session.pk,
            client=self.client_record,
            actor=self.member_user,
        )
        registration.refresh_from_db()
        self.assertGreater(registration.registered_at, old_delivery.booking_registered_at)

        self.assertEqual(schedule_due_automations(now=now), 1)
        deliveries = list(
            NotificationDelivery.objects.filter(
                event_type=NotificationEventType.BOOKING_REMINDER,
            ).order_by("booking_registered_at")
        )
        self.assertEqual(len(deliveries), 2)
        self.assertNotEqual(
            deliveries[0].deduplication_key,
            deliveries[1].deduplication_key,
        )
        self.assertEqual(deliveries[0].status, NotificationDelivery.Status.CANCELLED)
        self.assertEqual(deliveries[1].booking_registration_id, registration.pk)

    def test_quarantined_idempotency_key_does_not_block_a_valid_requeue(self):
        registration = self.make_registration()
        event_key = (
            f"booking:{registration.pk}:reminder:"
            f"{registration.registered_at.isoformat()}:"
            f"{registration.session.starts_at.isoformat()}"
        )
        old_key = _delivery_key(
            NotificationEventType.BOOKING_REMINDER,
            event_key,
            ExternalProvider.Channel.EMAIL,
            0,
            60,
        )
        quarantined = self.make_reminder_delivery(
            registration,
            deduplication_key=old_key,
            quarantined_at=timezone.now(),
            quarantine_reason="Ancien contexte à vérifier.",
        )

        queued = enqueue_event(
            event_type=NotificationEventType.BOOKING_REMINDER,
            event_key=event_key,
            client=registration.client,
            establishment=self.establishment,
            message_kind=NotificationMessageKind.REMINDER,
            registration=registration,
            rule_id=self.rule.pk,
        )
        repeated = enqueue_event(
            event_type=NotificationEventType.BOOKING_REMINDER,
            event_key=event_key,
            client=registration.client,
            establishment=self.establishment,
            message_kind=NotificationMessageKind.REMINDER,
            registration=registration,
            rule_id=self.rule.pk,
        )

        self.assertEqual(queued, 1)
        self.assertEqual(repeated, 0)
        replacement = NotificationDelivery.objects.exclude(pk=quarantined.pk).get()
        self.assertNotEqual(replacement.deduplication_key, old_key)
        self.assertIsNone(replacement.quarantined_at)

    @patch("notifications.services._send_smtp_email")
    def test_worker_cancels_a_reminder_for_a_stale_registration(self, send_email):
        registration = self.make_registration()
        delivery = self.make_reminder_delivery(registration)
        registration.status = SessionRegistration.Status.CANCELLED
        registration.save(update_fields=["status"])

        result = process_notification_delivery(delivery.pk)

        self.assertEqual(result.status, NotificationDelivery.Status.CANCELLED)
        send_email.assert_not_called()

    @patch("notifications.services._send_smtp_email")
    def test_worker_cancels_a_reminder_for_an_old_session_time(self, send_email):
        registration = self.make_registration()
        delivery = self.make_reminder_delivery(registration)
        new_start = registration.session.starts_at + timedelta(days=1)
        TrainingSession.objects.filter(pk=registration.session_id).update(
            starts_at=new_start,
            ends_at=new_start + timedelta(hours=1),
        )

        result = process_notification_delivery(delivery.pk)

        self.assertEqual(result.status, NotificationDelivery.Status.CANCELLED)
        send_email.assert_not_called()


class BookingReminderLockingTests(NotificationSafetyFixtureMixin, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    @patch("notifications.services._send_smtp_email")
    def test_session_update_waits_until_claimed_reminder_finishes(
        self,
        send_email,
    ):
        registration = self.make_registration()
        delivery = self.make_reminder_delivery(registration)
        send_started = threading.Event()
        update_started = threading.Event()
        allow_send_to_finish = threading.Event()
        update_finished = threading.Event()
        thread_errors = []

        def blocking_send(*args, **kwargs):
            send_started.set()
            if not allow_send_to_finish.wait(timeout=10):
                raise TimeoutError("Test did not release the mocked provider.")
            return "SMTP-test-reference"

        def process_delivery():
            close_old_connections()
            try:
                process_notification_delivery(delivery.pk)
            except Exception as error:
                thread_errors.append(error)
            finally:
                close_old_connections()

        def move_session():
            close_old_connections()
            try:
                session = TrainingSession.objects.get(pk=registration.session_id)
                new_start = session.starts_at + timedelta(days=1)
                update_started.set()
                update_training_session(
                    session=session,
                    actor=self.owner,
                    fields={
                        "starts_at": new_start,
                        "ends_at": new_start + timedelta(hours=1),
                    },
                )
                update_finished.set()
            except Exception as error:
                thread_errors.append(error)
            finally:
                close_old_connections()

        send_email.side_effect = blocking_send
        worker = threading.Thread(target=process_delivery)
        updater = threading.Thread(target=move_session)
        worker.start()
        self.assertTrue(send_started.wait(timeout=5))
        updater.start()
        self.assertTrue(update_started.wait(timeout=5))
        self.assertFalse(update_finished.wait(timeout=0.2))
        allow_send_to_finish.set()
        worker.join(timeout=10)
        updater.join(timeout=10)

        self.assertFalse(worker.is_alive())
        self.assertFalse(updater.is_alive())
        self.assertEqual(thread_errors, [])
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.ACCEPTED)
