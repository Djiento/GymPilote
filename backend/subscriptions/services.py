from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from clients.models import Client, ClientEstablishment
from clients.permissions import has_client_permission
from establishments.models import EstablishmentSettings

from .dates import calculate_end_date, establishment_today
from .models import (
    Subscription,
    SubscriptionEvent,
    SubscriptionPause,
    SubscriptionPlan,
    SubscriptionPlanAvailability,
    SubscriptionPlanPrice,
    SubscriptionEstablishment,
)
from .permissions import (
    has_establishment_subscription_permission,
    has_subscription_permission,
)


ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def _event(
    subscription,
    event_type,
    actor=None,
    *,
    old_values=None,
    new_values=None,
    reason="",
):
    event = SubscriptionEvent.objects.create(
        subscription=subscription,
        event_type=event_type,
        actor=actor,
        old_values=old_values or {},
        new_values=new_values or {},
        reason=reason,
    )
    if event_type == SubscriptionEvent.Type.EXPIRED:
        from notifications.automation import queue_subscription_expiration

        queue_subscription_expiration(subscription)
    elif (
        event_type == SubscriptionEvent.Type.ACTIVATED
        and subscription.previous_subscription_id
    ):
        from notifications.automation import queue_subscription_renewal

        queue_subscription_renewal(subscription)
    return event


def _operational_currency(establishment):
    try:
        return establishment.settings.currency
    except EstablishmentSettings.DoesNotExist as exc:
        raise ValidationError(
            {"establishment": "La devise opérationnelle de l'établissement n'est pas configurée."}
        ) from exc


def subscription_for_access(client, establishment, *, on_date=None, for_update=False):
    """Return one subscription currently authorizing this client at a location."""
    today = on_date or establishment_today(establishment)
    open_pause = SubscriptionPause.objects.filter(
        subscription_id=OuterRef("pk"),
        actual_resume_date__isnull=True,
        closed_at__isnull=True,
    )
    queryset = (
        Subscription.objects.filter(
            organization_id=establishment.organization_id,
            client=client,
            status=Subscription.Status.ACTIVE,
            start_date__lte=today,
            end_date__gte=today,
            establishment_access__establishment=establishment,
            establishment_access__is_active=True,
        )
        .annotate(has_open_pause=Exists(open_pause))
        .filter(has_open_pause=False)
        .select_related("establishment", "plan")
        .order_by("-end_date", "-subscribed_at", "pk")
    )
    if for_update:
        queryset = queryset.select_for_update(of=("self",))
    return queryset.first()


def _available_price(plan, establishment, effective_date):
    prices = SubscriptionPlanPrice.objects.filter(
        plan=plan,
        establishment=establishment,
        is_active=True,
        valid_from__lte=effective_date,
    ).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=effective_date)
    ).order_by("-valid_from")
    price = prices.first()
    if price is None:
        raise ValidationError(
            {"plan": "Aucun tarif actif ne couvre la date de début choisie."}
        )
    currency = _operational_currency(establishment)
    if price.currency != currency:
        raise ValidationError(
            {"plan": "Le tarif ne correspond plus à la devise opérationnelle de l'établissement."}
        )
    return price


def _validate_plan_availability(plan, establishment):
    if not plan.is_active:
        raise ValidationError({"plan": "Cette formule est désactivée."})
    available = SubscriptionPlanAvailability.objects.filter(
        plan=plan,
        establishment=establishment,
        is_available=True,
    ).exists()
    if not available:
        raise ValidationError(
            {"plan": "Cette formule n'est pas disponible dans cet établissement."}
        )


