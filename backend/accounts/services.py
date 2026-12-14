from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .email import send_security_email
from .models import UserActionEvent


def send_password_reset_email(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    reset_url = (
        f"{settings.FRONTEND_BASE_URL}/reset-password"
        f"?uid={uid}&token={token}"
    )
    send_security_email(
        "Réinitialisation de votre mot de passe GymPilote",
        (
            "Une demande de réinitialisation de mot de passe a été reçue. "
            f"Utilisez ce lien pour choisir un nouveau mot de passe : {reset_url}"
        ),
        user.email,
    )


def log_user_action(
    *,
    actor,
    target_user,
    action,
    organization=None,
    establishment=None,
    context=None,
):
    return UserActionEvent.objects.create(
        actor=actor,
        target_user=target_user,
        action=action,
        organization=organization,
        establishment=establishment,
        context=context or {},
    )
