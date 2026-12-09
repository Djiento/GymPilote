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


def send_security_email(subject, message, recipient):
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