def _validate_same_organization(client, plan, establishment, actor):
    organization_id = plan.organization_id
    if client.organization_id != organization_id:
        raise ValidationError(
            {"client_id": "Le client et la formule doivent appartenir à la même organisation."}
        )
    if establishment.organization_id != organization_id:
        raise ValidationError(
            {"establishment_id": "L'établissement et la formule doivent appartenir à la même organisation."}
        )
    if client.status != Client.Status.ACTIVE:
        raise ValidationError(
            {"client_id": "Seul un client actif peut souscrire à une formule."}
        )
    if not ClientEstablishment.objects.filter(
        client=client,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError(
            {"client_id": "Le client n'est pas rattaché à cet établissement."}
        )
    if not has_client_permission(actor, client, "view_client"):
        raise ValidationError(
            {"client_id": "Vous n'êtes pas autorisé à accéder au dossier de ce client."}
        )


def _normalize_authorized_establishments(
    plan,
    sale_establishment,
    requested_establishments,
    actor,
):
    establishments = list(requested_establishments or [sale_establishment])
    by_id = {establishment.pk: establishment for establishment in establishments}
    by_id[sale_establishment.pk] = sale_establishment
    establishments = list(by_id.values())

    for establishment in establishments:
        if establishment.organization_id != plan.organization_id:
            raise ValidationError(
                {"authorized_establishment_ids": "Tous les établissements doivent appartenir à l'organisation de la formule."}
            )
        _validate_plan_availability(plan, establishment)
        if establishment.pk != sale_establishment.pk and not (
            has_establishment_subscription_permission(
                actor,
                establishment,
                "manage_subscription_establishments",
            )
        ):
            raise ValidationError(
                {"authorized_establishment_ids": "Vous ne pouvez pas étendre l'accès à cet établissement."}
            )
    return establishments


def _validate_discount(original_amount, discount_amount, discount_reason):
    if not isinstance(discount_amount, Decimal) or not discount_amount.is_finite():
        raise ValidationError(
            {"discount_amount": "La remise doit être un montant décimal valide."}
        )
    if discount_amount < ZERO or discount_amount > original_amount:
        raise ValidationError(
            {"discount_amount": "La remise doit être comprise entre zéro et le tarif."}
        )
    if discount_amount != discount_amount.quantize(CENT):
        raise ValidationError(
            {"discount_amount": "La remise ne peut pas comporter plus de deux décimales."}
        )
    discount_reason = discount_reason.strip()
    if discount_amount > ZERO and not discount_reason:
        raise ValidationError(
            {"discount_reason": "Un motif est obligatoire pour accorder une remise."}
        )
    return discount_reason


def _create_subscription(
    *,
    client,
    plan,
    establishment,
    actor,
    start_date,
    discount_amount=ZERO,
    discount_reason="",
    notes="",
    authorized_establishments=None,
    previous_subscription=None,
    event_type=SubscriptionEvent.Type.CREATED,
):
    if not establishment.is_active:
        raise ValidationError(
            {"establishment_id": "L'établissement est désactivé."}
        )
    _validate_same_organization(client, plan, establishment, actor)
    _validate_plan_availability(plan, establishment)
    if not has_establishment_subscription_permission(
        actor,
        establishment,
        "add_subscription",
    ):
        raise ValidationError(
            {"establishment_id": "Vous ne pouvez pas créer de souscription dans cet établissement."}
        )

    effective_start = start_date or establishment_today(establishment)
    price = _available_price(plan, establishment, effective_start)
    if not isinstance(discount_amount, Decimal):
        raise ValidationError(
            {"discount_amount": "Utilisez un montant décimal."}
        )
    reason = _validate_discount(
        price.amount,
        discount_amount,
        discount_reason,
    )
    end_date = calculate_end_date(
        effective_start,
        plan.duration_value,
        plan.duration_unit,
    )
    allowed_establishments = _normalize_authorized_establishments(
        plan,
        establishment,
        authorized_establishments,
        actor,
    )

    subscription = Subscription.objects.create(
        organization=plan.organization,
        client=client,
        plan=plan,
        establishment=establishment,
        previous_subscription=previous_subscription,
        price=price,
        start_date=effective_start,
        end_date=end_date,
        duration_value_snapshot=plan.duration_value,
        duration_unit_snapshot=plan.duration_unit,
        plan_name_snapshot=plan.name,
        plan_code_snapshot=plan.code,
        allow_pause_snapshot=plan.allow_pause,
        max_pause_days_snapshot=plan.max_pause_days,
        max_pause_count_snapshot=plan.max_pause_count,
        original_amount=price.amount,
        currency=price.currency,
        discount_amount=discount_amount,
        amount_due=price.amount - discount_amount,
        discount_reason=reason,
        status=Subscription.Status.PENDING_PAYMENT,
        notes=notes.strip(),
        registered_by=actor,
    )
    for allowed_establishment in allowed_establishments:
        SubscriptionEstablishment.objects.create(
            subscription=subscription,
            establishment=allowed_establishment,
            created_by=actor,
        )

    _event(
        subscription,
        event_type,
        actor,
        new_values={
            "status": subscription.status,
            "plan_id": str(plan.pk),
            "plan_name": subscription.plan_name_snapshot,
            "plan_code": subscription.plan_code_snapshot,
            "start_date": subscription.start_date.isoformat(),
            "end_date": subscription.end_date.isoformat(),
            "amount_due": str(subscription.amount_due),
            "currency": subscription.currency,
        },
        reason="Souscription créée en attente de confirmation.",
    )
    return subscription


@transaction.atomic
def create_subscription(
    *,
    client,
    plan,
    establishment,
    actor,
    start_date=None,
    discount_amount=ZERO,
    discount_reason="",
    notes="",
    authorized_establishments=None,
):
    plan = SubscriptionPlan.objects.select_for_update().get(pk=plan.pk)
    return _create_subscription(
        client=client,
        plan=plan,
        establishment=establishment,
        actor=actor,
        start_date=start_date,
        discount_amount=discount_amount,
        discount_reason=discount_reason,
        notes=notes,
        authorized_establishments=authorized_establishments,
    )


@transaction.atomic
def create_plan_price(
    *,
    plan,
    establishment,
    amount,
    valid_from,
    valid_until=None,
    actor=None,
):
    plan = SubscriptionPlan.objects.select_for_update().get(pk=plan.pk)
    if plan.organization_id != establishment.organization_id:
        raise ValidationError(
            {"establishment_id": "L'établissement et la formule doivent appartenir à la même organisation."}
        )
    if not establishment.is_active:
        raise ValidationError(
            {"establishment_id": "Un tarif ne peut pas être créé pour un établissement désactivé."}
        )
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= ZERO:
        raise ValidationError(
            {"amount": "Le tarif doit être un montant décimal strictement positif."}
        )
    if amount != amount.quantize(CENT):
        raise ValidationError(
            {"amount": "Le tarif ne peut pas comporter plus de deux décimales."}
        )
    if valid_until and valid_until < valid_from:
        raise ValidationError(
            {"valid_until": "La fin de validité doit être postérieure ou égale au début."}
        )

    currency = _operational_currency(establishment)
    existing_prices = list(
        SubscriptionPlanPrice.objects.select_for_update().filter(
            plan=plan,
            establishment=establishment,
            is_active=True,
        )
    )
    for existing in existing_prices:
        overlaps = (
            (existing.valid_until is None or existing.valid_until >= valid_from)
            and (valid_until is None or existing.valid_from <= valid_until)
        )
        if not overlaps:
            continue
        if existing.valid_from < valid_from and existing.valid_until is None:
            existing.valid_until = valid_from - timedelta(days=1)
            existing.save(update_fields=["valid_until", "updated_at"])
            continue
        raise ValidationError(
            {"valid_from": "La période chevauche un tarif futur ou existant."}
        )

    price = SubscriptionPlanPrice(
        plan=plan,
        establishment=establishment,
        amount=amount,
        currency=currency,
        valid_from=valid_from,
        valid_until=valid_until,
        created_by=actor,
    )
    price.full_clean()
    price.save()
    return price


@transaction.atomic
def deactivate_plan_price(plan_id, price_id):
    plan = SubscriptionPlan.objects.select_for_update().get(pk=plan_id)
    price = SubscriptionPlanPrice.objects.select_for_update().get(
        pk=price_id,
        plan=plan,
    )
    if not price.is_active:
        raise ValidationError({"price": "Ce tarif est déjà désactivé."})
    price.is_active = False
    price.save(update_fields=["is_active", "updated_at"])
    return price


def _lock_subscription(subscription_id):
    return (
        Subscription.objects.select_for_update(of=("self",))
        .select_related(
            "organization",
            "client",
            "plan",
            "establishment",
            "price",
            "previous_subscription",
        )
        .get(pk=subscription_id)
    )


def _finish_previous_subscription(subscription, actor, effective_date):
    previous_id = subscription.previous_subscription_id
    if not previous_id:
        return
    previous = Subscription.objects.select_for_update().get(pk=previous_id)
    if previous.status not in {
        Subscription.Status.ACTIVE,
        Subscription.Status.PAUSED,
        Subscription.Status.SUSPENDED,
        Subscription.Status.SCHEDULED,
    }:
        return
    old_status = previous.status
    if previous.end_date < effective_date:
        previous.status = Subscription.Status.EXPIRED
        event_type = SubscriptionEvent.Type.EXPIRED
        reason = "La souscription précédente a atteint sa date de fin."
    else:
        previous.status = Subscription.Status.CANCELLED
        event_type = SubscriptionEvent.Type.CANCELLED
        reason = f"Remplacée par {subscription.number}."
    previous.save(update_fields=["status", "updated_at"])
    if old_status == Subscription.Status.PAUSED:
        _close_open_pause(previous, reason)
    _event(
        previous,
        event_type,
        actor,
        old_values={"status": old_status},
        new_values={
            "status": previous.status,
            "successor_id": str(subscription.pk),
        },
        reason=reason,
    )


def _close_open_pause(subscription, reason):
    pause = (
        SubscriptionPause.objects.select_for_update()
        .filter(
            subscription=subscription,
            actual_resume_date__isnull=True,
            closed_at__isnull=True,
        )
        .first()
    )
    if pause is not None:
        pause.closed_at = timezone.now()
        pause.closure_reason = reason
        pause.save(update_fields=["closed_at", "closure_reason", "updated_at"])


def _activate_locked(
    subscription,
    actor,
    *,
    manual_reason="",
    payment=None,
    minimum_payment=None,
):
    if subscription.status != Subscription.Status.PENDING_PAYMENT:
        raise ValidationError(
            {"status": "Seule une souscription en attente peut être activée."}
        )
    today = establishment_today(subscription.establishment)
    if subscription.end_date < today:
        raise ValidationError(
            {"status": "La période de souscription est déjà terminée."}
        )

    if payment is None:
        reason = manual_reason.strip()
        if not reason:
            raise ValidationError(
                {"reason": "Un motif est obligatoire pour une activation manuelle."}
            )
        new_values = {"source": "MANUAL", "manual_reason": reason}
    else:
        if (
            getattr(payment, "status", None)
            not in {"CONFIRMED", "PARTIALLY_REFUNDED", "REFUNDED"}
            or getattr(payment, "currency", None) != subscription.currency
        ):
            raise ValidationError(
                {"payment": "La confirmation de paiement ne correspond pas à cette souscription."}
            )
        if hasattr(payment, "allocations"):
            if not payment.allocations.filter(subscription=subscription).exists():
                raise ValidationError(
                    {"payment": "Le paiement confirmé n'est pas affecté à cette souscription."}
                )
            from finance.services import _confirmed_allocated_amount

            paid_amount = _confirmed_allocated_amount(subscription)
        else:
            payment_subscription_id = getattr(payment, "subscription_id", None)
            paid_amount = (
                getattr(payment, "amount", None)
                if payment_subscription_id in {subscription.pk, str(subscription.pk)}
                else None
            )
        if (
            not isinstance(paid_amount, Decimal)
            or not paid_amount.is_finite()
            or paid_amount < (minimum_payment or subscription.amount_due)
        ):
            raise ValidationError(
                {"payment": "Les paiements confirmés n'atteignent pas le seuil requis."}
            )
        reason = "Paiement confirmé."
        new_values = {
            "source": "PAYMENT",
            "payment_reference": str(
                getattr(payment, "reference", getattr(payment, "pk", ""))
            ),
            "amount": str(paid_amount),
            "currency": subscription.currency,
            "minimum_payment": str(minimum_payment or subscription.amount_due),
        }

    old_status = subscription.status
    subscription.status = (
        Subscription.Status.SCHEDULED
        if subscription.start_date > today
        else Subscription.Status.ACTIVE
    )
    subscription.save(update_fields=["status", "updated_at"])
    new_values["status"] = subscription.status
    _event(
        subscription,
        SubscriptionEvent.Type.ACTIVATED,
        actor,
        old_values={"status": old_status},
        new_values=new_values,
        reason=reason,
    )
    if subscription.status == Subscription.Status.ACTIVE:
        _finish_previous_subscription(subscription, actor, today)
    return subscription


@transaction.atomic
def activate_subscription(subscription_id, actor, *, reason):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(actor, subscription, "activate_subscription"):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à activer cet abonnement."}
        )
    return _activate_locked(
        subscription,
        actor,
        manual_reason=reason,
    )


