import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from hashlib import sha256
import json
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from clients.models import Client, ClientEstablishment
from establishments.models import Establishment
from subscriptions.models import (
    Subscription,
    SubscriptionEstablishment,
)
from subscriptions.services import establishment_today, subscription_for_access

from .models import (
    AccessAttempt,
    AccessPolicy,
    Attendance,
    AttendanceEvent,
)
from .permissions import has_attendance_permission


ACCESS_MESSAGES = {
    AccessAttempt.Reason.ACCESS_GRANTED: "Accès autorisé : abonnement valide.",
    AccessAttempt.Reason.EXCEPTIONAL_ACCESS: "Accès exceptionnel autorisé.",
    AccessAttempt.Reason.CLIENT_NOT_FOUND: "Membre introuvable dans cet établissement.",
    AccessAttempt.Reason.CLIENT_NOT_ASSIGNED: "Ce membre n'est pas rattaché à cet établissement.",
    AccessAttempt.Reason.CLIENT_INACTIVE: "Le compte de ce membre est inactif.",
    AccessAttempt.Reason.CLIENT_BLOCKED: "Accès refusé : le compte de ce membre est bloqué.",
    AccessAttempt.Reason.ORGANIZATION_INACTIVE: "Accès refusé : l'organisation est désactivée.",
    AccessAttempt.Reason.ESTABLISHMENT_INACTIVE: "Accès refusé : l'établissement est désactivé.",
    AccessAttempt.Reason.NO_SUBSCRIPTION: "Accès refusé : aucun abonnement valide ne permet l'accès.",
    AccessAttempt.Reason.SUBSCRIPTION_EXPIRED: "Accès refusé : l'abonnement est expiré.",
    AccessAttempt.Reason.SUBSCRIPTION_PAUSED: "Accès refusé : l'abonnement est en pause.",
    AccessAttempt.Reason.SUBSCRIPTION_SUSPENDED: "Accès refusé : l'abonnement est suspendu.",
    AccessAttempt.Reason.SUBSCRIPTION_NOT_STARTED: "Accès refusé : l'abonnement n'a pas encore commencé.",
    AccessAttempt.Reason.SUBSCRIPTION_CANCELLED: "Accès refusé : l'abonnement est annulé.",
    AccessAttempt.Reason.ESTABLISHMENT_NOT_AUTHORIZED: "Aucun abonnement n'autorise l'accès à cet établissement.",
    AccessAttempt.Reason.ALREADY_PRESENT: "Ce membre possède déjà une présence ouverte.",
    AccessAttempt.Reason.MULTIPLE_DAILY_ENTRIES_DISABLED: "Une autre entrée a déjà été enregistrée aujourd'hui.",
    AccessAttempt.Reason.ENTRY_COOLDOWN: "Le délai minimal entre deux entrées n'est pas écoulé.",
    AccessAttempt.Reason.OUTSIDE_OPENING_HOURS: "L'accès est demandé en dehors des heures autorisées.",
    AccessAttempt.Reason.EXCEPTIONAL_ACCESS_DISABLED: "Les accès exceptionnels ne sont pas activés dans cet établissement.",
    AccessAttempt.Reason.EXCEPTIONAL_PERMISSION_REQUIRED: "Vous n'êtes pas autorisé à accorder un accès exceptionnel.",
    AccessAttempt.Reason.EXCEPTIONAL_REASON_REQUIRED: "Un motif est obligatoire pour un accès exceptionnel.",
    AccessAttempt.Reason.CONFIGURATION_ERROR: "Le contrôle d'accès est indisponible en raison d'une configuration invalide.",
}


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool
    reason: str
    message: str
    subscription: Subscription | None = None


@dataclass(frozen=True)
class EntryResult:
    allowed: bool
    attendance: Attendance | None
    attempt: AccessAttempt
    idempotent_replay: bool = False


def _require_permission(actor, establishment, codename):
    if not has_attendance_permission(actor, establishment, codename):
        raise ValidationError(
            {"permission": "Vous n'êtes pas autorisé à effectuer cette opération."}
        )


def _policy_for(establishment, *, lock=False):
    policy, _ = AccessPolicy.objects.get_or_create(
        establishment=establishment
    )
    if lock:
        policy = AccessPolicy.objects.select_for_update().get(pk=policy.pk)
    return policy


