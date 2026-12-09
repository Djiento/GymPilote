from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.db.models.functions import ExtractHour, TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from clients.models import Client, ClientEstablishment
from establishments.models import EstablishmentSettings
from subscriptions.models import SubscriptionEstablishment

from .models import AccessAttempt, AccessPolicy, Attendance


def _timezone_groups(establishments):
    groups = defaultdict(list)
    for establishment in establishments.select_related("settings"):
        try:
            name = establishment.settings.timezone
        except EstablishmentSettings.DoesNotExist:
            name = settings.TIME_ZONE
        try:
            zone = ZoneInfo(name)
        except (ZoneInfoNotFoundError, TypeError) as exc:
            raise ValidationError(
                {"timezone": f"Fuseau horaire invalide pour {establishment.name}."}
            ) from exc
        groups[name, zone].append(establishment.pk)
    return groups


def _local_bounds(zone, start_date=None, end_date=None):
    bounds = {}
    if start_date is not None:
        bounds["start"] = datetime.combine(start_date, time.min, tzinfo=zone)
    if end_date is not None:
        bounds["end"] = datetime.combine(
            end_date + timedelta(days=1),
            time.min,
            tzinfo=zone,
        )
    return bounds


def _date_range_q(field, groups, start_date, end_date):
    if start_date is None and end_date is None:
        return Q()
    query = Q()
    for group_key, establishment_ids in groups.items():
        zone = group_key[1]
        filters = {"establishment_id__in": establishment_ids}
        bounds = _local_bounds(zone, start_date, end_date)
        if "start" in bounds:
            filters[f"{field}__gte"] = bounds["start"]
        if "end" in bounds:
            filters[f"{field}__lt"] = bounds["end"]
        query |= Q(**filters)
    return query


def filter_attempt_period(queryset, establishments, start_date, end_date):
    groups = _timezone_groups(establishments)
    if start_date or end_date:
        queryset = queryset.filter(
            _date_range_q("attempted_at", groups, start_date, end_date)
        )
    return queryset


def filter_attendance_period(queryset, establishments, start_date, end_date):
    groups = _timezone_groups(establishments)
    if start_date or end_date:
        queryset = queryset.filter(
            _date_range_q("checked_in_at", groups, start_date, end_date)
        )
    return queryset


def currently_present(establishments):
    return (
        Attendance.objects.filter(
            establishment__in=establishments,
            status=Attendance.Status.PRESENT,
        )
        .select_related("client", "establishment", "entry_agent")
        .order_by("checked_in_at")
    )


def attendance_anomalies(
    establishments,
    *,
    moment=None,
    start_date=None,
    end_date=None,
):
    moment = moment or timezone.now()
    policy_map = {
        policy.establishment_id: policy
        for policy in AccessPolicy.objects.filter(establishment__in=establishments)
    }
    default_minutes = AccessPolicy._meta.get_field("max_presence_minutes").get_default()
    thresholds = [
        policy.max_presence_minutes if policy else default_minutes
        for policy in policy_map.values()
    ]
    thresholds.extend(
        [default_minutes]
        if establishments.exclude(pk__in=policy_map).exists()
        else []
    )
    thresholds = [value for value in thresholds if value is not None]
    if not thresholds:
        return []

    earliest_cutoff = moment - timedelta(minutes=min(thresholds))
    candidates = currently_present(establishments).filter(
        checked_in_at__lte=earliest_cutoff
    )
    if start_date or end_date:
        candidates = filter_attendance_period(
            candidates,
            establishments,
            start_date,
            end_date,
        )
    anomalies = []
    for attendance in candidates:
        policy = policy_map.get(attendance.establishment_id)
        threshold = (
            policy.max_presence_minutes
            if policy
            else default_minutes
        )
        if threshold is None:
            continue
        elapsed = moment - attendance.checked_in_at
        if elapsed < timedelta(minutes=threshold):
            continue
        anomalies.append(
            {
                "attendance": attendance,
                "reason": (
                    "EXIT_NOT_RECORDED"
                    if not policy or policy.require_exit_recording
                    else "PRESENCE_EXCEEDS_EXPECTED_DURATION"
                ),
                "max_presence_minutes": threshold,
                "elapsed_seconds": int(elapsed.total_seconds()),
            }
        )
    return anomalies