@transaction.atomic
def activate_after_payment(subscription_id, actor, payment):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(actor, subscription, "activate_subscription"):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à activer cet abonnement."}
        )
    return _activate_locked(
        subscription,
        actor,
        payment=payment,
    )


@transaction.atomic
def activate_after_finance_payment(subscription_id, actor, payment):
    from accounts.permissions import has_establishment_permission
    from finance.models import FinancialSettings

    subscription = _lock_subscription(subscription_id)
    if not has_establishment_permission(
        actor,
        subscription.establishment,
        "confirm_payment",
    ):
        raise ValidationError(
            {"payment": "Vous n'êtes pas autorisé à confirmer un paiement pour cette souscription."}
        )
    settings_obj = FinancialSettings.objects.filter(
        establishment=subscription.establishment
    ).first()
    percentage = Decimal("100")
    if settings_obj and settings_obj.allow_partial_subscription_activation:
        percentage = settings_obj.minimum_subscription_deposit_percent
    minimum_payment = (
        subscription.amount_due * percentage / Decimal("100")
    ).quantize(Decimal("0.01"))
    return _activate_locked(
        subscription,
        actor,
        payment=payment,
        minimum_payment=minimum_payment,
    )


@transaction.atomic
def renew_subscription(
    subscription_id,
    *,
    actor,
    plan,
    establishment,
    start_date=None,
    discount_amount=ZERO,
    discount_reason="",
    notes="",
    authorized_establishments=None,
):
    previous = _lock_subscription(subscription_id)
    if not has_subscription_permission(actor, previous, "renew_subscription"):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à renouveler cet abonnement."}
        )
    if previous.status not in {
        Subscription.Status.ACTIVE,
        Subscription.Status.SCHEDULED,
        Subscription.Status.EXPIRED,
    }:
        raise ValidationError(
            {"status": "Cet état ne permet pas de renouveler l'abonnement."}
        )
    if Subscription.objects.filter(previous_subscription=previous).exists():
        raise ValidationError(
            {"subscription": "Un renouvellement ou remplacement existe déjà."}
        )

    today = establishment_today(previous.establishment)
    if start_date is None:
        if previous.end_date >= today:
            start_date = previous.end_date + timedelta(days=1)
        else:
            start_date = today
    elif previous.end_date >= today and start_date <= previous.end_date:
        raise ValidationError(
            {"start_date": "Le renouvellement anticipé commence après la fin de la période actuelle."}
        )
    elif previous.end_date < today and start_date < today:
        raise ValidationError(
            {"start_date": "Un renouvellement après expiration ne peut pas être antidaté."}
        )

    plan = SubscriptionPlan.objects.select_for_update().get(pk=plan.pk)
    new_subscription = _create_subscription(
        client=previous.client,
        plan=plan,
        establishment=establishment,
        actor=actor,
        start_date=start_date,
        discount_amount=discount_amount,
        discount_reason=discount_reason,
        notes=notes,
        authorized_establishments=authorized_establishments,
        previous_subscription=previous,
        event_type=SubscriptionEvent.Type.RENEWED,
    )
    _event(
        previous,
        SubscriptionEvent.Type.RENEWED,
        actor,
        old_values={"status": previous.status, "end_date": previous.end_date.isoformat()},
        new_values={
            "successor_id": str(new_subscription.pk),
            "successor_number": new_subscription.number,
        },
        reason="Nouvelle souscription créée par renouvellement.",
    )
    return new_subscription