def _timezone_for(establishment):
    name = getattr(
        getattr(establishment, "settings", None),
        "timezone",
        timezone.get_current_timezone_name(),
    )
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, TypeError) as exc:
        raise ValidationError(
            {"timezone": "Le fuseau horaire de l'établissement est invalide."}
        ) from exc


def _local_moment(establishment, moment=None):
    moment = moment or timezone.now()
    if timezone.is_naive(moment):
        raise ValidationError({"datetime": "La date et l'heure doivent inclure un fuseau horaire."})
    return moment.astimezone(_timezone_for(establishment))


def _local_day_bounds(establishment, local_date):
    local_timezone = _timezone_for(establishment)
    start = datetime.combine(local_date, time.min, tzinfo=local_timezone)
    end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=local_timezone)
    return start, end


def _subscription_denial_reason(client, establishment, today):
    subscriptions = Subscription.objects.filter(
        organization_id=establishment.organization_id,
        client=client,
    ).order_by("-start_date", "-subscribed_at")
    if not subscriptions.exists():
        return AccessAttempt.Reason.NO_SUBSCRIPTION

    authorized = SubscriptionEstablishment.objects.filter(
        subscription__in=subscriptions,
        establishment=establishment,
        is_active=True,
    ).exists()
    if not authorized:
        any_authorization = SubscriptionEstablishment.objects.filter(
            subscription__in=subscriptions,
        ).exists()
        return (
            AccessAttempt.Reason.ESTABLISHMENT_NOT_AUTHORIZED
            if any_authorization
            else AccessAttempt.Reason.NO_SUBSCRIPTION
        )

    candidates = subscriptions.filter(
        establishment_access__establishment=establishment,
    ).distinct()
    for subscription in candidates:
        if subscription.pauses.filter(
            actual_resume_date__isnull=True,
            closed_at__isnull=True,
        ).exists():
            return AccessAttempt.Reason.SUBSCRIPTION_PAUSED
        if subscription.status == Subscription.Status.PAUSED:
            return AccessAttempt.Reason.SUBSCRIPTION_PAUSED
        if subscription.status == Subscription.Status.SUSPENDED:
            return AccessAttempt.Reason.SUBSCRIPTION_SUSPENDED
        if subscription.status == Subscription.Status.CANCELLED:
            return AccessAttempt.Reason.SUBSCRIPTION_CANCELLED
        if (
            subscription.status == Subscription.Status.EXPIRED
            or subscription.end_date < today
        ):
            return AccessAttempt.Reason.SUBSCRIPTION_EXPIRED
        if (
            subscription.status == Subscription.Status.SCHEDULED
            or subscription.start_date > today
        ):
            return AccessAttempt.Reason.SUBSCRIPTION_NOT_STARTED
    return AccessAttempt.Reason.NO_SUBSCRIPTION


