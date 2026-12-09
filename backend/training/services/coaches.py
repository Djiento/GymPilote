from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import transaction

from accounts.permissions import has_establishment_permission
from establishments.models import Establishment
from establishments.models import EstablishmentMembership

from training.models import (
    CoachAvailability,
    CoachAvailabilityException,
    CoachEstablishment,
    CoachMemberLink,
    CoachProfile,
)


@transaction.atomic
def create_coach_profile(*, user, organization, establishment_ids, actor, **fields):
    if not user.is_active:
        raise ValidationError({"user_id": "Le compte utilisateur est inactif."})
    establishments = list(
        Establishment.objects.select_for_update().filter(
            pk__in=establishment_ids,
            organization=organization,
        )
    )
    if len(establishments) != len(set(establishment_ids)):
        raise ValidationError(
            {"establishment_ids": "Un ou plusieurs établissements sont inaccessibles."}
        )
    coach_role_establishment_ids = set(
        EstablishmentMembership.objects.filter(
            user=user,
            establishment__in=establishments,
            is_active=True,
            role__name__iexact="coach",
        ).values_list("establishment_id", flat=True)
    )
    if not coach_role_establishment_ids:
        raise ValidationError(
            {"user_id": "Le compte doit avoir un rôle Coach actif dans au moins un établissement."}
        )
    if user.organizations.filter(pk=organization.pk).exists():
        raise ValidationError(
            {"user_id": "Le propriétaire ne peut pas être enregistré comme coach employé."}
        )
    for establishment in establishments:
        if not has_establishment_permission(
            actor,
            establishment,
            "manage_coachprofile",
        ):
            raise ValidationError({"permission": "Gestion de coach non autorisée."})
    profile, created = CoachProfile.objects.get_or_create(
        organization=organization,
        user=user,
        defaults=fields,
    )
    if not created:
        for field, value in fields.items():
            setattr(profile, field, value)
        profile.save()
    for establishment in establishments:
        CoachEstablishment.objects.update_or_create(
            coach=profile,
            establishment=establishment,
            defaults={"is_active": True},
        )
    return profile


@transaction.atomic
def set_coach_establishments(*, coach, establishments, actor):
    establishments = list(establishments)
    if any(item.organization_id != coach.organization_id for item in establishments):
        raise ValidationError(
            {"establishments": "Tous les établissements doivent appartenir à l'organisation du coach."}
        )
    for establishment in establishments:
        if not has_establishment_permission(
            actor,
            establishment,
            "manage_coachprofile",
        ):
            raise ValidationError({"permission": "Gestion de coach non autorisée."})
    allowed_ids = [item.pk for item in establishments]
    CoachEstablishment.objects.filter(coach=coach).exclude(
        establishment_id__in=allowed_ids
    ).update(is_active=False)
    for establishment in establishments:
        CoachEstablishment.objects.update_or_create(
            coach=coach,
            establishment=establishment,
            defaults={"is_active": True},
        )


def assign_member_to_coach(*, coach, client, establishment, actor):
    if not has_establishment_permission(actor, establishment, "manage_coachprofile"):
        raise ValidationError({"permission": "Gestion des rattachements coach-membre non autorisée."})
    if coach.organization_id != client.organization_id:
        raise ValidationError({"client_id": "Le coach et le membre appartiennent à des organisations différentes."})
    if not CoachEstablishment.objects.filter(
        coach=coach,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"coach_id": "Le coach n'intervient pas dans cet établissement."})
    if not client.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas rattaché à cet établissement."})
    link, _ = CoachMemberLink.objects.update_or_create(
        coach=coach,
        client=client,
        establishment=establishment,
        defaults={
            "is_active": True,
            "status": CoachMemberLink.Status.ACTIVE,
            "ended_at": None,
            "reason": "",
        },
    )
    return link


@transaction.atomic
def transition_coach_member_link(*, link, actor, target_status, reason=""):
    if not has_establishment_permission(
        actor,
        link.establishment,
        "manage_coachprofile",
    ):
        raise ValidationError({"permission": "Gestion des rattachements coach-membre non autorisée."})
    allowed = {
        CoachMemberLink.Status.ACTIVE: {
            CoachMemberLink.Status.SUSPENDED,
            CoachMemberLink.Status.COMPLETED,
            CoachMemberLink.Status.CANCELLED,
        },
        CoachMemberLink.Status.SUSPENDED: {
            CoachMemberLink.Status.ACTIVE,
            CoachMemberLink.Status.COMPLETED,
            CoachMemberLink.Status.CANCELLED,
        },
    }
    if target_status not in allowed.get(link.status, set()):
        raise ValidationError({"status": "Transition de rattachement non autorisée."})
    if target_status != CoachMemberLink.Status.ACTIVE and not reason.strip():
        raise ValidationError({"reason": "Un motif est obligatoire pour cette transition."})
    link.status = target_status
    link.is_active = target_status == CoachMemberLink.Status.ACTIVE
    link.reason = reason.strip()
    if link.is_active:
        link.ended_at = None
    else:
        from django.utils import timezone
        link.ended_at = timezone.now()
    link.save(update_fields=["status", "is_active", "reason", "ended_at"])
    return link