@transaction.atomic
def change_subscription_plan(
    subscription_id,
    *,
    actor,
    plan,
    establishment,
    effective_date=None,
    reason,
    discount_amount=ZERO,
    discount_reason="",
    notes="",
    authorized_establishments=None,
):
    previous = _lock_subscription(subscription_id)
    if not has_subscription_permission(
        actor,
        previous,
        "change_subscription_plan",
    ):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à changer cette formule."}
        )
    if previous.status != Subscription.Status.ACTIVE:
        raise ValidationError(
            {"status": "Seul un abonnement actif peut changer de formule."}
        )
    if plan.pk == previous.plan_id:
        raise ValidationError(
            {"plan_id": "La formule choisie est déjà celle de cet abonnement."}
        )
    if Subscription.objects.filter(previous_subscription=previous).exists():
        raise ValidationError(
            {"subscription": "Un renouvellement ou remplacement existe déjà."}
        )

    today = establishment_today(previous.establishment)
    if not reason.strip():
        raise ValidationError({"reason": "Le motif du changement de formule est obligatoire."})
    effective_date = effective_date or today
    if effective_date < today:
        raise ValidationError(
            {"effective_date": "Un changement de formule ne peut pas être antidaté."}
        )
    plan = SubscriptionPlan.objects.select_for_update().get(pk=plan.pk)
    new_subscription = _create_subscription(
        client=previous.client,
        plan=plan,
        establishment=establishment,
        actor=actor,
        start_date=effective_date,
        discount_amount=discount_amount,
        discount_reason=discount_reason,
        notes=notes,
        authorized_establishments=authorized_establishments,
        previous_subscription=previous,
        event_type=SubscriptionEvent.Type.PLAN_CHANGED,
    )
    _event(
        previous,
        SubscriptionEvent.Type.PLAN_CHANGED,
        actor,
        old_values={
            "plan_id": str(previous.plan_id),
            "plan_name": previous.plan_name_snapshot,
            "status": previous.status,
        },
        new_values={
            "plan_id": str(new_subscription.plan_id),
            "plan_name": new_subscription.plan_name_snapshot,
            "successor_id": str(new_subscription.pk),
            "effective_date": effective_date.isoformat(),
        },
        reason=reason.strip(),
    )
    return new_subscription