class AccessControlService:
    @classmethod
    def evaluate(
        cls,
        *,
        client,
        establishment,
        policy,
        moment,
        check_presence=True,
        check_frequency=True,
        lock_subscription=False,
    ):
        organization = establishment.organization
        if not establishment.is_active:
            return cls._denied(AccessAttempt.Reason.ESTABLISHMENT_INACTIVE)
        if not organization.is_active:
            return cls._denied(AccessAttempt.Reason.ORGANIZATION_INACTIVE)
        if client.organization_id != organization.pk:
            return cls._denied(AccessAttempt.Reason.CLIENT_NOT_FOUND)
        if client.status == Client.Status.BLOCKED:
            return cls._denied(AccessAttempt.Reason.CLIENT_BLOCKED)
        if client.status != Client.Status.ACTIVE:
            return cls._denied(AccessAttempt.Reason.CLIENT_INACTIVE)

        subscription_link = SubscriptionEstablishment.objects.filter(
            subscription__client=client,
            subscription__organization_id=organization.pk,
            establishment=establishment,
            is_active=True,
        ).exists()
        client_link = ClientEstablishment.objects.filter(
            client=client,
            establishment=establishment,
            is_active=True,
        ).exists()
        if not client_link and not subscription_link:
            return cls._denied(AccessAttempt.Reason.CLIENT_NOT_ASSIGNED)

        try:
            local_moment = _local_moment(establishment, moment)
            today = establishment_today(establishment, moment)
        except ValidationError:
            return cls._denied(AccessAttempt.Reason.CONFIGURATION_ERROR)

        subscription = subscription_for_access(
            client,
            establishment,
            on_date=today,
            for_update=lock_subscription,
        )
        if subscription is None:
            reason = _subscription_denial_reason(client, establishment, today)
            return cls._denied(reason)

        if policy.enforce_opening_hours:
            if policy.opening_time is None or policy.closing_time is None:
                return cls._denied(AccessAttempt.Reason.CONFIGURATION_ERROR)
            current_time = local_moment.time().replace(tzinfo=None)
            if policy.opening_time <= policy.closing_time:
                within_hours = policy.opening_time <= current_time < policy.closing_time
            else:
                within_hours = (
                    current_time >= policy.opening_time
                    or current_time < policy.closing_time
                )
            if not within_hours:
                return cls._denied(AccessAttempt.Reason.OUTSIDE_OPENING_HOURS)

        if check_presence and Attendance.objects.filter(
            client=client,
            establishment=establishment,
            status=Attendance.Status.PRESENT,
        ).exists():
            return cls._denied(AccessAttempt.Reason.ALREADY_PRESENT)

        if check_frequency:
            if not policy.allow_multiple_daily_entries:
                day_start, day_end = _local_day_bounds(establishment, local_moment.date())
                if Attendance.objects.filter(
                    client=client,
                    establishment=establishment,
                    checked_in_at__gte=day_start,
                    checked_in_at__lt=day_end,
                ).exclude(status=Attendance.Status.CANCELLED).exists():
                    return cls._denied(
                        AccessAttempt.Reason.MULTIPLE_DAILY_ENTRIES_DISABLED
                    )

            if policy.minimum_minutes_between_entries:
                last_exit = (
                    Attendance.objects.filter(
                        client=client,
                        establishment=establishment,
                        status=Attendance.Status.COMPLETED,
                        checked_out_at__isnull=False,
                    )
                    .order_by("-checked_out_at")
                    .values_list("checked_out_at", flat=True)
                    .first()
                )
                if last_exit and local_moment < (
                    last_exit.astimezone(local_moment.tzinfo)
                    + timedelta(minutes=policy.minimum_minutes_between_entries)
                ):
                    return cls._denied(AccessAttempt.Reason.ENTRY_COOLDOWN)

        return AccessDecision(
            allowed=True,
            reason=AccessAttempt.Reason.ACCESS_GRANTED,
            message=ACCESS_MESSAGES[AccessAttempt.Reason.ACCESS_GRANTED],
            subscription=subscription,
        )

    @staticmethod
    def _denied(reason):
        return AccessDecision(
            allowed=False,
            reason=reason,
            message=ACCESS_MESSAGES[reason],
        )


def _attempt_payload_matches(
    attempt,
    *,
    client_id,
    method,
    attempt_type,
    exceptional,
    request_fingerprint,
):
    return (
        attempt.client_id == client_id
        and attempt.method == method
        and attempt.attempt_type == attempt_type
        and attempt.is_exceptional == exceptional
        and attempt.metadata.get("request_fingerprint") == request_fingerprint
    )


def _existing_idempotent_attempt(
    establishment,
    key,
    *,
    client_id,
    method,
    attempt_type,
    exceptional,
    request_fingerprint,
):
    if not key:
        return None
    existing = AccessAttempt.objects.select_for_update().filter(
        establishment=establishment,
        idempotency_key=key,
    ).first()
    if existing is None:
        return None
    if not _attempt_payload_matches(
        existing,
        client_id=client_id,
        method=method,
        attempt_type=attempt_type,
        exceptional=exceptional,
        request_fingerprint=request_fingerprint,
    ):
        raise ValidationError(
            {"idempotency_key": "Cette clé a déjà été utilisée pour une autre opération."}
        )
    return existing


