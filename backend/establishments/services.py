import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.email import send_security_email
from .models import EstablishmentMembership, StaffInvitation


INVITATION_TTL = timedelta(days=7)


def invitation_token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@transaction.atomic
def create_staff_invitation(
    *,
    establishment,
    email,
    first_name,
    last_name,
    role,
    invited_by,
    allow_existing_membership=False,
):
    User = get_user_model()
    existing_user = User.objects.filter(email__iexact=email).first()
    if (
        existing_user
        and not allow_existing_membership
        and EstablishmentMembership.objects.filter(
            establishment=establishment,
            user=existing_user,
            is_active=True,
        ).exists()
    ):
        raise ValidationError(
            {"email": "Cet utilisateur est déjà affecté à l'établissement."}
        )

    now = timezone.now()
    StaffInvitation.objects.filter(
        establishment=establishment,
        email__iexact=email,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
    ).update(revoked_at=now)

    token = secrets.token_urlsafe(32)
    invitation = StaffInvitation.objects.create(
        establishment=establishment,
        invited_by=invited_by,
        email=email,
        first_name=first_name,
        last_name=last_name,
        role=role,
        token_digest=invitation_token_digest(token),
        expires_at=now + INVITATION_TTL,
    )
    accept_url = (
        f"{settings.FRONTEND_BASE_URL}/accept-invitation?"
        f"{urlencode({'token': token})}"
    )
    send_security_email(
        "Invitation à rejoindre GymPilote",
        (
            f"Vous êtes invité(e) à rejoindre {establishment.name}. "
            f"Cette invitation expire dans 7 jours : {accept_url}"
        ),
        email,
        organization=establishment.organization,
    )
    return invitation