@transaction.atomic
def pause_subscription(
    subscription_id,
    *,
    actor,
    reason,
    planned_resume_date=None,
    start_date=None,
):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(actor, subscription, "pause_subscription"):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à mettre cet abonnement en pause."}
        )
    if subscription.status != Subscription.Status.ACTIVE:
        raise ValidationError(
            {"status": "Seul un abonnement actif peut être mis en pause."}
        )
    if not subscription.allow_pause_snapshot:
        raise ValidationError(
            {"status": "La formule de cet abonnement n'autorise pas les pauses."}
        )
    today = establishment_today(subscription.establishment)
    start_date = start_date or today
    if start_date != today:
        raise ValidationError(
            {"start_date": "La pause doit commencer à la date locale d'aujourd'hui."}
        )
    if not reason.strip():
        raise ValidationError({"reason": "Le motif de pause est obligatoire."})
    if subscription.max_pause_days_snapshot == 0:
        raise ValidationError(
            {"status": "La formule de cette souscription ne permet aucune pause."}
        )
    if subscription.max_pause_count_snapshot is not None:
        if subscription.pauses.count() >= subscription.max_pause_count_snapshot:
            raise ValidationError(
                {"status": "Le nombre maximal de pauses de cette formule est atteint."}
            )

    old_status = subscription.status
    pause = SubscriptionPause.objects.create(
        subscription=subscription,
        start_date=start_date,
        planned_resume_date=planned_resume_date,
        reason=reason.strip(),
        started_by=actor,
    )
    subscription.status = Subscription.Status.PAUSED
    subscription.save(update_fields=["status", "updated_at"])
    _event(
        subscription,
        SubscriptionEvent.Type.PAUSED,
        actor,
        old_values={"status": old_status, "end_date": subscription.end_date.isoformat()},
        new_values={
            "status": subscription.status,
            "pause_id": str(pause.pk),
            "start_date": pause.start_date.isoformat(),
            "planned_resume_date": (
                pause.planned_resume_date.isoformat()
                if pause.planned_resume_date
                else None
            ),
        },
        reason=pause.reason,
    )
    return pause


