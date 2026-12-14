import base64
import hashlib
import hmac
import json
import os
import re
import uuid
from email.utils import formataddr
from smtplib import SMTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.utils import timezone

from .models import ExternalProvider


CHANNEL_ADAPTERS = {
    ExternalProvider.Channel.EMAIL: "smtp",
    ExternalProvider.Channel.SMS: "twilio_sms",
    ExternalProvider.Channel.WHATSAPP: "whatsapp_cloud",
}
CHANNEL_NAMES = {
    ExternalProvider.Channel.EMAIL: "E-mail SMTP",
    ExternalProvider.Channel.SMS: "Twilio SMS",
    ExternalProvider.Channel.WHATSAPP: "WhatsApp Cloud API",
}
CHANNEL_CONFIGURATION_FIELDS = {
    ExternalProvider.Channel.EMAIL: {
        "host",
        "port",
        "security",
        "from_name",
        "from_email",
        "username",
    },
    ExternalProvider.Channel.SMS: {"account_sid", "from_number"},
    ExternalProvider.Channel.WHATSAPP: {"phone_number_id", "api_version"},
}
DEFAULT_CONFIGURATION = {
    ExternalProvider.Channel.EMAIL: {
        "host": "",
        "port": 587,
        "security": "starttls",
        "from_name": "GymPilote",
        "from_email": "",
        "username": "",
    },
    ExternalProvider.Channel.SMS: {"account_sid": "", "from_number": ""},
    ExternalProvider.Channel.WHATSAPP: {
        "phone_number_id": "",
        "api_version": "v23.0",
    },
}


class CommunicationProviderError(Exception):
    pass


def _fernet():
    key_material = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        b"GymPilote communication provider credentials v1",
        hashlib.sha256,
    ).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def encrypt_credential(value):
    if not value:
        return ""
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_credential(provider):
    if not provider.encrypted_credentials:
        return ""
    try:
        return _fernet().decrypt(provider.encrypted_credentials.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, ValueError) as error:
        raise CommunicationProviderError(
            "Les identifiants enregistrés ne peuvent pas être déchiffrés. Vérifiez la clé de l'installation."
        ) from error


def _provider_for(organization, channel):
    adapter = CHANNEL_ADAPTERS[channel]
    provider = ExternalProvider.objects.filter(
        organization=organization,
        channel=channel,
        adapter=adapter,
    ).order_by("created_at", "id").first()
    if provider:
        return provider
    return ExternalProvider.objects.filter(
        organization=organization,
        channel=channel,
    ).order_by("created_at", "id").first()


def _normalized_configuration(channel, configuration):
    result = DEFAULT_CONFIGURATION[channel].copy()
    if isinstance(configuration, dict):
        result.update(
            {
                key: value
                for key, value in configuration.items()
                if key in CHANNEL_CONFIGURATION_FIELDS[channel]
            }
        )
    return result


def _validate_configuration(channel, configuration):
    allowed_fields = CHANNEL_CONFIGURATION_FIELDS[channel]
    extra_fields = set(configuration) - allowed_fields
    if extra_fields:
        raise ValueError("La configuration contient des champs non pris en charge.")

    if channel == ExternalProvider.Channel.EMAIL:
        host = configuration.get("host", "")
        sender = configuration.get("from_email", "")
        security = configuration.get("security", "starttls")
        raw_port = configuration.get("port", 587)
        if isinstance(raw_port, bool):
            raise ValueError("Le port SMTP doit être un nombre.")
        try:
            port = int(raw_port)
        except (TypeError, ValueError) as error:
            raise ValueError("Le port SMTP doit être un nombre.") from error
        if not 1 <= port <= 65535:
            raise ValueError("Le port SMTP doit être compris entre 1 et 65535.")
        if security not in {"starttls", "ssl", "none"}:
            raise ValueError("Choisissez une sécurité SMTP valide.")
        for field, value, limit in (
            ("host", host, 255),
            ("from_name", configuration.get("from_name", ""), 120),
            ("from_email", sender, 254),
            ("username", configuration.get("username", ""), 255),
        ):
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError(f"Le champ {field} est invalide.")
        if sender and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", sender):
            raise ValueError("L'adresse d'expédition n'est pas valide.")
        return {**configuration, "port": port}

    if channel == ExternalProvider.Channel.SMS:
        account_sid = configuration.get("account_sid", "")
        if not isinstance(account_sid, str) or not re.fullmatch(r"AC[a-fA-F0-9]{32}", account_sid):
            raise ValueError("L'identifiant de compte Twilio est invalide.")
        for field, value, limit in (
            ("from_number", configuration.get("from_number", ""), 80),
        ):
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError(f"Le champ {field} est invalide.")
        return configuration

    phone_number_id = configuration.get("phone_number_id", "")
    api_version = configuration.get("api_version", "v23.0")
    if not isinstance(phone_number_id, str) or not re.fullmatch(r"\d{1,80}", phone_number_id):
        raise ValueError("L'identifiant de numéro WhatsApp est invalide.")
    if not isinstance(api_version, str) or not re.fullmatch(r"v\d+\.\d+", api_version):
        raise ValueError("La version de l'API WhatsApp est invalide.")
    return configuration