def _record_attempt(
    *,
    establishment,
    client,
    actor,
    method,
    attempt_type,
    decision,
    attendance=None,
    exceptional=False,
    idempotency_key=None,
    request_fingerprint=None,
):
    try:
        with transaction.atomic():
            return AccessAttempt.objects.create(
                organization=establishment.organization,
                establishment=establishment,
                client=client,
                attendance=attendance,
                actor=actor,
                method=method,
                attempt_type=attempt_type,
                result=(
                    AccessAttempt.Result.ALLOWED
                    if decision.allowed
                    else AccessAttempt.Result.DENIED
                ),
                reason=decision.reason,
                message=decision.message,
                is_exceptional=exceptional,
                idempotency_key=idempotency_key or None,
                metadata=(
                    {"request_fingerprint": request_fingerprint}
                    if request_fingerprint
                    else {}
                ),
            )
    except IntegrityError as exc:
        if idempotency_key:
            existing = AccessAttempt.objects.filter(
                establishment=establishment,
                idempotency_key=idempotency_key,
            ).first()
            if existing and _attempt_payload_matches(
                existing,
                client_id=getattr(client, "pk", None),
                method=method,
                attempt_type=attempt_type,
                exceptional=exceptional,
                request_fingerprint=request_fingerprint,
            ):
                return existing
        raise ValidationError(
            {"idempotency_key": "Cette tentative existe déjà ou sa clé est invalide."}
        ) from exc


def _result_from_attempt(attempt, *, replay=False):
    return EntryResult(
        allowed=attempt.result == AccessAttempt.Result.ALLOWED,
        attendance=attempt.attendance,
        attempt=attempt,
        idempotent_replay=replay,
    )


def _get_establishment(establishment_id):
    try:
        return Establishment.objects.select_related(
            "organization",
            "settings",
        ).get(pk=establishment_id)
    except Establishment.DoesNotExist as exc:
        raise ValidationError({"establishment_id": "Établissement introuvable."}) from exc


def _get_client(client_id, establishment):
    try:
        client_uuid = uuid.UUID(str(client_id))
    except (TypeError, ValueError, AttributeError):
        return None
    return Client.objects.filter(
        pk=client_uuid,
        organization_id=establishment.organization_id,
    ).first()


def _entry_decision(
    *,
    client,
    establishment,
    policy,
    moment,
    exceptional,
    reason,
    actor,
):
    if exceptional:
        if not policy.allow_exceptional_entries:
            return AccessControlService._denied(
                AccessAttempt.Reason.EXCEPTIONAL_ACCESS_DISABLED
            )
        if not has_attendance_permission(actor, establishment, "allow_exceptional_entry"):
            return AccessControlService._denied(
                AccessAttempt.Reason.EXCEPTIONAL_PERMISSION_REQUIRED
            )
        if policy.exceptional_reason_required and not reason.strip():
            return AccessControlService._denied(
                AccessAttempt.Reason.EXCEPTIONAL_REASON_REQUIRED
            )

    decision = AccessControlService.evaluate(
        client=client,
        establishment=establishment,
        policy=policy,
        moment=moment,
        lock_subscription=True,
    )
    if not exceptional:
        return decision
    if decision.allowed:
        return AccessDecision(
            allowed=True,
            reason=AccessAttempt.Reason.EXCEPTIONAL_ACCESS,
            message=ACCESS_MESSAGES[AccessAttempt.Reason.EXCEPTIONAL_ACCESS],
            subscription=decision.subscription,
        )

    overridable_reasons = {
        AccessAttempt.Reason.NO_SUBSCRIPTION,
        AccessAttempt.Reason.SUBSCRIPTION_EXPIRED,
        AccessAttempt.Reason.SUBSCRIPTION_PAUSED,
        AccessAttempt.Reason.SUBSCRIPTION_SUSPENDED,
        AccessAttempt.Reason.SUBSCRIPTION_NOT_STARTED,
        AccessAttempt.Reason.SUBSCRIPTION_CANCELLED,
        AccessAttempt.Reason.ESTABLISHMENT_NOT_AUTHORIZED,
    }
    if decision.reason not in overridable_reasons:
        return decision
    return AccessDecision(
        allowed=True,
        reason=AccessAttempt.Reason.EXCEPTIONAL_ACCESS,
        message=ACCESS_MESSAGES[AccessAttempt.Reason.EXCEPTIONAL_ACCESS],
    )