@transaction.atomic
def resume_subscription(
    subscription_id,
    *,
    actor,
    actual_resume_date=None,
):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(actor, subscription, "resume_subscription"):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à reprendre cet abonnement."}
        )
    if subscription.status != Subscription.Status.PAUSED:
        raise ValidationError(
            {"status": "Seul un abonnement en pause peut être repris."}
        )
    pause = (
        SubscriptionPause.objects.select_for_update()
        .filter(
            subscription=subscription,
            actual_resume_date__isnull=True,
            closed_at__isnull=True,
        )
        .first()
    )
    if pause is None:
        raise ValidationError(
            {"status": "Aucune pause ouverte n'est associée à cet abonnement."}
        )

    today = establishment_today(subscription.establishment)
    actual_resume_date = actual_resume_date or today
    if actual_resume_date < pause.start_date or actual_resume_date > today:
        raise ValidationError(
            {"actual_resume_date": "La reprise doit être comprise entre le début de la pause et aujourd'hui."}
        )
    extension_days = (actual_resume_date - pause.start_date).days
    if subscription.max_pause_days_snapshot is not None:
        previous_days = sum(
            item.extension_days
            for item in subscription.pauses.exclude(pk=pause.pk)
        )
        if previous_days + extension_days > subscription.max_pause_days_snapshot:
            raise ValidationError(
                {"actual_resume_date": "La durée maximale de pause de cette formule serait dépassée."}
            )

    old_end_date = subscription.end_date
    try:
        subscription.end_date += timedelta(days=extension_days)
    except OverflowError as exc:
        raise ValidationError(
            {"actual_resume_date": "La prolongation dépasse la plage de dates autorisée."}
        ) from exc
    old_status = subscription.status
    subscription.status = (
        Subscription.Status.EXPIRED
        if subscription.end_date < today
        else Subscription.Status.ACTIVE
    )
    subscription.save(update_fields=["end_date", "status", "updated_at"])
    pause.actual_resume_date = actual_resume_date
    pause.extension_days = extension_days
    pause.resumed_by = actor
    pause.save(
        update_fields=[
            "actual_resume_date",
            "extension_days",
            "resumed_by",
            "updated_at",
        ]
    )
    _event(
        subscription,
        SubscriptionEvent.Type.RESUMED,
        actor,
        old_values={"status": old_status, "end_date": old_end_date.isoformat()},
        new_values={
            "status": subscription.status,
            "end_date": subscription.end_date.isoformat(),
            "extension_days": extension_days,
            "pause_id": str(pause.pk),
        },
        reason="Reprise après pause.",
    )
    return subscription, pause


