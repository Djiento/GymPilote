from django.db.models import Q

from .models import Client
from .permissions import accessible_clients


def _phone_suffix(value):
    digits = "".join(character for character in value if character.isdigit())
    return digits[-7:] if len(digits) >= 7 else ""


def find_possible_duplicates(client, actor, limit=5):
    base = Client.objects.filter(organization=client.organization).exclude(
        pk=client.pk
    )
    match_conditions = []

    phone_suffix = _phone_suffix(client.phone)
    secondary_suffix = _phone_suffix(client.secondary_phone)
    suffixes = {suffix for suffix in (phone_suffix, secondary_suffix) if suffix}
    for suffix in suffixes:
        match_conditions.append(
            Q(phone__icontains=suffix) | Q(secondary_phone__icontains=suffix)
        )

    normalized_email = client.email.strip().lower()
    if normalized_email:
        match_conditions.append(Q(email__iexact=normalized_email))

    first_name = client.first_name.strip()
    last_name = client.last_name.strip()
    if first_name and last_name:
        match_conditions.append(
            Q(first_name__iexact=first_name, last_name__iexact=last_name)
        )

    if not match_conditions:
        return []

    candidates = base.filter(match_conditions.pop())
    for condition in match_conditions:
        candidates = candidates | base.filter(condition)
    candidates = candidates.distinct().order_by("last_name", "first_name", "id")

    visible_ids = set(
        accessible_clients(actor, "view_client")
        .filter(pk__in=candidates.values("pk"))
        .values_list("pk", flat=True)
    )
    visible_candidates = list(
        candidates.filter(pk__in=visible_ids)[:limit]
    )

    warnings = []
    for candidate in visible_candidates:
        matched_fields = []
        if suffixes and any(
            suffix in _phone_suffix(candidate_phone)
            for suffix in suffixes
            for candidate_phone in (candidate.phone, candidate.secondary_phone)
        ):
            matched_fields.append("téléphone")
        if normalized_email and candidate.email.lower() == normalized_email:
            matched_fields.append("adresse e-mail")
        if (
            candidate.first_name.casefold() == first_name.casefold()
            and candidate.last_name.casefold() == last_name.casefold()
        ):
            matched_fields.append("nom et prénom")
        warnings.append(
            {
                "id": str(candidate.pk),
                "code": candidate.code,
                "first_name": candidate.first_name,
                "last_name": candidate.last_name,
                "matched_fields": matched_fields,
            }
        )

    if candidates.exclude(pk__in=visible_ids).exists():
        warnings.append(
            {
                "message": (
                    "Un dossier similaire peut exister dans un établissement "
                    "auquel vous n'avez pas accès."
                )
            }
        )
    return warnings
