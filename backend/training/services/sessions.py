from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from attendance.models import Attendance
from clients.models import Client
from establishments.models import EstablishmentSettings

from training.models import (
    CoachAvailability,
    CoachAvailabilityException,
    CoachEstablishment,
    CoachMemberLink,
    CoachProfile,
    SessionRegistration,
    TrainingAuditEvent,
    TrainingSession,
)
from training.permissions import has_training_permission
from training.permissions import validate_actor_coach
from .programs import _validate_coach


def _aware(value, field):
    if timezone.is_naive(value):
        raise ValidationError({field: "La date et l'heure doivent inclure un fuseau horaire."})


def _session_overlaps(session, *, exclude_id=None):
    overlapping = TrainingSession.objects.filter(
        status__in=[TrainingSession.Status.SCHEDULED, TrainingSession.Status.IN_PROGRESS],
        starts_at__lt=session.ends_at,
        ends_at__gt=session.starts_at,
    )
    if exclude_id:
        overlapping = overlapping.exclude(pk=exclude_id)
    if overlapping.filter(coach=session.coach).exists():
        raise ValidationError({"coach_id": "Le coach a déjà une séance sur cette plage horaire."})


def _availability_error(session):
    try:
        tz_name = session.establishment.settings.timezone
    except EstablishmentSettings.DoesNotExist:
        tz_name = timezone.get_current_timezone_name()
    zone = ZoneInfo(tz_name)
    local_start = timezone.localtime(session.starts_at, zone)
    local_end = timezone.localtime(session.ends_at, zone)
    if local_start.date() != local_end.date():
        return "Une séance doit se dérouler dans la même journée locale."

    exceptions = CoachAvailabilityException.objects.filter(
        coach=session.coach,
        establishment=session.establishment,
        starts_at__lt=session.ends_at,
        ends_at__gt=session.starts_at,
    )
    if exceptions.filter(kind=CoachAvailabilityException.Kind.UNAVAILABLE).exists():
        return "Le coach est déclaré indisponible sur cette plage horaire."
    if exceptions.filter(kind=CoachAvailabilityException.Kind.AVAILABLE).exists():
        return ""
    slot = CoachAvailability.objects.filter(
        coach=session.coach,
        establishment=session.establishment,
        weekday=local_start.weekday(),
        is_available=True,
        start_time__lte=local_start.time().replace(tzinfo=None),
        end_time__gte=local_end.time().replace(tzinfo=None),
    ).exists()
    if not slot:
        return "La séance est en dehors des disponibilités hebdomadaires du coach."
    return ""


@transaction.atomic
def create_training_session(*, actor, establishment, coach, override_availability=False, **fields):
    if not has_training_permission(actor, establishment, "manage_training_session"):
        raise ValidationError({"permission": "Gestion des séances non autorisée."})
    _validate_coach(coach, establishment)
    coach = CoachProfile.objects.select_for_update().get(pk=coach.pk)
    if not validate_actor_coach(actor, establishment, coach):
        raise ValidationError({"coach_id": "Un coach ne peut planifier que ses propres séances."})
    session = TrainingSession(
        organization=establishment.organization,
        establishment=establishment,
        coach=coach,
        override_availability=override_availability,
        **fields,
    )
    _aware(session.starts_at, "starts_at")
    _aware(session.ends_at, "ends_at")
    if override_availability and not has_training_permission(
        actor,
        establishment,
        "override_training_availability",
    ):
        raise ValidationError({"permission": "Vous ne pouvez pas déroger aux disponibilités."})
    if override_availability and not session.availability_override_reason.strip():
        raise ValidationError({"availability_override_reason": "Un motif de dérogation est obligatoire."})
    session.full_clean()
    _session_overlaps(session)
    issue = _availability_error(session)
    if issue and not override_availability:
        raise ValidationError({"availability": issue})
    session.save()
    TrainingAuditEvent.objects.create(
        organization=establishment.organization,
        establishment=establishment,
        actor=actor,
        entity_type="TRAINING_SESSION",
        entity_id=session.pk,
        event_type="CREATED",
        new_values={
            "starts_at": session.starts_at.isoformat(),
            "ends_at": session.ends_at.isoformat(),
            "status": session.status,
        },
        reason=session.availability_override_reason if override_availability else "",
    )
    return session


