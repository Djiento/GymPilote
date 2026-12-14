from datetime import timedelta
import uuid
import os

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.roles import ensure_role_groups
from clients.models import Client, ClientEstablishment
from establishments.models import Establishment
from organizations.models import Organization

from .models import (
    ExternalProvider,
    MessageTemplate,
    Notification,
    NotificationDelivery,
    NotificationEventType,
    NotificationPreference,
)
from .communications import CommunicationProviderError, decrypt_credential, encrypt_credential
from .services import create_internal_notification, process_notification_delivery


User = get_user_model()


class NotificationsPhase8Tests(TestCase):
    def setUp(self):
        ensure_role_groups(update_existing=True)
        self.owner = User.objects.create_user(email="notification-owner@gympilote.test", password="SecurePassword123!")
        self.other = User.objects.create_user(email="notification-other@gympilote.test", password="SecurePassword123!")
        self.organization = Organization.objects.create(owner=self.owner, name="Notifications")
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle des notifications",
            code="NOTIFICATIONS",
        )
        self.client_record = Client.objects.create(
            organization=self.organization,
            first_name="Awa",
            last_name="Mensah",
            phone="+22961000000",
        )
        ClientEstablishment.objects.create(
            client=self.client_record,
            establishment=self.establishment,
        )

    def attach_delivery_context(self, delivery):
        delivery.establishment = self.establishment
        delivery.client = self.client_record
        delivery.recipient = None
        delivery.event_type = NotificationEventType.PAYMENT_CONFIRMED
        delivery.save(
            update_fields=[
                "establishment",
                "client",
                "recipient",
                "event_type",
                "updated_at",
            ]
        )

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
        self.attach_delivery_context(delivery)
        with patch("notifications.services.delivery_is_allowed", return_value=True):
            result = process_notification_delivery(delivery.pk)
        self.assertEqual(result.status, NotificationDelivery.Status.ACCEPTED)
        self.assertEqual(result.provider_reference, "SM-test")
        send_sms.assert_called_once()
        with patch("notifications.services.delivery_is_allowed", return_value=True):
            self.assertEqual(process_notification_delivery(delivery.pk).status, NotificationDelivery.Status.ACCEPTED)
        send_sms.assert_called_once()

    @patch("notifications.services.send_configured_message", return_value="")
    def test_email_outbox_uses_the_saved_smtp_provider(self, send_email):
        provider = ExternalProvider.objects.create(
            organization=self.organization,
            name="E-mail SMTP",
            channel=ExternalProvider.Channel.EMAIL,
            adapter="smtp",
            configuration={
                "host": "smtp.example.test",
                "port": 587,
                "security": "starttls",
                "from_email": "noreply@example.test",
            },
            encrypted_credentials=encrypt_credential("smtp-password"),
        )
        template = MessageTemplate.objects.create(
            organization=self.organization,
            channel=ExternalProvider.Channel.EMAIL,
            code="email-test",
            subject="Objet",
            body="Message",
        )
        delivery = NotificationDelivery.objects.create(
            organization=self.organization,
            recipient=self.owner,
            provider=provider,
            template=template,
            channel=ExternalProvider.Channel.EMAIL,
            destination="recipient@example.test",
        )
        self.attach_delivery_context(delivery)
        with patch("notifications.services.delivery_is_allowed", return_value=True):
            result = process_notification_delivery(delivery.pk)
        self.assertEqual(result.status, NotificationDelivery.Status.ACCEPTED)
        send_email.assert_called_once_with(
            provider,
            "recipient@example.test",
            subject="Objet",
            body="Message",
        )

    def test_periodic_worker_quarantines_legacy_delivery_without_context(self):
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
        self.assertEqual(delivery.status, NotificationDelivery.Status.PENDING)
        self.assertIsNotNone(delivery.quarantined_at)
        self.assertIn("Établissement", delivery.quarantine_reason)

    @patch("notifications.services._send_twilio_sms")
    def test_delivery_already_claimed_by_another_worker_is_not_sent(self, send_sms):
        provider = ExternalProvider.objects.create(
            organization=self.organization,
            name="SMS simulé",
            channel=ExternalProvider.Channel.SMS,
            adapter="twilio_sms",
        )
        template = MessageTemplate.objects.create(
            organization=self.organization,
            channel=ExternalProvider.Channel.SMS,
            code="claimed_delivery",
            body="Rappel",
        )
        delivery = NotificationDelivery.objects.create(
            organization=self.organization,
            recipient=self.owner,
            provider=provider,
            template=template,
            channel=ExternalProvider.Channel.SMS,
            destination="+22900000000",
            status=NotificationDelivery.Status.PROCESSING,
            lease_token=uuid.uuid4(),
        )

        result = process_notification_delivery(delivery.pk)

        self.assertEqual(result.status, NotificationDelivery.Status.PROCESSING)
        self.assertEqual(result.lease_token, delivery.lease_token)
        send_sms.assert_not_called()

    def test_worker_recovers_an_expired_lease_and_retries_when_due(self):
        provider = ExternalProvider.objects.create(
            organization=self.organization,
            name="Local",
            channel=ExternalProvider.Channel.SMS,
            adapter="simulation",
        )
        template = MessageTemplate.objects.create(
            organization=self.organization,
            channel=ExternalProvider.Channel.SMS,
            code="expired_lease_delivery",
            body="Notification locale",
        )
        delivery = NotificationDelivery.objects.create(
            organization=self.organization,
            recipient=self.owner,
            provider=provider,
            template=template,
            channel=ExternalProvider.Channel.SMS,
            destination="+22900000000",
            status=NotificationDelivery.Status.PROCESSING,
            attempts=1,
            lease_token=uuid.uuid4(),
        )
        self.attach_delivery_context(delivery)
        NotificationDelivery.objects.filter(pk=delivery.pk).update(
            updated_at=timezone.now() - timedelta(minutes=10)
        )

        with patch("notifications.services.delivery_is_allowed", return_value=True):
            call_command("process_notifications", batch_size=20, lease_seconds=120)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)
        self.assertIsNotNone(delivery.next_attempt_at)
        self.assertIsNone(delivery.lease_token)

        NotificationDelivery.objects.filter(pk=delivery.pk).update(
            next_attempt_at=timezone.now() - timedelta(seconds=1)
        )
        with patch("notifications.services.delivery_is_allowed", return_value=True):
            call_command("process_notifications", batch_size=20, lease_seconds=120)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.ACCEPTED)
        self.assertEqual(delivery.attempts, 2)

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
        self.attach_delivery_context(delivery)
        with patch("notifications.services.delivery_is_allowed", return_value=True):
            result = process_notification_delivery(delivery.pk)
        self.assertEqual(result.status, NotificationDelivery.Status.FAILED)
        self.assertEqual(result.attempts, 1)
        self.assertIsNotNone(result.next_attempt_at)
        send_whatsapp.assert_called_once()