def attendance_dashboard(establishments, *, moment=None):
    moment = moment or timezone.now()
    groups = _timezone_groups(establishments)
    scoped_ids = [pk for ids in groups.values() for pk in ids]
    attendance_qs = Attendance.objects.filter(establishment_id__in=scoped_ids)
    attempts_qs = AccessAttempt.objects.filter(establishment_id__in=scoped_ids)
    totals = {
        "currently_present": currently_present(establishments).count(),
        "entries_today": 0,
        "exits_today": 0,
        "visits_today": 0,
        "unique_members_today": set(),
        "denied_access_today": 0,
        "exceptional_entries_today": 0,
        "establishments": [],
    }
    for (name, zone), establishment_ids in groups.items():
        local_today = timezone.localdate(moment, timezone=zone)
        bounds = _local_bounds(zone, local_today, local_today)
        day_entries = attendance_qs.filter(
            establishment_id__in=establishment_ids,
            checked_in_at__gte=bounds["start"],
            checked_in_at__lt=bounds["end"],
        ).exclude(status=Attendance.Status.CANCELLED)
        entry_data = {
            row["establishment_id"]: row
            for row in day_entries.values("establishment_id").annotate(
                visits=Count("pk"),
                exceptional=Count("pk", filter=Q(is_exceptional=True)),
            )
        }
        exit_data = {
            row["establishment_id"]: row["exits"]
            for row in attendance_qs.filter(
                establishment_id__in=establishment_ids,
                checked_out_at__gte=bounds["start"],
                checked_out_at__lt=bounds["end"],
                status=Attendance.Status.COMPLETED,
            )
            .values("establishment_id")
            .annotate(exits=Count("pk"))
        }
        denied_data = {
            row["establishment_id"]: row["denied"]
            for row in attempts_qs.filter(
                establishment_id__in=establishment_ids,
                attempted_at__gte=bounds["start"],
                attempted_at__lt=bounds["end"],
                result=AccessAttempt.Result.DENIED,
            )
            .values("establishment_id")
            .annotate(denied=Count("pk"))
        }
        totals["entries_today"] += sum(row["visits"] for row in entry_data.values())
        totals["visits_today"] += sum(row["visits"] for row in entry_data.values())
        totals["unique_members_today"].update(
            day_entries.values_list("client_id", flat=True).distinct()
        )
        for establishment_id in establishment_ids:
            establishment_data = entry_data.get(
                establishment_id,
                {"visits": 0, "exceptional": 0},
            )
            exits = exit_data.get(establishment_id, 0)
            denied = denied_data.get(establishment_id, 0)
            totals["exits_today"] += exits
            totals["denied_access_today"] += denied
            totals["exceptional_entries_today"] += establishment_data["exceptional"]
            totals["establishments"].append(
                {
                    "establishment_id": str(establishment_id),
                    "timezone": name,
                    "entries_today": establishment_data["visits"],
                    "exits_today": exits,
                    "denied_access_today": denied,
                    "exceptional_entries_today": establishment_data["exceptional"],
                }
            )
    totals["unique_members_today"] = len(totals["unique_members_today"])
    totals["anomalies"] = len(attendance_anomalies(establishments, moment=moment))
    return totals