@transaction.atomic
def update_training_session(*, session, actor, fields):
    session = TrainingSession.objects.select_for_update().select_related(
        "establishment",
        "organization",
        "coach",
    ).get(pk=session.pk)
    if not has_training_permission(
        actor,
        session.establishment,
        "manage_training_session",
    ):
        raise ValidationError({"permission": "Modification de séance non autorisée."})
    if session.status in (TrainingSession.Status.COMPLETED, TrainingSession.Status.CANCELLED):
        raise ValidationError({"status": "Une séance terminée ou annulée ne peut pas être modifiée."})
    CoachProfile.objects.select_for_update().get(pk=session.coach_id)
    old = {"starts_at": session.starts_at.isoformat(), "ends_at": session.ends_at.isoformat()}
    schedule_changed = any(
        field in fields and fields[field] != getattr(session, field)
        for field in ("starts_at", "ends_at")
    )
    for field, value in fields.items():
        setattr(session, field, value)
    if not validate_actor_coach(actor, session.establishment, session.coach):
        raise ValidationError({"permission": "Vous ne pouvez modifier que vos propres séances."})
    if session.override_availability and not has_training_permission(
        actor,
        session.establishment,
        "override_training_availability",
    ):
        raise ValidationError({"permission": "Vous ne pouvez pas déroger aux disponibilités."})
    session.full_clean()
    _session_overlaps(session, exclude_id=session.pk)
    issue = _availability_error(session)
    if issue and not session.override_availability:
        raise ValidationError({"availability": issue})
    session.save()
    TrainingAuditEvent.objects.create(
        organization=session.organization,
        establishment=session.establishment,
        actor=actor,
        entity_type="TRAINING_SESSION",
        entity_id=session.pk,
        event_type="UPDATED",
        old_values=old,
        new_values={"starts_at": session.starts_at.isoformat(), "ends_at": session.ends_at.isoformat()},
        reason=session.availability_override_reason if session.override_availability else "",
    )
    if schedule_changed:
        from notifications.automation import cancel_booking_reminders, queue_booking_event
        from notifications.models import NotificationEventType

        registrations = list(
            SessionRegistration.objects.select_for_update(of=("self",))
            .filter(
                session=session,
                status=SessionRegistration.Status.BOOKED,
            )
            .select_related("client", "session__establishment")
        )
        for registration in registrations:
            cancel_booking_reminders(registration)
            queue_booking_event(
                registration,
                NotificationEventType.BOOKING_MODIFIED,
                occurrence=session.updated_at.isoformat(),
            )
    return session


def _promote_waitlist(session):
    registration = (
        SessionRegistration.objects.select_for_update()
        .filter(
            session=session,
            status=SessionRegistration.Status.WAITLISTED,
        )
        .order_by("waitlist_position", "registered_at")
        .first()
    )
    if registration:
        registration.registered_at = timezone.now()
        registration.status = SessionRegistration.Status.BOOKED
        registration.waitlist_position = None
        registration.save(update_fields=["status", "waitlist_position", "registered_at"])
        from notifications.automation import queue_booking_event
        from notifications.models import NotificationEventType

        queue_booking_event(registration, NotificationEventType.BOOKING_CONFIRMED)
        for position, waiting in enumerate(
            SessionRegistration.objects.filter(
                session=session,
                status=SessionRegistration.Status.WAITLISTED,
            ).order_by("waitlist_position", "registered_at"),
            start=1,
        ):
            waiting.waitlist_position = position
            waiting.save(update_fields=["waitlist_position"])