@transaction.atomic
def suspend_subscription(subscription_id, *, actor, reason):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(actor, subscription, "suspend_subscription"):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à suspendre cet abonnement."}
        )
    if subscription.status != Subscription.Status.ACTIVE:
        raise ValidationError(
            {"status": "Seul un abonnement actif peut être suspendu."}
        )
    if not reason.strip():
        raise ValidationError({"reason": "Le motif de suspension est obligatoire."})
    old_status = subscription.status
    subscription.status = Subscription.Status.SUSPENDED
    subscription.save(update_fields=["status", "updated_at"])
    _event(
        subscription,
        SubscriptionEvent.Type.SUSPENDED,
        actor,
        old_values={"status": old_status},
        new_values={"status": subscription.status},
        reason=reason.strip(),
    )
    return subscription


@transaction.atomic
def reactivate_subscription(subscription_id, *, actor, reason):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(
        actor,
        subscription,
        "reactivate_subscription",
    ):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à réactiver cet abonnement."}
        )
    if subscription.status != Subscription.Status.SUSPENDED:
        raise ValidationError(
            {"status": "Seul un abonnement suspendu peut être réactivé."}
        )
    if not reason.strip():
        raise ValidationError({"reason": "Le motif de réactivation est obligatoire."})
    today = establishment_today(subscription.establishment)
    old_status = subscription.status
    if subscription.end_date < today:
        subscription.status = Subscription.Status.EXPIRED
        event_type = SubscriptionEvent.Type.EXPIRED
        event_reason = "La période a expiré pendant la suspension."
    else:
        subscription.status = (
            Subscription.Status.SCHEDULED
            if subscription.start_date > today
            else Subscription.Status.ACTIVE
        )
        event_type = SubscriptionEvent.Type.REACTIVATED
        event_reason = reason.strip()
    subscription.save(update_fields=["status", "updated_at"])
    _event(
        subscription,
        event_type,
        actor,
        old_values={"status": old_status},
        new_values={"status": subscription.status},
        reason=event_reason,
    )
    if subscription.status == Subscription.Status.ACTIVE:
        _finish_previous_subscription(subscription, actor, today)
    return subscription


@transaction.atomic
def cancel_subscription(subscription_id, *, actor, reason):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(actor, subscription, "cancel_subscription"):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à annuler cet abonnement."}
        )
    if subscription.status in {
        Subscription.Status.CANCELLED,
        Subscription.Status.EXPIRED,
    }:
        raise ValidationError(
            {"status": "Un abonnement déjà terminé ne peut pas être annulé."}
        )
    if not reason.strip():
        raise ValidationError({"reason": "Le motif d'annulation est obligatoire."})
    old_status = subscription.status
    subscription.status = Subscription.Status.CANCELLED
    subscription.save(update_fields=["status", "updated_at"])
    if old_status == Subscription.Status.PAUSED:
        _close_open_pause(subscription, "Souscription annulée.")
    _event(
        subscription,
        SubscriptionEvent.Type.CANCELLED,
        actor,
        old_values={"status": old_status},
        new_values={"status": subscription.status},
        reason=reason.strip(),
    )
    return subscription