@transaction.atomic
def check_access(
    *,
    establishment_id,
    client_id,
    actor,
    method=Attendance.EntryMethod.MANUAL,
    moment=None,
):
    establishment = _get_establishment(establishment_id)
    _require_permission(actor, establishment, "check_attendance_access")
    client = _get_client(client_id, establishment)
    if client:
        client = Client.objects.select_for_update().get(pk=client.pk)
    policy = _policy_for(establishment, lock=bool(client))
    if client is None:
        decision = AccessControlService._denied(
            AccessAttempt.Reason.CLIENT_NOT_FOUND
        )
    else:
        decision = AccessControlService.evaluate(
            client=client,
            establishment=establishment,
            policy=policy,
            moment=moment or timezone.now(),
        )
    return _record_attempt(
        establishment=establishment,
        client=client,
        actor=actor,
        method=method,
        attempt_type=AccessAttempt.AttemptType.CHECK,
        decision=decision,
    )


@transaction.atomic
def register_entry(
    *,
    establishment_id,
    client_id,
    actor,
    idempotency_key,
    method=Attendance.EntryMethod.MANUAL,
    exceptional=False,
    exceptional_reason="",
    comment="",
    moment=None,
):
    establishment = _get_establishment(establishment_id)
    _require_permission(actor, establishment, "register_attendance_entry")
    key = (idempotency_key or "").strip()
    if not key:
        raise ValidationError({"idempotency_key": "Une clé d'idempotence est obligatoire pour enregistrer une entrée."})
    client = _get_client(client_id, establishment)
    attempt_type = (
        AccessAttempt.AttemptType.EXCEPTIONAL_ENTRY
        if exceptional
        else AccessAttempt.AttemptType.ENTRY
    )
    request_fingerprint = sha256(
        json.dumps(
            {
                "establishment_id": str(establishment.pk),
                "client_id": str(client.pk) if client else str(client_id),
                "method": method,
                "attempt_type": attempt_type,
                "exceptional": exceptional,
                "exceptional_reason": exceptional_reason.strip(),
                "comment": comment.strip(),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    if client:
        client = Client.objects.select_for_update().get(pk=client.pk)
    existing = _existing_idempotent_attempt(
        establishment,
        key,
        client_id=getattr(client, "pk", None),
        method=method,
        attempt_type=attempt_type,
        exceptional=exceptional,
        request_fingerprint=request_fingerprint,
    )
    if existing:
        return _result_from_attempt(existing, replay=True)

    policy = _policy_for(establishment, lock=bool(client))
    if client is None:
        decision = AccessControlService._denied(
            AccessAttempt.Reason.CLIENT_NOT_FOUND
        )
    else:
        decision = _entry_decision(
            client=client,
            establishment=establishment,
            policy=policy,
            moment=moment or timezone.now(),
            exceptional=exceptional,
            reason=exceptional_reason,
            actor=actor,
        )

    attendance = None
    if decision.allowed:
        attendance = Attendance(
            organization=establishment.organization,
            establishment=establishment,
            client=client,
            subscription=decision.subscription,
            checked_in_at=moment or timezone.now(),
            status=Attendance.Status.PRESENT,
            entry_method=method,
            entry_agent=actor,
            is_exceptional=exceptional,
            exceptional_reason=exceptional_reason.strip() if exceptional else "",
            comment=comment.strip(),
        )
        try:
            with transaction.atomic():
                attendance.save()
        except IntegrityError:
            decision = AccessControlService._denied(
                AccessAttempt.Reason.ALREADY_PRESENT
            )
            attendance = None

    attempt = _record_attempt(
        establishment=establishment,
        client=client,
        actor=actor,
        method=method,
        attempt_type=attempt_type,
        decision=decision,
        attendance=attendance,
        exceptional=exceptional,
        idempotency_key=key,
        request_fingerprint=request_fingerprint,
    )
    if attendance and attempt.attendance_id == attendance.pk:
        AttendanceEvent.objects.create(
            attendance=attendance,
            event_type=AttendanceEvent.Type.ENTRY_REGISTERED,
            actor=actor,
            new_values={
                "status": attendance.status,
                "checked_in_at": attendance.checked_in_at.isoformat(),
                "is_exceptional": attendance.is_exceptional,
                "entry_method": attendance.entry_method,
            },
            reason=exceptional_reason.strip() if exceptional else "",
        )
    return _result_from_attempt(attempt)


@transaction.atomic
def register_exit(*, establishment_id, client_id, actor, moment=None):
    establishment = _get_establishment(establishment_id)
    _require_permission(actor, establishment, "register_attendance_exit")
    client = _get_client(client_id, establishment)
    if client is None:
        raise ValidationError({"client_id": "Membre introuvable dans cet établissement."})
    client = Client.objects.select_for_update().get(pk=client.pk)
    attendance = (
        Attendance.objects.select_for_update(of=("self",))
        .filter(
            establishment=establishment,
            client=client,
            status=Attendance.Status.PRESENT,
        )
        .first()
    )
    if attendance is None:
        raise ValidationError({"attendance": "Aucune présence ouverte n'existe pour ce membre dans cet établissement."})
    exited_at = moment or timezone.now()
    if timezone.is_naive(exited_at):
        raise ValidationError({"checked_out_at": "La date de sortie doit inclure un fuseau horaire."})
    if exited_at < attendance.checked_in_at:
        raise ValidationError({"checked_out_at": "La sortie ne peut pas précéder l'entrée."})
    old_values = {"status": attendance.status, "checked_out_at": None}
    attendance.checked_out_at = exited_at
    attendance.status = Attendance.Status.COMPLETED
    attendance.exit_agent = actor
    attendance.save(
        update_fields=["checked_out_at", "status", "exit_agent", "updated_at"]
    )
    AttendanceEvent.objects.create(
        attendance=attendance,
        event_type=AttendanceEvent.Type.EXIT_REGISTERED,
        actor=actor,
        old_values=old_values,
        new_values={
            "status": attendance.status,
            "checked_out_at": exited_at.isoformat(),
        },
    )
    return attendance


@transaction.atomic
def correct_attendance(*, attendance_id, corrected_exit_at, reason, actor):
    attendance = (
        Attendance.objects.select_for_update(of=("self",))
        .select_related("establishment")
        .get(pk=attendance_id)
    )
    _require_permission(actor, attendance.establishment, "correct_attendance")
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Un motif est obligatoire pour corriger une présence."})
    if attendance.status == Attendance.Status.CANCELLED:
        raise ValidationError({"status": "Une présence annulée ne peut pas être corrigée."})
    if timezone.is_naive(corrected_exit_at):
        raise ValidationError({"checked_out_at": "La date de sortie doit inclure un fuseau horaire."})
    if corrected_exit_at > timezone.now():
        raise ValidationError({"checked_out_at": "Une sortie corrigée ne peut pas être dans le futur."})
    if corrected_exit_at < attendance.checked_in_at:
        raise ValidationError({"checked_out_at": "La sortie ne peut pas précéder l'entrée."})

    old_values = {
        "status": attendance.status,
        "checked_out_at": (
            attendance.checked_out_at.isoformat()
            if attendance.checked_out_at
            else None
        ),
    }
    attendance.checked_out_at = corrected_exit_at
    attendance.status = Attendance.Status.COMPLETED
    attendance.exit_agent = actor
    attendance.save(
        update_fields=["checked_out_at", "status", "exit_agent", "updated_at"]
    )
    AttendanceEvent.objects.create(
        attendance=attendance,
        event_type=AttendanceEvent.Type.ATTENDANCE_CORRECTED,
        actor=actor,
        old_values=old_values,
        new_values={
            "status": attendance.status,
            "checked_out_at": corrected_exit_at.isoformat(),
        },
        reason=reason,
    )
    return attendance


@transaction.atomic
def cancel_attendance(*, attendance_id, reason, actor):
    attendance = (
        Attendance.objects.select_for_update(of=("self",))
        .select_related("establishment")
        .get(pk=attendance_id)
    )
    _require_permission(actor, attendance.establishment, "cancel_attendance")
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Un motif est obligatoire pour annuler une entrée."})
    if attendance.status != Attendance.Status.PRESENT:
        raise ValidationError({"status": "Seule une présence ouverte peut être annulée."})
    old_values = {"status": attendance.status}
    attendance.status = Attendance.Status.CANCELLED
    attendance.save(update_fields=["status", "updated_at"])
    AttendanceEvent.objects.create(
        attendance=attendance,
        event_type=AttendanceEvent.Type.ENTRY_CANCELLED,
        actor=actor,
        old_values=old_values,
        new_values={"status": attendance.status},
        reason=reason,
    )
    return attendance