@transaction.atomic
def register_session_member(*, session_id, client, actor):
    client = Client.objects.select_for_update().get(pk=client.pk)
    session = TrainingSession.objects.select_for_update().select_related(
        "establishment",
        "organization",
    ).get(pk=session_id)
    is_self_service = bool(
        actor
        and actor.is_authenticated
        and actor.is_active
        and client.user_id == actor.pk
    )
    if not is_self_service and not has_training_permission(
        actor, session.establishment, "register_training_session"
    ):
        raise ValidationError({"permission": "Inscription à cette séance non autorisée."})
    if session.status != TrainingSession.Status.SCHEDULED:
        raise ValidationError({"status": "Cette séance n'accepte plus d'inscriptions."})
    if client.organization_id != session.organization_id:
        raise ValidationError({"client_id": "Le membre appartient à une autre organisation."})
    if client.status != Client.Status.ACTIVE:
        raise ValidationError({"client_id": "Seuls les membres actifs peuvent s'inscrire."})
    if not client.establishment_links.filter(
        establishment=session.establishment,
        is_active=True,
    ).exists():
        raise ValidationError({"client_id": "Le membre n'est pas rattaché à cet établissement."})
    if SessionRegistration.objects.filter(
        session=session,
        client=client,
        status__in=[SessionRegistration.Status.BOOKED, SessionRegistration.Status.ATTENDED],
    ).exists():
        return SessionRegistration.objects.get(session=session, client=client)

    conflict = SessionRegistration.objects.filter(
        client=client,
        status=SessionRegistration.Status.BOOKED,
        session__status__in=[
            TrainingSession.Status.SCHEDULED,
            TrainingSession.Status.IN_PROGRESS,
        ],
        session__starts_at__lt=session.ends_at,
        session__ends_at__gt=session.starts_at,
    ).exclude(session=session).exists()
    if conflict:
        raise ValidationError({"session": "Le membre est déjà inscrit à une séance qui chevauche cet horaire."})
    booked_count = SessionRegistration.objects.filter(
        session=session,
        status__in=[SessionRegistration.Status.BOOKED, SessionRegistration.Status.ATTENDED],
    ).count()
    if booked_count >= session.capacity:
        if not session.waitlist_enabled:
            raise ValidationError({"capacity": "La séance est complète."})
        position = (
            SessionRegistration.objects.filter(
                session=session,
                status=SessionRegistration.Status.WAITLISTED,
            ).count()
            + 1
        )
        state = SessionRegistration.Status.WAITLISTED
    else:
        position = None
        state = SessionRegistration.Status.BOOKED
    existing = SessionRegistration.objects.filter(session=session, client=client).first()
    try:
        if existing:
            if (
                state == SessionRegistration.Status.BOOKED
                and existing.status in {
                    SessionRegistration.Status.CANCELLED,
                    SessionRegistration.Status.WAITLISTED,
                }
            ):
                existing.registered_at = timezone.now()
            existing.status = state
            existing.waitlist_position = position
            existing.cancelled_at = None
            existing.save(update_fields=["status", "waitlist_position", "cancelled_at", "registered_at"])
            registration = existing
        else:
            registration = SessionRegistration.objects.create(
                session=session,
                client=client,
                status=state,
                waitlist_position=position,
            )
    except IntegrityError as exc:
        raise ValidationError({"registration": "Cette inscription a déjà été créée."}) from exc
    CoachMemberLink.objects.update_or_create(
        coach=session.coach,
        client=client,
        establishment=session.establishment,
        defaults={"is_active": True},
    )
    if registration.status == SessionRegistration.Status.BOOKED:
        from notifications.automation import queue_booking_event
        from notifications.models import NotificationEventType

        queue_booking_event(registration, NotificationEventType.BOOKING_CONFIRMED)
    return registration


