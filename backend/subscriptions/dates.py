import calendar
from datetime import date, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from establishments.models import EstablishmentSettings

from .models import SubscriptionPlan


def establishment_today(establishment, moment=None):
    try:
        timezone_name = establishment.settings.timezone
    except EstablishmentSettings.DoesNotExist:
        timezone_name = settings.TIME_ZONE
    try:
        local_timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValidationError(
            {"timezone": "Le fuseau horaire de l'établissement est invalide."}
        ) from exc
    return timezone.localdate(moment, timezone=local_timezone)


def add_calendar_months(start_date, months):
    if months < 1:
        raise ValidationError("La durée calendaire doit être positive.")
    month_index = start_date.year * 12 + start_date.month - 1 + months
    year, month_offset = divmod(month_index, 12)
    month = month_offset + 1
    if year > date.max.year:
        raise ValidationError("La date de fin dépasse la plage calendaire autorisée.")
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def calculate_end_date(start_date, duration_value, duration_unit):
    if duration_value < 1:
        raise ValidationError("La durée doit être supérieure à zéro.")
    try:
        if duration_unit == SubscriptionPlan.DurationUnit.DAYS:
            exclusive_end = start_date + timedelta(days=duration_value)
        elif duration_unit == SubscriptionPlan.DurationUnit.WEEKS:
            exclusive_end = start_date + timedelta(days=duration_value * 7)
        elif duration_unit == SubscriptionPlan.DurationUnit.MONTHS:
            exclusive_end = add_calendar_months(start_date, duration_value)
        elif duration_unit == SubscriptionPlan.DurationUnit.YEARS:
            exclusive_end = add_calendar_months(start_date, duration_value * 12)
        else:
            raise ValidationError({"duration_unit": "Unité de durée inconnue."})
        return exclusive_end - timedelta(days=1)
    except OverflowError as exc:
        raise ValidationError("La date de fin dépasse la plage calendaire autorisée.") from exc