def attendance_report(
    establishments,
    *,
    start_date=None,
    end_date=None,
    establishment_id=None,
    client_id=None,
    status=None,
    entry_method=None,
    exceptional=None,
):
    selected_establishments = establishments
    if establishment_id:
        selected_establishments = establishments.filter(pk=establishment_id)
    groups = _timezone_groups(selected_establishments)
    scoped_ids = [pk for ids in groups.values() for pk in ids]
    visits = Attendance.objects.filter(establishment_id__in=scoped_ids)
    attempts = AccessAttempt.objects.filter(establishment_id__in=scoped_ids)
    visits = visits.exclude(status=Attendance.Status.CANCELLED)
    if start_date or end_date:
        visits = visits.filter(_date_range_q("checked_in_at", groups, start_date, end_date))
        attempts = attempts.filter(
            _date_range_q("attempted_at", groups, start_date, end_date)
        )
    if client_id:
        visits = visits.filter(client_id=client_id)
        attempts = attempts.filter(client_id=client_id)
    if status:
        visits = visits.filter(status=status)
    if entry_method:
        visits = visits.filter(entry_method=entry_method)
        attempts = attempts.filter(method=entry_method)
    if exceptional is not None:
        visits = visits.filter(is_exceptional=exceptional)
        attempts = attempts.filter(is_exceptional=exceptional)

    totals = visits.aggregate(
        visits=Count("pk"),
        unique_members=Count("client_id", distinct=True),
        currently_present=Count(
            "pk",
            filter=Q(status=Attendance.Status.PRESENT),
        ),
    )
    average_duration = visits.filter(
        status=Attendance.Status.COMPLETED,
        checked_out_at__isnull=False,
    ).aggregate(
        duration=Avg(
            ExpressionWrapper(
                F("checked_out_at") - F("checked_in_at"),
                output_field=DurationField(),
            )
        )
    )["duration"]

    daily = []
    weekly = []
    monthly = []
    peak_hours = []
    for group_key, establishment_ids in groups.items():
        zone = group_key[1]
        local_visits = visits.filter(establishment_id__in=establishment_ids)
        for truncation, target in (
            (TruncDate("checked_in_at", tzinfo=zone), daily),
            (TruncWeek("checked_in_at", tzinfo=zone), weekly),
            (TruncMonth("checked_in_at", tzinfo=zone), monthly),
        ):
            target.extend(
                local_visits.annotate(period=truncation)
                .values("establishment_id", "period")
                .annotate(
                    visits=Count("pk"),
                    unique_members=Count("client_id", distinct=True),
                )
                .order_by("period", "establishment_id")
            )
        peak_hours.extend(
            local_visits.annotate(hour=ExtractHour("checked_in_at", tzinfo=zone))
            .values("establishment_id", "hour")
            .annotate(visits=Count("pk"))
            .order_by("hour", "establishment_id")
        )

    attempts_total = attempts.count()
    denied = attempts.filter(result=AccessAttempt.Result.DENIED).count()
    by_establishment = list(
        visits.values("establishment_id", "establishment__name")
        .annotate(
            visits=Count("pk"),
            unique_members=Count("client_id", distinct=True),
        )
        .order_by("establishment__name")
    )
    result = {
        **totals,
        "average_visit_seconds": (
            average_duration.total_seconds() if average_duration else None
        ),
        "access_attempts": attempts_total,
        "denied_access_attempts": denied,
        "denied_access_rate": denied / attempts_total if attempts_total else 0,
        "exceptional_entries": visits.filter(is_exceptional=True).count(),
        "by_establishment": by_establishment,
        "daily": daily,
        "weekly": weekly,
        "monthly": monthly,
        "peak_hours": peak_hours,
    }
    if start_date is not None and end_date is not None:
        period_length = end_date - start_date + timedelta(days=1)
        previous_start = start_date - period_length
        previous_end = start_date - timedelta(days=1)
        previous = Attendance.objects.filter(
            establishment_id__in=scoped_ids,
        ).exclude(status=Attendance.Status.CANCELLED)
        if client_id:
            previous = previous.filter(client_id=client_id)
        if status:
            previous = previous.filter(status=status)
        if entry_method:
            previous = previous.filter(entry_method=entry_method)
        if exceptional is not None:
            previous = previous.filter(is_exceptional=exceptional)
        previous = previous.filter(
            _date_range_q(
                "checked_in_at",
                groups,
                previous_start,
                previous_end,
            )
        ).aggregate(
            visits=Count("pk"),
            unique_members=Count("client_id", distinct=True),
        )
        result["previous_period"] = {
            "start_date": previous_start,
            "end_date": previous_end,
            **previous,
            "visit_difference": totals["visits"] - previous["visits"],
            "unique_member_difference": (
                totals["unique_members"] - previous["unique_members"]
            ),
        }
    return result


def peak_hour_report(establishments, *, start_date=None, end_date=None):
    groups = _timezone_groups(establishments)
    records = []
    for group_key, establishment_ids in groups.items():
        zone = group_key[1]
        queryset = Attendance.objects.filter(
            establishment_id__in=establishment_ids,
        ).exclude(status=Attendance.Status.CANCELLED)
        if start_date or end_date:
            queryset = queryset.filter(
                _date_range_q(
                    "checked_in_at",
                    {(None, zone): establishment_ids},
                    start_date,
                    end_date,
                )
            )
        records.extend(
            queryset.annotate(hour=ExtractHour("checked_in_at", tzinfo=zone))
            .values("hour")
            .annotate(visits=Count("pk"))
            .order_by("hour")
        )
    combined = defaultdict(int)
    for record in records:
        combined[record["hour"]] += record["visits"]
    return [
        {"hour": hour, "visits": visits}
        for hour, visits in sorted(combined.items())
    ]


def search_members(establishment, query, *, limit=20):
    query = query.strip()
    if len(query) < 2:
        raise ValidationError({"q": "Saisissez au moins deux caractères."})
    client_ids = ClientEstablishment.objects.filter(
        establishment=establishment,
        is_active=True,
    ).values_list("client_id", flat=True)
    subscription_client_ids = SubscriptionEstablishment.objects.filter(
        establishment=establishment,
        is_active=True,
        subscription__organization_id=establishment.organization_id,
    ).values_list("subscription__client_id", flat=True)
    clients = (
        Client.objects.filter(
            Q(pk__in=client_ids) | Q(pk__in=subscription_client_ids),
            organization_id=establishment.organization_id,
        )
        .filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(phone__icontains=query)
            | Q(code__iexact=query)
        )
        .order_by("last_name", "first_name", "pk")[:limit]
    )
    return clients