def provider_is_configured(provider):
    if not provider:
        return False
    configuration = provider.configuration if isinstance(provider.configuration, dict) else {}
    secret = bool(provider.encrypted_credentials)
    if provider.channel == ExternalProvider.Channel.EMAIL:
        required = bool(configuration.get("host") and configuration.get("from_email"))
        return required and (not configuration.get("username") or secret)
    if provider.channel == ExternalProvider.Channel.SMS:
        return bool(configuration.get("account_sid") and configuration.get("from_number") and secret)
    if provider.channel == ExternalProvider.Channel.WHATSAPP:
        return bool(configuration.get("phone_number_id") and secret)
    return False


def provider_settings(organization, channel):
    provider = _provider_for(organization, channel)
    configuration = _normalized_configuration(
        channel,
        provider.configuration if provider else {},
    )
    if not provider or not provider_is_configured(provider):
        state = "NOT_CONFIGURED"
    elif not provider.is_active:
        state = "DISABLED"
    elif provider.last_test_status == "FAILED":
        state = "ERROR"
    elif provider.last_test_status == "ACCEPTED":
        state = "TEST_SUCCEEDED"
    else:
        state = "CONFIGURED"

    return {
        "organization_id": str(organization.pk),
        "organization_name": organization.name,
        "channel": channel,
        "provider_id": str(provider.pk) if provider else None,
        "provider_name": CHANNEL_NAMES[channel],
        "adapter": CHANNEL_ADAPTERS[channel],
        "configuration": configuration,
        "is_active": provider.is_active if provider else False,
        "is_configured": provider_is_configured(provider),
        "secret_configured": bool(provider and provider.encrypted_credentials),
        "status": state,
        "last_test_at": provider.last_test_at if provider else None,
        "last_test_status": provider.last_test_status if provider else "",
        "last_test_message": provider.last_test_message if provider else "",
        "last_test_reference": provider.last_test_reference if provider else "",
    }