@transaction.atomic
def set_subscription_establishment_access(
    subscription_id,
    establishment,
    *,
    actor,
    is_active,
):
    subscription = _lock_subscription(subscription_id)
    if not has_subscription_permission(
        actor,
        subscription,
        "manage_subscription_establishments",
    ):
        raise ValidationError(
            {"subscription": "Vous n'êtes pas autorisé à gérer les établissements de cet abonnement."}
        )
    if subscription.organization_id != establishment.organization_id:
        raise ValidationError(
            {"establishment_id": "L'établissement appartient à une autre organisation."}
        )
    if not has_establishment_subscription_permission(
        actor,
        establishment,
        "manage_subscription_establishments",
    ):
        raise ValidationError(
            {"establishment_id": "Vous n'êtes pas autorisé à cet établissement."}
        )
    if is_active:
        _validate_plan_availability(subscription.plan, establishment)
    link, created = SubscriptionEstablishment.objects.get_or_create(
        subscription=subscription,
        establishment=establishment,
        defaults={"is_active": is_active, "created_by": actor},
    )
    old_active = link.is_active
    if not created and old_active != is_active:
        link.is_active = is_active
        link.save(update_fields=["is_active", "updated_at"])
    if old_active != is_active:
        _event(
            subscription,
            SubscriptionEvent.Type.ESTABLISHMENT_CHANGED,
            actor,
            old_values={"establishment_id": str(establishment.pk), "is_active": old_active},
            new_values={"establishment_id": str(establishment.pk), "is_active": is_active},
            reason="Accès à l'établissement modifié.",
        )
    return link


def sync_subscription_statuses(today_by_establishment=None):
    updated = 0
    candidate_ids = list(
        Subscription.objects.filter(
            status__in=(
                Subscription.Status.SCHEDULED,
                Subscription.Status.ACTIVE,
                Subscription.Status.SUSPENDED,
            )
        ).values_list("pk", flat=True)
    )
    for subscription_id in candidate_ids:
        with transaction.atomic():
            subscription = _lock_subscription(subscription_id)
            if subscription.status not in {
                Subscription.Status.SCHEDULED,
                Subscription.Status.ACTIVE,
                Subscription.Status.SUSPENDED,
            }:
                continue
            today = (
                today_by_establishment.get(subscription.establishment_id)
                if today_by_establishment
                else establishment_today(subscription.establishment)
            )
            old_status = subscription.status
            event_type = None
            reason = ""
            if subscription.end_date < today:
                subscription.status = Subscription.Status.EXPIRED
                event_type = SubscriptionEvent.Type.EXPIRED
                reason = "La date de fin incluse est dépassée."
            elif (
                subscription.status == Subscription.Status.SCHEDULED
                and subscription.start_date <= today
            ):
                subscription.status = Subscription.Status.ACTIVE
                event_type = SubscriptionEvent.Type.ACTIVATED
                reason = "Activation à la date de début programmée."
            if event_type is None:
                continue
            subscription.save(update_fields=["status", "updated_at"])
            _event(
                subscription,
                event_type,
                old_values={"status": old_status},
                new_values={"status": subscription.status},
                reason=reason,
            )
            if subscription.status == Subscription.Status.ACTIVE:
                _finish_previous_subscription(subscription, None, today)
            updated += 1
    return updated


def subscriptions_expiring(queryset, days=7):
    if not 1 <= days <= 365:
        raise ValidationError({"days": "La période doit être comprise entre 1 et 365 jours."})
    from django.db.models import Q

    conditions = Q(pk__in=[])
    establishment_rows = (
        queryset.order_by()
        .values_list(
            "establishment_id",
            "establishment__settings__timezone",
        )
        .distinct()
    )
    for establishment_id, timezone_name in establishment_rows:
        if not timezone_name:
            timezone_name = settings.TIME_ZONE
        try:
            local_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValidationError(
                {"timezone": "Le fuseau horaire d'un établissement est invalide."}
            ) from exc
        today = timezone.localdate(timezone=local_timezone)
        conditions |= Q(
            establishment_id=establishment_id,
            status__in=(Subscription.Status.ACTIVE, Subscription.Status.PAUSED),
            end_date__gte=today,
            end_date__lte=today + timedelta(days=days),
        )
    return queryset.filter(conditions).distinct().order_by("end_date", "id")


def expired_subscriptions(queryset):
    conditions = Q(status=Subscription.Status.EXPIRED)
    establishment_rows = (
        queryset.order_by()
        .values_list(
            "establishment_id",
            "establishment__settings__timezone",
        )
        .distinct()
    )
    for establishment_id, timezone_name in establishment_rows:
        if not timezone_name:
            timezone_name = settings.TIME_ZONE
        try:
            local_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValidationError(
                {"timezone": "Le fuseau horaire d'un établissement est invalide."}
            ) from exc
        today = timezone.localdate(timezone=local_timezone)
        conditions |= Q(
            establishment_id=establishment_id,
            status__in=(
                Subscription.Status.ACTIVE,
                Subscription.Status.SCHEDULED,
                Subscription.Status.SUSPENDED,
            ),
            end_date__lt=today,
        )
    return queryset.filter(conditions).distinct().order_by("-end_date", "id")
