from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from clients.models import Client
from establishments.models import Establishment
from notifications.automation import _preference_allows, enqueue_event, render_message, validate_template_content
from notifications.models import (
    ClientNotificationPreference,
    EstablishmentNotificationSettings,
    ExternalProvider,
    MessageTemplate,
    NotificationAutomationRule,
    NotificationDelivery,
    NotificationEventType,
    NotificationMessageKind,
)
from organizations.models import Organization


User = get_user_model()


class NotificationTemplateTests(TestCase):
    def test_template_variables_are_interpolated_without_evaluating_code(self):
        rendered = render_message(
            "Bonjour {{client_name}} — {{unknown_value}}",
            {"client_name": "Awa"},
        )

        self.assertEqual(rendered, "Bonjour Awa — ")

    def test_template_rejects_variables_not_allowed_for_event(self):
        with self.assertRaises(ValidationError):
            validate_template_content(
                event_type=NotificationEventType.PAYMENT_CONFIRMED,
                channel=ExternalProvider.Channel.EMAIL,
                subject_fr="Paiement de {{payment_amount}}",
                body_fr="Bonjour {{client_name}}",
                subject_en="Payment {{payment_amount}}",
                body_en="Hello {{client_name}} {{internal_notes}}",
            )

    def test_promotional_messages_require_recorded_consent_but_transactional_messages_do_not(self):
        owner = User.objects.create_user(email="notification-consent-owner@gympilote.test")
        organization = Organization.objects.create(owner=owner, name="Consentement notifications")
        client = Client.objects.create(
            organization=organization,
            first_name="Awa",
            last_name="Mensah",
            phone="+22961000000",
        )
        preference = ClientNotificationPreference.objects.create(
            client=client,
            promotional_enabled=True,
        )

        self.assertFalse(
            _preference_allows(
                client,
                ExternalProvider.Channel.SMS,
                NotificationMessageKind.PROMOTIONAL,
            )
        )
        self.assertTrue(
            _preference_allows(
                client,
                ExternalProvider.Channel.SMS,
                NotificationMessageKind.TRANSACTIONAL,
            )
        )
        preference.promotional_consent_at = timezone.now()
        preference.save(update_fields=["promotional_consent_at", "updated_at"])
        self.assertTrue(
            _preference_allows(
                client,
                ExternalProvider.Channel.SMS,
                NotificationMessageKind.PROMOTIONAL,
            )
        )

    def test_event_enqueue_is_idempotent_and_uses_original_payment_values(self):
        owner = User.objects.create_user(email="automation-owner@gympilote.test")
        organization = Organization.objects.create(owner=owner, name="Gym automatisé")
        establishment = Establishment.objects.create(
            organization=organization,
            name="Salle centrale",
            code="AUTOMATION",
        )
        client = Client.objects.create(
            organization=organization,
            first_name="Awa",
            last_name="Mensah",
            phone="+22961000000",
        )
        EstablishmentNotificationSettings.objects.create(
            establishment=establishment,
            is_enabled=True,
        )
        provider = ExternalProvider.objects.create(
            organization=organization,
            name="SMS",
            channel=ExternalProvider.Channel.SMS,
            adapter="twilio_sms",
            configuration={"account_sid": "configured", "from_number": "+15005550006"},
        )
        template = MessageTemplate.objects.create(
            organization=organization,
            channel=ExternalProvider.Channel.SMS,
            code="payment-confirmed",
            event_type=NotificationEventType.PAYMENT_CONFIRMED,
            body="Paiement",
            body_fr="Paiement de {{payment_amount}} {{payment_currency}}",
            body_en="Payment {{payment_amount}} {{payment_currency}}",
        )
        NotificationAutomationRule.objects.create(
            establishment=establishment,
            event_type=NotificationEventType.PAYMENT_CONFIRMED,
            channel=ExternalProvider.Channel.SMS,
            template=template,
        )

        with patch("notifications.automation.provider_is_configured", return_value=True):
            first = enqueue_event(
                event_type=NotificationEventType.PAYMENT_CONFIRMED,
                event_key="payment:historic-1",
                client=client,
                establishment=establishment,
                payment=SimpleNamespace(amount="1250.00", currency="XOF"),
            )
            replay = enqueue_event(
                event_type=NotificationEventType.PAYMENT_CONFIRMED,
                event_key="payment:historic-1",
                client=client,
                establishment=establishment,
                payment=SimpleNamespace(amount="1250.00", currency="XOF"),
            )

        self.assertEqual(first, 1)
        self.assertEqual(replay, 0)
        delivery = NotificationDelivery.objects.get()
        self.assertIn("1250.00 XOF", delivery.payload["body"])
        self.assertEqual(delivery.provider_id, provider.pk)


class ClientNotificationPreferenceAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="portal-client@gympilote.test")
        owner = User.objects.create_user(email="portal-owner@gympilote.test")
        organization = Organization.objects.create(owner=owner, name="Portail notifications")
        self.client_record = Client.objects.create(
            organization=organization,
            user=self.user,
            first_name="Awa",
            last_name="Mensah",
            phone="+22961000000",
        )
        self.client.force_authenticate(user=self.user)

    def test_client_can_update_own_language_channels_and_promotional_consent(self):
        response = self.client.patch(
            "/api/notifications/client-preferences/",
            {
                "preferred_language": "en",
                "email_enabled": False,
                "promotional_enabled": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["preferred_language"], "en")
        self.assertFalse(response.data["email_enabled"])
        self.assertTrue(response.data["promotional_enabled"])
        self.assertIsNotNone(response.data["promotional_consent_at"])
        preference = ClientNotificationPreference.objects.get(client=self.client_record)
        self.assertEqual(preference.preferred_language, "en")

        withdrawn = self.client.patch(
            "/api/notifications/client-preferences/",
            {"promotional_enabled": False},
            format="json",
        )
        self.assertEqual(withdrawn.status_code, status.HTTP_200_OK)
        self.assertIsNone(withdrawn.data["promotional_consent_at"])

    def test_client_cannot_read_or_change_another_clients_preferences(self):
        another_user = User.objects.create_user(email="another-portal-client@gympilote.test")
        another_client = Client.objects.create(
            organization=self.client_record.organization,
            user=another_user,
            first_name="Kossi",
            last_name="Doe",
            phone="+22961000001",
        )
        own_preference = ClientNotificationPreference.objects.create(
            client=self.client_record,
            preferred_language="fr",
        )
        foreign_preference = ClientNotificationPreference.objects.create(
            client=another_client,
            preferred_language="fr",
        )

        response = self.client.get("/api/notifications/client-preferences/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["preferred_language"], "fr")
        self.assertNotIn("another-portal-client", str(response.data))
        update = self.client.patch(
            "/api/notifications/client-preferences/",
            {"preferred_language": "en"},
            format="json",
        )
        self.assertEqual(update.status_code, status.HTTP_200_OK)
        own_preference.refresh_from_db()
        foreign_preference.refresh_from_db()
        self.assertEqual(own_preference.preferred_language, "en")
        self.assertEqual(foreign_preference.preferred_language, "fr")


class NotificationEstablishmentIsolationAPITests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="notification-site-owner@gympilote.test")
        self.other_owner = User.objects.create_user(email="notification-other-site-owner@gympilote.test")
        self.organization = Organization.objects.create(owner=self.owner, name="Organisation principale")
        self.other_organization = Organization.objects.create(owner=self.other_owner, name="Organisation distincte")
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle principale",
            code="PRINCIPALE",
        )
        self.other_establishment = Establishment.objects.create(
            organization=self.other_organization,
            name="Salle distincte",
            code="DISTINCTE",
        )
        self.foreign_template = MessageTemplate.objects.create(
            organization=self.other_organization,
            channel=ExternalProvider.Channel.SMS,
            code="foreign-template",
            body="Ne doit pas être référencé",
        )
        self.client.force_authenticate(user=self.owner)

    def test_settings_are_scoped_and_cross_organization_updates_are_not_found(self):
        response = self.client.get("/api/notifications/establishment-settings/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [row["establishment_id"] for row in response.data["results"]],
            [str(self.establishment.pk)],
        )
        denied = self.client.patch(
            "/api/notifications/establishment-settings/",
            {"establishment_id": str(self.other_establishment.pk), "is_enabled": True},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(
            EstablishmentNotificationSettings.objects.filter(
                establishment=self.other_establishment
            ).exists()
        )
        foreign_template = self.client.post(
            "/api/notifications/automations/",
            {
                "establishment_id": str(self.establishment.pk),
                "event_type": NotificationEventType.PAYMENT_CONFIRMED,
                "channel": ExternalProvider.Channel.SMS,
                "template": str(self.foreign_template.pk),
                "enabled": True,
                "lead_days": 0,
                "lead_minutes": 0,
            },
            format="json",
        )
        self.assertEqual(foreign_template.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            NotificationAutomationRule.objects.filter(
                establishment=self.establishment
            ).exists()
        )