class NotificationSettingsAPITests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="settings-owner@gympilote.test", password="SecurePassword123!")
        self.other = User.objects.create_user(email="settings-other@gympilote.test", password="SecurePassword123!")
        self.organization = Organization.objects.create(owner=self.owner, name="Configuration notifications")
        self.client.force_authenticate(user=self.owner)

    def test_notification_preferences_are_private_to_each_user(self):
        own = NotificationPreference.objects.create(user=self.owner, channel="SMS", enabled=False)
        foreign = NotificationPreference.objects.create(user=self.other, channel="WHATSAPP", enabled=True)
        response = self.client.get("/api/notifications/preferences/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(own.pk))
        self.assertNotEqual(response.data["results"][0]["id"], str(foreign.pk))

        update_response = self.client.patch(f"/api/notifications/preferences/{foreign.pk}/", {"enabled": False}, format="json")
        self.assertEqual(update_response.status_code, status.HTTP_404_NOT_FOUND)
        foreign.refresh_from_db()
        self.assertTrue(foreign.enabled)

    def test_provider_configuration_rejects_secrets_and_does_not_return_configuration(self):
        rejected = self.client.post(
            "/api/notifications/providers/",
            {"name": "SMS salle", "channel": "SMS", "adapter": "twilio_sms", "configuration": {"auth_token": "do-not-store"}},
            format="json",
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

        response = self.client.post(
            "/api/notifications/providers/",
            {"name": "SMS salle", "channel": "SMS", "adapter": "twilio_sms", "configuration": {"sender_label": "GymPilote"}},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("configuration", response.data)
        self.assertNotIn("do-not-store", str(response.data))

    def test_communication_settings_encrypt_secrets_and_return_only_secret_presence(self):
        response = self.client.patch(
            "/api/notifications/communications/",
            {
                "organization_id": str(self.organization.pk),
                "channel": "EMAIL",
                "configuration": {
                    "host": "smtp.example.test",
                    "port": 465,
                    "security": "ssl",
                    "from_name": "GymPilote",
                    "from_email": "noreply@example.test",
                    "username": "gympilote",
                },
                "secret": "smtp-private-password",
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        provider = ExternalProvider.objects.get(
            organization=self.organization,
            channel=ExternalProvider.Channel.EMAIL,
        )
        self.assertNotIn("smtp-private-password", provider.encrypted_credentials)
        self.assertEqual(decrypt_credential(provider), "smtp-private-password")
        self.assertTrue(response.data["secret_configured"])
        self.assertTrue(response.data["is_configured"])
        self.assertNotIn("secret", response.data)
        self.assertNotIn("encrypted_credentials", response.data)
        self.assertNotIn("smtp-private-password", str(response.data))
        read_response = self.client.get("/api/notifications/communications/")
        self.assertEqual(read_response.status_code, status.HTTP_200_OK)
        self.assertNotIn("smtp-private-password", str(read_response.data))
        self.assertNotIn("encrypted_credentials", str(read_response.data))
        update_response = self.client.patch(
            "/api/notifications/communications/",
            {
                "organization_id": str(self.organization.pk),
                "channel": "EMAIL",
                "configuration": {"port": 587},
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        provider.refresh_from_db()
        self.assertEqual(provider.configuration["host"], "smtp.example.test")
        self.assertEqual(decrypt_credential(provider), "smtp-private-password")


    @patch("notifications.communications._post_form", return_value={"sid": "SM-test"})
    def test_twilio_test_sends_a_real_provider_request_and_records_acceptance(self, send_form):
        self.client.patch(
            "/api/notifications/communications/",
            {
                "organization_id": str(self.organization.pk),
                "channel": "SMS",
                "configuration": {
                    "account_sid": "TWILIO_ACCOUNT_SID",
                    "from_number": "TWILIO_PHONE_NUMBER",
                },
                "secret": "TWILIO_AUTH_TOKEN",
                "is_active": True,
            },
            format="json",
        )
        response = self.client.post(
            "/api/notifications/communications/test/",
            {
                "organization_id": str(self.organization.pk),
                "channel": "SMS",
                "destination": "+22961000000",
                "message": "Test GymPilote",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "TEST_SUCCEEDED")
        self.assertEqual(response.data["last_test_status"], "ACCEPTED")
        self.assertEqual(response.data["last_test_reference"], "SM-test")
        self.assertIn("livraison finale n'est pas confirmée", response.data["last_test_message"])
        send_form.assert_called_once()

    @patch(
        "notifications.communications._post_form",
        side_effect=CommunicationProviderError("Le fournisseur n'a pas accepté le message."),
    )
    def test_failed_provider_test_is_recorded_without_exposing_provider_details(self, send_form):
        self.client.patch(
            "/api/notifications/communications/",
            {
                "organization_id": str(self.organization.pk),
                "channel": "SMS",
                "configuration": {
                    "account_sid": "TWILIO_ACCOUNT_SID",
                    "from_number": "TWILIO_PHONE_NUMBER",
                },
                "secret": "TWILIO_AUTH_TOKEN",
            },
            format="json",
        )
        response = self.client.post(
            "/api/notifications/communications/test/",
            {
                "organization_id": str(self.organization.pk),
                "channel": "SMS",
                "destination": "+22961000000",
                "message": "Test GymPilote",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["last_test_status"], "FAILED")
        self.assertNotIn("TWILIO_AUTH_TOKEN", str(response.data))
        self.assertEqual(response.data["last_test_reference"], "")
        send_form.assert_called_once()

    def test_communication_configuration_cannot_cross_organization_boundary(self):
        self.client.force_authenticate(user=self.other)
        response = self.client.patch(
            "/api/notifications/communications/",
            {
                "organization_id": str(self.organization.pk),
                "channel": "SMS",
                "configuration": {},
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(ExternalProvider.objects.filter(organization=self.organization).exists())
