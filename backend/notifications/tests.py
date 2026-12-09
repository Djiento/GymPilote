from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch

from accounts.roles import ensure_role_groups
from organizations.models import Organization

from .models import ExternalProvider, MessageTemplate, Notification, NotificationDelivery
from .services import create_internal_notification, process_notification_delivery


User = get_user_model()


class NotificationsPhase8Tests(TestCase):
    def setUp(self):
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(email="notification-owner@gympilote.test", password="SecurePassword123!")
        self.other = User.objects.create_user(email="notification-other@gympilote.test", password="SecurePassword123!")
        self.organization = Organization.objects.create(owner=self.owner, name="Notifications")

    def test_internal_notification_is_isolated_and_deduplicated(self):
        first = create_internal_notification(
            organization=self.organization,
            recipient=self.owner,
            title="Stock faible",
            message="Réapprovisionner",
            category="STOCK",
            deduplication_key="stock-alert-1",
        )
        replay = create_internal_notification(
            organization=self.organization,
            recipient=self.owner,
            title="Stock faible",
            message="Réapprovisionner",
            category="STOCK",
            deduplication_key="stock-alert-1",
        )
        self.assertEqual(first.pk, replay.pk)
        self.assertFalse(first.is_read)
        self.assertNotIn(self.other.pk, Notification.objects.filter(recipient=self.owner).values_list("recipient_id", flat=True))

    @patch("notifications.services._send_twilio_sms", return_value="SM-test")
    def test_external_sms_delivery_uses_mock_and_records_provider_reference(self, send_sms):
        provider = ExternalProvider.objects.create(
            organization=self.organization,
            name="SMS simulé",
            channel=ExternalProvider.Channel.SMS,
            adapter="twilio_sms",
        )
        template = MessageTemplate.objects.create(
            organization=self.organization,
            channel=ExternalProvider.Channel.SMS,
            code="subscription_reminder",
            body="Rappel",
        )
        delivery = NotificationDelivery.objects.create(
            organization=self.organization,
            recipient=self.owner,
            provider=provider,
            template=template,
            channel=ExternalProvider.Channel.SMS,
            destination="+22900000000",
        )
        result = process_notification_delivery(delivery.pk)
        self.assertEqual(result.status, NotificationDelivery.Status.SENT)
        self.assertEqual(result.provider_reference, "SM-test")
        send_sms.assert_called_once()
        self.assertEqual(process_notification_delivery(delivery.pk).status, NotificationDelivery.Status.SENT)
        send_sms.assert_called_once()

    def test_periodic_worker_command_processes_due_local_delivery(self):
        provider = ExternalProvider.objects.create(
            organization=self.organization,
            name="Local",
            channel=ExternalProvider.Channel.SMS,
            adapter="simulation",
        )
        template = MessageTemplate.objects.create(
            organization=self.organization,
            channel=ExternalProvider.Channel.SMS,
            code="local_template",
            body="Notification locale",
        )
        delivery = NotificationDelivery.objects.create(
            organization=self.organization,
            recipient=self.owner,
            provider=provider,
            template=template,
            channel=ExternalProvider.Channel.SMS,
            destination="+22900000000",
        )
        call_command("process_notifications", batch_size=20, lease_seconds=120)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)

    @patch("notifications.services._send_whatsapp_cloud", side_effect=RuntimeError("hors ligne"))
    def test_external_failure_is_queued_for_retry_without_raising(self, send_whatsapp):
        provider = ExternalProvider.objects.create(
            organization=self.organization,
            name="WhatsApp simulé",
            channel=ExternalProvider.Channel.WHATSAPP,
            adapter="whatsapp_cloud",
        )
        template = MessageTemplate.objects.create(
            organization=self.organization,
            channel=ExternalProvider.Channel.WHATSAPP,
            code="approved_template",
            body="Modèle approuvé",
        )
        delivery = NotificationDelivery.objects.create(
            organization=self.organization,
            recipient=self.owner,
            provider=provider,
            template=template,
            channel=ExternalProvider.Channel.WHATSAPP,
            destination="+22900000000",
        )
        result = process_notification_delivery(delivery.pk)
        self.assertEqual(result.status, NotificationDelivery.Status.FAILED)
        self.assertEqual(result.attempts, 1)
        self.assertIsNotNone(result.next_attempt_at)
        send_whatsapp.assert_called_once()