def save_provider_configuration(
    *,
    organization,
    channel,
    configuration,
    is_active=None,
    secret=None,
    clear_secret=False,
):
    if channel not in CHANNEL_ADAPTERS:
        raise ValueError("Canal de communication non pris en charge.")
    provider = _provider_for(organization, channel)
    if provider and not secret and not clear_secret:
        decrypt_credential(provider)
    if not isinstance(configuration, dict):
        raise ValueError("La configuration doit être un objet.")
    existing_configuration = (
        provider.configuration
        if provider and isinstance(provider.configuration, dict)
        else {}
    )
    merged_configuration = {
        key: value
        for key, value in existing_configuration.items()
        if key in CHANNEL_CONFIGURATION_FIELDS[channel]
    }
    merged_configuration.update(configuration)
    validated_configuration = _validate_configuration(
        channel,
        merged_configuration,
    )
    if provider is None:
        name = CHANNEL_NAMES[channel]
        if ExternalProvider.objects.filter(
            organization=organization,
            name=name,
        ).exists():
            name = f"{name} ({uuid.uuid4().hex[:8]})"
        provider = ExternalProvider(
            organization=organization,
            channel=channel,
            adapter=CHANNEL_ADAPTERS[channel],
            name=name,
            is_active=False,
        )
    normalized_configuration = _normalized_configuration(
        channel,
        validated_configuration,
    )
    settings_changed = (
        provider.configuration != normalized_configuration
        or bool(secret)
        or clear_secret
    )
    provider.adapter = CHANNEL_ADAPTERS[channel]
    provider.configuration = normalized_configuration
    if is_active is not None:
        provider.is_active = is_active
    if clear_secret:
        provider.encrypted_credentials = ""
    elif secret:
        provider.encrypted_credentials = encrypt_credential(secret)
    if provider.is_active and not provider_is_configured(provider):
        raise ValueError("Complétez la configuration et les identifiants avant d'activer ce canal.")
    if settings_changed:
        provider.last_test_at = None
        provider.last_test_status = ""
        provider.last_test_message = ""
        provider.last_test_reference = ""
    provider.save()
    return provider


