import logging
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail
from rest_framework.exceptions import APIException


logger = logging.getLogger(__name__)


class EmailServiceUnavailable(APIException):
    status_code = 503
    default_detail = "Le service d'e-mail est temporairement indisponible."
    default_code = "email_service_unavailable"


def _recipient_organization(recipient):
    from establishments.models import EstablishmentMembership
    from organizations.models import Organization

    organization = Organization.objects.filter(owner=recipient).order_by("id").first()
    if organization:
        return organization
    membership = EstablishmentMembership.objects.filter(
        user=recipient,
        is_active=True,
        establishment__is_active=True,
    ).select_related("establishment__organization").order_by("id").first()
    return membership.establishment.organization if membership else None


def send_security_email(subject, message, recipient, organization=None):
    from notifications.communications import (
        CommunicationProviderError,
        send_configured_message,
    )
    from notifications.models import ExternalProvider

    if organization is None and hasattr(recipient, "pk"):
        organization = _recipient_organization(recipient)
    provider = None
    if organization:
        provider = ExternalProvider.objects.filter(
            organization=organization,
            channel=ExternalProvider.Channel.EMAIL,
            adapter="smtp",
        ).order_by("created_at", "id").first()

    if provider:
        if not provider.is_active:
            raise EmailServiceUnavailable()
        try:
            send_configured_message(
                provider,
                recipient,
                subject=subject,
                body=message,
            )
        except CommunicationProviderError as error:
            raise EmailServiceUnavailable() from error
        return

    try:
        sent_count = send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [recipient],
            fail_silently=False,
        )
    except (OSError, SMTPException) as error:
        logger.exception("Could not send security email.")
        raise EmailServiceUnavailable() from error

    if sent_count != 1:
        logger.error("Security email was not accepted by the email backend.")
        raise EmailServiceUnavailable()