def _require_local_datetime(value, field):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValidationError({field: "La date doit inclure un fuseau horaire."})


@transaction.atomic
def save_weekly_availability(*, coach, establishment, actor, slots):
    if coach.organization_id != establishment.organization_id:
        raise ValidationError({"establishment_id": "Organisation incohérente."})
    if not has_establishment_permission(
        actor,
        establishment,
        "manage_coach_availability",
    ):
        raise ValidationError({"permission": "Gestion des disponibilités non autorisée."})
    if not CoachEstablishment.objects.filter(
        coach=coach,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"coach_id": "Le coach n'est pas affecté à cet établissement."})
    CoachAvailability.objects.filter(
        coach=coach,
        establishment=establishment,
    ).delete()
    result = []
    for slot in slots:
        availability = CoachAvailability(
            coach=coach,
            establishment=establishment,
            **slot,
        )
        availability.full_clean()
        availability.save()
        result.append(availability)
    return result


@transaction.atomic
def create_availability_exception(
    *,
    coach,
    establishment,
    starts_at,
    ends_at,
    kind,
    reason,
    actor,
):
    if not has_establishment_permission(
        actor,
        establishment,
        "manage_coach_availability",
    ):
        raise ValidationError({"permission": "Gestion des disponibilités non autorisée."})
    if (
        not coach.is_active
        or coach.organization_id != establishment.organization_id
        or not CoachEstablishment.objects.filter(
            coach=coach,
            establishment=establishment,
            is_active=True,
        ).exists()
    ):
        raise ValidationError({"coach_id": "Coach inactif ou non affecté à cet établissement."})
    _require_local_datetime(starts_at, "starts_at")
    _require_local_datetime(ends_at, "ends_at")
    if starts_at >= ends_at:
        raise ValidationError({"ends_at": "La fin doit suivre le début."})
    if not reason.strip():
        raise ValidationError({"reason": "Un motif est obligatoire."})
    exception = CoachAvailabilityException(
        coach=coach,
        establishment=establishment,
        starts_at=starts_at,
        ends_at=ends_at,
        kind=kind,
        reason=reason.strip(),
        created_by=actor,
    )
    exception.full_clean()
    _ensure_no_exception_conflict(
        coach=coach,
        establishment=establishment,
        starts_at=starts_at,
        ends_at=ends_at,
        kind=kind,
    )
    exception.save()
    return exception


def _ensure_no_exception_conflict(*, coach, establishment, starts_at, ends_at, kind, exclude_id=None):
    if kind != "UNAVAILABLE":
        return
    from training.models import TrainingSession
    sessions = TrainingSession.objects.filter(
        coach=coach,
        establishment=establishment,
        status__in=[
            "SCHEDULED",
            "IN_PROGRESS",
        ],
        starts_at__lt=ends_at,
        ends_at__gt=starts_at,
    )
    if exclude_id:
        sessions = sessions.exclude(pk=exclude_id)
    if sessions.exists():
        raise ValidationError(
            {"period": "Une séance déjà planifiée chevauche cette période d'indisponibilité."}
        )


@transaction.atomic
def update_availability_exception(*, exception, actor, fields):
    establishment = exception.establishment
    if not has_establishment_permission(actor, establishment, "manage_coach_availability"):
        raise ValidationError({"permission": "Gestion des disponibilités non autorisée."})
    for field, value in fields.items():
        setattr(exception, field, value)
    if not exception.reason.strip():
        raise ValidationError({"reason": "Un motif est obligatoire."})
    _require_local_datetime(exception.starts_at, "starts_at")
    _require_local_datetime(exception.ends_at, "ends_at")
    exception.full_clean()
    _ensure_no_exception_conflict(
        coach=exception.coach,
        establishment=establishment,
        starts_at=exception.starts_at,
        ends_at=exception.ends_at,
        kind=exception.kind,
        exclude_id=exception.pk,
    )
    exception.save()
    return exception


@transaction.atomic
def delete_availability_exception(*, exception, actor):
    establishment = exception.establishment
    if not has_establishment_permission(actor, establishment, "manage_coach_availability"):
        raise ValidationError({"permission": "Gestion des disponibilités non autorisée."})
    exception.delete()