def _post_form(url, data, headers, timeout):
    request = Request(
        url,
        data=urlencode(data).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
        raise CommunicationProviderError(
            "Le fournisseur n'a pas accepté le message. Vérifiez la connexion et les paramètres."
        ) from error
    if not isinstance(result, dict):
        raise CommunicationProviderError("Le fournisseur a retourné une réponse inattendue.")
    return result


def _post_json(url, data, headers, timeout):
    request = Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
        raise CommunicationProviderError(
            "Le fournisseur n'a pas accepté le message. Vérifiez la connexion et les paramètres."
        ) from error
    if not isinstance(result, dict):
        raise CommunicationProviderError("Le fournisseur a retourné une réponse inattendue.")
    return result


def _send_smtp_email(provider, destination, subject, body):
    configuration = provider.configuration
    password = decrypt_credential(provider)
    security = configuration.get("security", "starttls")
    try:
        connection = get_connection(
            "django.core.mail.backends.smtp.EmailBackend",
            host=configuration["host"],
            port=int(configuration.get("port", 587)),
            username=configuration.get("username", ""),
            password=password,
            use_tls=security == "starttls",
            use_ssl=security == "ssl",
            timeout=int(os.getenv("GYMPILOTE_NOTIFICATION_TIMEOUT", "10")),
        )
        from_email = formataddr(
            (configuration.get("from_name", ""), configuration["from_email"])
        )
        sent = EmailMessage(
            subject=subject,
            body=body,
            from_email=from_email,
            to=[destination],
            connection=connection,
        ).send(fail_silently=False)
    except (OSError, SMTPException, ValueError) as error:
        raise CommunicationProviderError(
            "Le serveur e-mail n'a pas accepté le message. Vérifiez le serveur, le port et les identifiants."
        ) from error
    if sent != 1:
        raise CommunicationProviderError(
            "Le serveur e-mail n'a pas confirmé l'acceptation du message."
        )
    return ""


def _send_twilio_sms(provider, destination, body, *, use_environment=False):
    if provider and provider.encrypted_credentials:
        configuration = provider.configuration
        account_sid = configuration.get("account_sid", "")
        auth_token = decrypt_credential(provider)
        from_number = configuration.get("from_number", "")
    elif use_environment:
        account_sid = os.getenv("GYMPILOTE_TWILIO_ACCOUNT_SID", "")
        auth_token = os.getenv("GYMPILOTE_TWILIO_AUTH_TOKEN", "")
        from_number = os.getenv("GYMPILOTE_TWILIO_FROM_NUMBER", "")
    else:
        raise CommunicationProviderError("La configuration Twilio SMS est incomplète.")
    if not all((account_sid, auth_token, from_number)):
        raise CommunicationProviderError("La configuration Twilio SMS est incomplète.")

    credentials = base64.b64encode(
        f"{account_sid}:{auth_token}".encode("utf-8")
    ).decode("ascii")
    result = _post_form(
        f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json",
        {"To": destination, "From": from_number, "Body": body},
        {
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        int(os.getenv("GYMPILOTE_NOTIFICATION_TIMEOUT", "10")),
    )
    reference = result.get("sid")
    if not reference:
        raise CommunicationProviderError(
            "Twilio n'a pas confirmé l'acceptation du SMS."
        )
    return str(reference)


def _send_whatsapp(provider, destination, template_name, language, components, *, use_environment=False):
    if provider and provider.encrypted_credentials:
        access_token = decrypt_credential(provider)
        configuration = provider.configuration
        phone_number_id = configuration.get("phone_number_id", "")
        api_version = configuration.get("api_version", "v23.0")
    elif use_environment:
        access_token = os.getenv("GYMPILOTE_WHATSAPP_ACCESS_TOKEN", "")
        phone_number_id = os.getenv("GYMPILOTE_WHATSAPP_PHONE_NUMBER_ID", "")
        api_version = os.getenv("GYMPILOTE_WHATSAPP_API_VERSION", "v23.0")
    else:
        raise CommunicationProviderError("La configuration WhatsApp Cloud API est incomplète.")
    if not access_token or not phone_number_id:
        raise CommunicationProviderError("La configuration WhatsApp Cloud API est incomplète.")

    template = {"name": template_name, "language": {"code": language or "fr"}}
    if components:
        template["components"] = components
    result = _post_json(
        f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages",
        {
            "messaging_product": "whatsapp",
            "to": destination,
            "type": "template",
            "template": template,
        },
        {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        int(os.getenv("GYMPILOTE_NOTIFICATION_TIMEOUT", "10")),
    )
    messages = result.get("messages") or []
    reference = messages[0].get("id") if messages else None
    if not reference:
        raise CommunicationProviderError(
            "WhatsApp Cloud API n'a pas confirmé l'acceptation du message."
        )
    return str(reference)


def send_configured_message(
    provider,
    destination,
    *,
    subject="",
    body="",
    template_name="",
    language="fr",
    components=None,
    allow_environment_fallback=False,
):
    if provider.adapter != CHANNEL_ADAPTERS.get(provider.channel):
        raise CommunicationProviderError("Le fournisseur enregistré ne correspond pas au canal.")
    if provider.channel == ExternalProvider.Channel.EMAIL:
        if not provider_is_configured(provider):
            raise CommunicationProviderError("La configuration SMTP est incomplète.")
        return _send_smtp_email(provider, destination, subject, body)
    if provider.channel == ExternalProvider.Channel.SMS:
        return _send_twilio_sms(
            provider,
            destination,
            body,
            use_environment=allow_environment_fallback,
        )
    if provider.channel == ExternalProvider.Channel.WHATSAPP:
        return _send_whatsapp(
            provider,
            destination,
            template_name,
            language,
            components or [],
            use_environment=allow_environment_fallback,
        )
    raise CommunicationProviderError("Canal de communication non pris en charge.")


def record_provider_test(
    provider,
    *,
    destination,
    message="",
    subject="",
    template_name="",
    language="fr",
    components=None,
):
    provider.last_test_at = timezone.now()
    provider.last_test_reference = ""
    try:
        if not provider_is_configured(provider):
            raise CommunicationProviderError("La configuration du canal est incomplète.")
        reference = send_configured_message(
            provider,
            destination,
            subject=subject or "Test de communication GymPilote",
            body=message,
            template_name=template_name,
            language=language,
            components=components or [],
        )
    except CommunicationProviderError as error:
        provider.last_test_status = "FAILED"
        provider.last_test_message = str(error)[:300]
    else:
        provider.last_test_status = "ACCEPTED"
        provider.last_test_reference = reference[:120]
        provider.last_test_message = (
            "Le fournisseur a accepté le message de test; la livraison finale n'est pas confirmée."
        )
    provider.save(
        update_fields=[
            "last_test_at",
            "last_test_status",
            "last_test_message",
            "last_test_reference",
        ]
    )
    return provider