@transaction.atomic
def unregister_session_member(*, session_id, client, actor):
    session = TrainingSession.objects.select_for_update().get(pk=session_id)
    is_self_service = bool(
        actor
        and actor.is_authenticated
        and actor.is_active
        and client.user_id == actor.pk
    )
    if not is_self_service and not has_training_permission(
        actor, session.establishment, "register_training_session"
    ):
        raise ValidationError({"permission": "Désinscription non autorisée."})
    registration = SessionRegistration.objects.select_for_update().filter(
        session=session,
        client=client,
        status__in=[SessionRegistration.Status.BOOKED, SessionRegistration.Status.WAITLISTED],
    ).first()
    if registration is None:
        raise ValidationError({"registration": "Aucune inscription active n'a été trouvée."})
    was_booked = registration.status == SessionRegistration.Status.BOOKED
    registration.status = SessionRegistration.Status.CANCELLED
    registration.cancelled_at = timezone.now()
    registration.waitlist_position = None
    registration.save(update_fields=["status", "cancelled_at", "waitlist_position"])
    from notifications.automation import cancel_booking_reminders, queue_booking_event
    from notifications.models import NotificationEventType

    cancel_booking_reminders(registration)
    queue_booking_event(registration, NotificationEventType.BOOKING_CANCELLED)
    if was_booked:
        _promote_waitlist(session)
    return registration


@transaction.atomic
def cancel_training_session(*, session, actor, reason):
    session = TrainingSession.objects.select_for_update().select_related(
        "establishment",
        "organization",
    ).get(pk=session.pk)
    if not has_training_permission(
        actor,
        session.establishment,
        "manage_training_session",
    ):
        raise ValidationError({"permission": "Annulation de séance non autorisée."})
    if session.status == TrainingSession.Status.COMPLETED:
        raise ValidationError({"status": "Une séance terminée ne peut pas être annulée."})
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Un motif d'annulation est obligatoire."})
    old_status = session.status
    session.status = TrainingSession.Status.CANCELLED
    session.comments = "\n".join(filter(None, [session.comments, f"Annulation: {reason}"]))
    session.save(update_fields=["status", "comments", "updated_at"])
    TrainingAuditEvent.objects.create(
        organization=session.organization,
        establishment=session.establishment,
        actor=actor,
        entity_type="TRAINING_SESSION",
        entity_id=session.pk,
        event_type="CANCELLED",
        old_values={"status": old_status},
        new_values={"status": session.status},
        reason=reason,
    )
    from notifications.automation import cancel_booking_reminders, queue_booking_event
    from notifications.models import NotificationEventType

    registrations = list(
        SessionRegistration.objects.select_for_update(of=("self",))
        .filter(
            session=session,
            status__in=(SessionRegistration.Status.BOOKED, SessionRegistration.Status.WAITLISTED),
        )
        .select_related("client", "session__establishment")
    )
    for registration in registrations:
        cancel_booking_reminders(registration)
        queue_booking_event(
            registration,
            NotificationEventType.BOOKING_CANCELLED,
            occurrence=f"session-cancelled:{session.updated_at.isoformat()}",
        )
    return session


@transaction.atomic
def mark_session_attendance(*, registration, actor, attended, general_attendance=None):
    session = TrainingSession.objects.select_for_update().get(pk=registration.session_id)
    if not has_training_permission(
        actor,
        session.establishment,
        "manage_training_session",
    ):
        raise ValidationError({"permission": "Mise à jour des présences non autorisée."})
    if registration.status not in (
        SessionRegistration.Status.BOOKED,
        SessionRegistration.Status.ATTENDED,
        SessionRegistration.Status.NO_SHOW,
    ):
        raise ValidationError({"registration": "Une inscription de liste d'attente ne peut pas être marquée présente."})
    registration.status = (
        SessionRegistration.Status.ATTENDED
        if attended
        else SessionRegistration.Status.NO_SHOW
    )
    if general_attendance:
        if (
            general_attendance.client_id != registration.client_id
            or general_attendance.establishment_id != session.establishment_id
        ):
            raise ValidationError({"attendance_id": "La présence générale ne correspond pas au participant."})
        registration.attendance = general_attendance
    registration.save(update_fields=["status", "attendance"])
    return registration
