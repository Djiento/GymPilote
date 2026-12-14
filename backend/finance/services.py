import uuid
from datetime import timedelta, datetime
from decimal import Decimal


from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from accounts.permissions import has_establishment_permission
from clients.permissions import has_client_permission
from clients.models import ClientEstablishment
from establishments.models import EstablishmentSettings
from organizations.models import OrganizationSettings
from subscriptions.models import Subscription

from .models import (
    CashMovement,
    CashRegister,
    CashSession,
    CashSessionClosure,
    EstablishmentPaymentMethod,
    Expense,
    ExpenseCategory,
    FinancialAuditEvent,
    FinancialSettings,
    Payment,
    PaymentAllocation,
    PaymentMethod,
    Receipt,
    Refund,
    RefundReceipt,
)

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def _require_permission(actor, establishment, codename):
    if not has_establishment_permission(actor, establishment, codename):
        raise ValidationError(
            {"permission": "Vous n'êtes pas autorisé à effectuer cette opération."}
        )


def _money(amount, field="amount"):
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise ValidationError({field: "Le montant doit être un nombre décimal valide."})
    if amount <= ZERO or amount != amount.quantize(CENT):
        raise ValidationError(
            {field: "Le montant doit être positif et comporter au maximum deux décimales."}
        )
    return amount


def _audit(obj, event_type, actor, *, old_values=None, new_values=None, reason=""):
    FinancialAuditEvent.objects.create(
        organization=obj.organization,
        establishment=obj.establishment,
        entity_type=obj._meta.model_name,
        object_id=obj.pk,
        event_type=event_type,
        actor=actor,
        old_values=old_values or {},
        new_values=new_values or {},
        reason=reason,
    )


def _method_for_establishment(establishment, method):
    if not method.is_active:
        raise ValidationError({"payment_method": "Ce moyen de paiement est désactivé."})
    configured = EstablishmentPaymentMethod.objects.filter(
        establishment=establishment,
        payment_method=method,
    ).first()
    if configured is not None and not configured.is_active:
        raise ValidationError(
            {"payment_method": "Ce moyen de paiement est désactivé pour l'établissement."}
        )


def _operational_currency(establishment):
    try:
        return establishment.settings.currency
    except EstablishmentSettings.DoesNotExist as exc:
        raise ValidationError(
            {"establishment": "La devise opérationnelle de l'établissement n'est pas configurée."}
        ) from exc


def _open_cash_session(establishment, session_id):
    if session_id is None:
        raise ValidationError({"cash_session_id": "Une session de caisse ouverte est requise."})
    session = (
        CashSession.objects.select_for_update()
        .select_related("cash_register")
        .filter(pk=session_id, establishment=establishment, status=CashSession.Status.OPEN)
        .first()
    )
    if session is None:
        raise ValidationError(
            {"cash_session_id": "La session de caisse est introuvable ou clôturée."}
        )
    if not session.cash_register.is_active:
        raise ValidationError(
            {"cash_session_id": "La caisse est désactivée et ne peut plus recevoir d'opérations."}
        )
    return session


def _validate_party(establishment, client):
    if client.organization_id != establishment.organization_id:
        raise ValidationError({"client_id": "Le client appartient à une autre organisation."})
    if not ClientEstablishment.objects.filter(
        client=client,
        establishment=establishment,
        is_active=True,
    ).exists():
        raise ValidationError(
            {"client_id": "Le client n'est pas rattaché à cet établissement."}
        )


def _validate_subscription(subscription, establishment, client):
    if subscription.organization_id != establishment.organization_id:
        raise ValidationError(
            {"subscription_id": "La souscription appartient à une autre organisation."}
        )
    if subscription.client_id != client.pk or subscription.establishment_id != establishment.pk:
        raise ValidationError(
            {"subscription_id": "La souscription ne correspond pas au client et à l'établissement."}
        )
    if subscription.status not in {
        Subscription.Status.PENDING_PAYMENT,
        Subscription.Status.SCHEDULED,
        Subscription.Status.ACTIVE,
    }:
        raise ValidationError(
            {"subscription_id": "Cette souscription ne peut plus recevoir de paiement."}
        )


@transaction.atomic
def record_payment(
    *,
    establishment,
    client,
    payment_method,
    amount,
    actor,
    currency,
    cash_session_id=None,
    subscription_id=None,
    allocation_amount=None,
    idempotency_key=None,
    provider_reference="",
    provider_transaction_id="",
    customer_phone="",
    card_type="",
    check_number="",
    bank_name="",
    issuer_name="",
    instrument_issue_date=None,
    transfer_date=None,
    recipient_account_mask="",
    instrument_status="",
    description="",
    notes="",
):
    _require_permission(actor, establishment, "add_payment")
    amount = _money(amount)
    if currency != _operational_currency(establishment):
        raise ValidationError({"currency": "Le paiement doit utiliser la devise de l'établissement."})
    _method_for_establishment(establishment, payment_method)
    _validate_party(establishment, client)
    if not has_client_permission(actor, client, "view_client"):
        raise ValidationError(
            {"client_id": "Vous n'êtes pas autorisé à accéder au dossier de ce client."}
        )
    account_digits = "".join(
        character for character in recipient_account_mask if character.isdigit()
    )
    if len(account_digits) > 4 and not any(
        marker in recipient_account_mask for marker in ("*", "•", "x", "X")
    ):
        raise ValidationError(
            {"recipient_account_mask": "Le numéro de compte doit être masqué."}
        )

    cash_session = None
    if payment_method.code == "CASH":
        cash_session = _open_cash_session(establishment, cash_session_id)
        if cash_session.cash_register.currency != currency:
            raise ValidationError({"currency": "La devise de la caisse ne correspond pas au paiement."})
    elif cash_session_id:
        raise ValidationError(
            {"cash_session_id": "Une session ne peut être associée qu'à un paiement en espèces."}
        )

    subscription = None
    if subscription_id:
        subscription = (
            Subscription.objects.select_for_update()
            .filter(pk=subscription_id)
            .first()
        )
        if subscription is None:
            raise ValidationError({"subscription_id": "Souscription introuvable."})
        _validate_subscription(subscription, establishment, client)

    if idempotency_key:
        existing = Payment.objects.select_for_update().filter(
            organization_id=establishment.organization_id,
            idempotency_key=idempotency_key,
        ).first()
        if existing:
            existing_allocations = list(existing.allocations.all())
            expected_allocation = (
                allocation_amount if allocation_amount is not None else amount
            )
            allocation_matches = (
                len(existing_allocations) == 1
                and subscription is not None
                and existing_allocations[0].subscription_id == subscription.pk
                and existing_allocations[0].amount == expected_allocation
            ) or (not existing_allocations and subscription is None)
            if (
                existing.establishment_id == establishment.pk
                and existing.client_id == client.pk
                and existing.payment_method_id == payment_method.pk
                and existing.amount == amount
                and existing.currency == currency
                and existing.cash_session_id == getattr(cash_session, "pk", None)
                and existing.provider_reference == provider_reference.strip()
                and existing.provider_transaction_id == provider_transaction_id.strip()
                and allocation_matches
            ):
                existing._idempotent_replay = True
                return existing
            raise ValidationError(
                {"idempotency_key": "Cette clé a déjà été utilisée pour une autre opération."}
            )
    if provider_transaction_id and Payment.objects.filter(
        organization=establishment.organization,
        payment_method=payment_method,
        provider_transaction_id=provider_transaction_id.strip(),
    ).exists():
        raise ValidationError(
            {"provider_transaction_id": "Cette transaction fournisseur a déjà été enregistrée."}
        )

    try:
        with transaction.atomic():
            payment = Payment.objects.create(
                organization=establishment.organization,
                establishment=establishment,
                client=client,
                payment_method=payment_method,
                cash_session=cash_session,
                idempotency_key=idempotency_key or None,
                amount=amount,
                currency=currency,
                provider_reference=provider_reference.strip(),
                provider_transaction_id=provider_transaction_id.strip(),
                customer_phone=customer_phone.strip(),
                card_type=card_type.strip(),
                check_number=check_number.strip(),
                bank_name=bank_name.strip(),
                issuer_name=issuer_name.strip(),
                instrument_issue_date=instrument_issue_date,
                transfer_date=transfer_date,
                recipient_account_mask=recipient_account_mask.strip(),
                instrument_status=instrument_status.strip().upper(),
                description=description.strip(),
                notes=notes.strip(),
                recorded_by=actor,
            )
    except IntegrityError as exc:
        raise ValidationError(
            {"payment": "Une opération similaire a déjà été enregistrée."}
        ) from exc
    if subscription:
        requested_allocation = allocation_amount if allocation_amount is not None else amount
        requested_allocation = _money(requested_allocation, "allocation_amount")
        if requested_allocation > amount:
            raise ValidationError(
                {"allocation_amount": "L'affectation ne peut pas dépasser le paiement."}
            )
        PaymentAllocation.objects.create(
            payment=payment,
            subscription=subscription,
            amount=requested_allocation,
            currency=currency,
            created_by=actor,
        )

    _audit(
        payment,
        "PAYMENT_RECORDED",
        actor,
        new_values={
            "reference": payment.reference,
            "amount": str(amount),
            "currency": currency,
            "status": payment.status,
        },
    )
    return payment


@transaction.atomic
def allocate_payment(*, payment_id, subscription_id, amount, actor):
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    _require_permission(actor, payment.establishment, "add_payment")
    if payment.status != Payment.Status.PENDING:
        raise ValidationError({"payment": "Seul un paiement en attente peut être affecté."})
    subscription = Subscription.objects.select_for_update().get(pk=subscription_id)
    _validate_subscription(subscription, payment.establishment, payment.client)
    if not has_client_permission(actor, payment.client, "view_client"):
        raise ValidationError(
            {"client": "Vous n'êtes pas autorisé à accéder au dossier de ce client."}
        )
    amount = _money(amount)
    existing_allocated = payment.allocations.aggregate(total=Sum("amount"))["total"] or ZERO
    if existing_allocated + amount > payment.amount:
        raise ValidationError({"amount": "L'affectation dépasse le montant du paiement."})
    if payment.currency != subscription.currency:
        raise ValidationError({"currency": "La devise du paiement et de la souscription diffère."})
    if PaymentAllocation.objects.filter(payment=payment, subscription=subscription).exists():
        raise ValidationError({"payment": "Ce paiement est déjà affecté à cette souscription."})
    PaymentAllocation.objects.create(
        payment=payment,
        subscription=subscription,
        amount=amount,
        currency=payment.currency,
        created_by=actor,
    )
    _audit(
        payment,
        "PAYMENT_ALLOCATED",
        actor,
        new_values={"subscription_id": str(subscription.pk), "amount": str(amount)},
    )
    return payment


def _confirmed_allocated_amount(subscription, *, exclude_payment=None):
    allocations = PaymentAllocation.objects.filter(
        subscription=subscription,
        payment__status__in=[
            Payment.Status.CONFIRMED,
            Payment.Status.PARTIALLY_REFUNDED,
            Payment.Status.REFUNDED,
        ],
    )
    if exclude_payment is not None:
        allocations = allocations.exclude(payment=exclude_payment)
    total = ZERO
    for allocation in allocations.select_related("payment"):
        payment = allocation.payment
        refunded = payment.refunds.filter(
            status=Refund.Status.CONFIRMED
        ).aggregate(total=Sum("amount"))["total"] or ZERO
        refunded_share = (
            refunded * allocation.amount / payment.amount
        ).quantize(CENT)
        total += max(ZERO, allocation.amount - refunded_share)
    return total


def _validate_allocation_capacity(payment):
    for allocation in payment.allocations.select_related("subscription").all():
        subscription = Subscription.objects.select_for_update().get(
            pk=allocation.subscription_id
        )
        already_paid = _confirmed_allocated_amount(
            subscription,
            exclude_payment=payment,
        )
        if already_paid + allocation.amount > subscription.amount_due:
            raise ValidationError(
                {"allocation": "Le total affecté dépasse le montant dû de la souscription."}
            )


def _payment_receipt_snapshot(payment):
    org_settings = OrganizationSettings.objects.filter(
        organization=payment.organization
    ).first()
    establishment_settings = EstablishmentSettings.objects.filter(
        establishment=payment.establishment
    ).first()
    allocations = list(
        payment.allocations.select_related("subscription").all()
    )
    return {
        "organization": {
            "name": payment.organization.name,
            "legal_name": (
                org_settings.legal_name or payment.organization.legal_name
                if org_settings
                else payment.organization.legal_name
            ),
            "address": org_settings.address if org_settings else "",
            "phone": org_settings.phone if org_settings else "",
            "email": org_settings.email if org_settings else "",
        },
        "establishment": {
            "name": (
                establishment_settings.display_name or payment.establishment.name
                if establishment_settings
                else payment.establishment.name
            ),
            "address": establishment_settings.address if establishment_settings else "",
            "phone": establishment_settings.phone if establishment_settings else "",
            "email": establishment_settings.email if establishment_settings else "",
            "receipt_footer": (
                establishment_settings.receipt_footer if establishment_settings else ""
            ),
        },
        "client": {
            "name": str(payment.client),
            "email": payment.client.email,
            "phone": payment.client.phone,
        },
        "payment": {
            "reference": payment.reference,
            "amount": str(payment.amount),
            "currency": payment.currency,
            "method": payment.payment_method.name,
            "created_at": payment.confirmed_at.isoformat(),
            "recorded_by": (
                payment.recorded_by.get_full_name()
                or payment.recorded_by.email
                if payment.recorded_by
                else ""
            ),
        },
        "allocations": [
            {
                "subscription_number": allocation.subscription.number,
                "amount": str(allocation.amount),
                "currency": allocation.currency,
                "amount_due": str(allocation.subscription.amount_due),
                "remaining_due": str(
                    max(
                        ZERO,
                        allocation.subscription.amount_due
                        - _confirmed_allocated_amount(allocation.subscription),
                    )
                ),
            }
            for allocation in allocations
        ],
    }


def _issue_receipt(payment):
    receipt, created = Receipt.objects.get_or_create(
        payment=payment,
        defaults={
            "reference": f"RCT-{uuid.uuid4().hex.upper()}",
            "snapshot": _payment_receipt_snapshot(payment),
        },
    )
    if created and payment.establishment.settings.logo:
        logo = payment.establishment.settings.logo
        try:
            logo.open("rb")
            receipt.logo_snapshot.save(
                f"{receipt.reference}.{logo.name.rsplit('.', 1)[-1]}",
                logo.file,
                save=False,
            )
            Receipt.objects.filter(pk=receipt.pk).update(
                logo_snapshot=receipt.logo_snapshot.name
            )
        finally:
            logo.close()
    return receipt


@transaction.atomic
def confirm_payment(payment_id, actor, **confirmation_data):
    payment = Payment.objects.select_for_update(of=("self",)).select_related(
        "establishment",
        "payment_method",
        "cash_session__cash_register",
    ).get(pk=payment_id)
    _require_permission(actor, payment.establishment, "confirm_payment")
    if payment.status != Payment.Status.PENDING:
        raise ValidationError({"status": "Seul un paiement en attente peut être confirmé."})
    if not has_client_permission(actor, payment.client, "view_client"):
        raise ValidationError(
            {"client": "Vous n'êtes pas autorisé à accéder au dossier de ce client."}
        )

    allowed_confirmation_fields = {
        "provider_reference",
        "provider_transaction_id",
        "customer_phone",
        "card_type",
        "check_number",
        "bank_name",
        "instrument_issue_date",
        "transfer_date",
        "instrument_status",
    }
    for field, value in confirmation_data.items():
        if field not in allowed_confirmation_fields:
            raise ValidationError({"confirmation": "Champ de confirmation non autorisé."})
        if isinstance(value, str):
            value = value.strip()
            if field == "instrument_status":
                value = value.upper()
        setattr(payment, field, value)

    method_code = payment.payment_method.code
    if method_code in {"MTN_MOMO", "MOOV_MONEY", "CARD"} and not (
        payment.provider_reference or payment.provider_transaction_id
    ):
        raise ValidationError(
            {"provider_reference": "Une référence de transaction est requise pour confirmer ce paiement."}
        )
    if method_code == "CHECK" and payment.instrument_status != "CLEARED":
        raise ValidationError(
            {"instrument_status": "Le chèque doit être marqué encaissé avant confirmation."}
        )
    if method_code == "CHECK" and not (payment.check_number and payment.bank_name):
        raise ValidationError(
            {"check_number": "Le numéro du chèque et le nom de la banque sont obligatoires."}
        )
    if method_code == "BANK_TRANSFER" and payment.instrument_status != "CONFIRMED":
        raise ValidationError(
            {"instrument_status": "Le virement doit être confirmé avant validation."}
        )
    if method_code == "BANK_TRANSFER" and not (
        payment.provider_reference and payment.bank_name and payment.transfer_date
    ):
        raise ValidationError(
            {"provider_reference": "La banque, la référence et la date du virement sont requises."}
        )
    if method_code == "CASH":
        session = _open_cash_session(payment.establishment, payment.cash_session_id)
        if session.cash_register.currency != payment.currency:
            raise ValidationError({"currency": "La devise de la caisse ne correspond pas au paiement."})

    _validate_allocation_capacity(payment)
    now = timezone.now()
    payment.status = Payment.Status.CONFIRMED
    payment.confirmed_at = now
    payment.confirmed_by = actor
    payment.save(
        update_fields=[
            "status",
            "confirmed_at",
            "confirmed_by",
            "provider_reference",
            "provider_transaction_id",
            "customer_phone",
            "card_type",
            "check_number",
            "bank_name",
            "instrument_issue_date",
            "transfer_date",
            "instrument_status",
            "updated_at",
        ]
    )
    if method_code == "CASH":
        CashMovement.objects.create(
            organization=payment.organization,
            establishment=payment.establishment,
            cash_register=session.cash_register,
            session=session,
            movement_type=CashMovement.Type.PAYMENT_IN,
            amount=payment.amount,
            currency=payment.currency,
            reference=payment.reference,
            description=f"Paiement {payment.reference}",
            payment=payment,
            created_by=actor,
        )
    receipt = _issue_receipt(payment)
    _audit(
        payment,
        "PAYMENT_CONFIRMED",
        actor,
        old_values={"status": Payment.Status.PENDING},
        new_values={"status": payment.status, "confirmed_at": now.isoformat()},
    )
    from notifications.automation import queue_payment_event
    from notifications.models import NotificationEventType

    queue_payment_event(
        payment,
        NotificationEventType.PAYMENT_CONFIRMED,
        receipt=receipt,
    )

    for allocation in payment.allocations.select_related("subscription").all():
        subscription = Subscription.objects.select_for_update().get(
            pk=allocation.subscription_id
        )
        paid = _confirmed_allocated_amount(subscription)
        settings_obj = FinancialSettings.objects.filter(
            establishment=subscription.establishment
        ).first()
        percentage = Decimal("100")
        if settings_obj and settings_obj.allow_partial_subscription_activation:
            percentage = settings_obj.minimum_subscription_deposit_percent
        minimum_due = (subscription.amount_due * percentage / Decimal("100")).quantize(CENT)
        if (
            subscription.status == Subscription.Status.PENDING_PAYMENT
            and paid >= minimum_due
        ):
            from subscriptions.services import activate_after_finance_payment

            activate_after_finance_payment(subscription.pk, actor, payment)
    return payment, receipt


@transaction.atomic
def cancel_payment(payment_id, actor, reason):
    payment = Payment.objects.select_for_update().select_related("establishment").get(
        pk=payment_id
    )
    _require_permission(actor, payment.establishment, "cancel_pending_payment")
    if payment.status != Payment.Status.PENDING:
        raise ValidationError({"status": "Seul un paiement en attente peut être annulé."})
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Le motif d'annulation est obligatoire."})
    payment.status = Payment.Status.CANCELLED
    payment.notes = f"{payment.notes}\nAnnulation : {reason}".strip()
    payment.save(update_fields=["status", "notes", "updated_at"])
    _audit(
        payment,
        "PAYMENT_CANCELLED",
        actor,
        old_values={"status": Payment.Status.PENDING},
        new_values={"status": payment.status},
        reason=reason,
    )
    return payment


@transaction.atomic
def fail_payment(payment_id, actor, reason):
    payment = Payment.objects.select_for_update().select_related("establishment").get(
        pk=payment_id
    )
    _require_permission(actor, payment.establishment, "fail_payment")
    if payment.status != Payment.Status.PENDING:
        raise ValidationError({"status": "Seul un paiement en attente peut échouer."})
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Le motif de l'échec est obligatoire."})
    payment.status = Payment.Status.FAILED
    payment.notes = f"{payment.notes}\nÉchec : {reason}".strip()
    payment.save(update_fields=["status", "notes", "updated_at"])
    _audit(
        payment,
        "PAYMENT_FAILED",
        actor,
        old_values={"status": Payment.Status.PENDING},
        new_values={"status": payment.status},
        reason=reason,
    )
    from notifications.automation import queue_payment_event
    from notifications.models import NotificationEventType

    queue_payment_event(payment, NotificationEventType.PAYMENT_FAILED)
    return payment


@transaction.atomic
def create_refund(
    *,
    payment_id,
    amount,
    reason,
    payment_method,
    actor,
    cash_session_id=None,
    provider_reference="",
):
    payment = Payment.objects.select_for_update().select_related(
        "establishment",
        "payment_method",
    ).get(pk=payment_id)
    _require_permission(actor, payment.establishment, "create_refund")
    if payment.status not in {
        Payment.Status.CONFIRMED,
        Payment.Status.PARTIALLY_REFUNDED,
    }:
        raise ValidationError({"payment": "Seul un paiement encaissé peut être remboursé."})
    amount = _money(amount)
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Le motif du remboursement est obligatoire."})
    if payment_method.code != payment.payment_method.code:
        raise ValidationError(
            {"payment_method": "Le remboursement doit utiliser le moyen du paiement d'origine."}
        )
    _method_for_establishment(payment.establishment, payment_method)
    if provider_reference and Refund.objects.filter(
        organization=payment.organization,
        payment_method=payment_method,
        provider_reference=provider_reference.strip(),
    ).exists():
        raise ValidationError(
            {"provider_reference": "Cette référence de remboursement existe déjà."}
        )
    total_refunded = payment.refunds.filter(status=Refund.Status.CONFIRMED).aggregate(
        total=Sum("amount")
    )["total"] or ZERO
    if total_refunded + amount > payment.amount:
        raise ValidationError(
            {"amount": "Le total remboursé dépasse le montant confirmé du paiement."}
        )
    cash_session = None
    if payment_method.code == "CASH":
        cash_session = _open_cash_session(payment.establishment, cash_session_id)
        if cash_session.cash_register.currency != payment.currency:
            raise ValidationError({"currency": "La devise de la caisse ne correspond pas au remboursement."})
    elif cash_session_id:
        raise ValidationError(
            {"cash_session_id": "Seul un remboursement en espèces est associé à une caisse."}
        )
    refund = Refund.objects.create(
        organization=payment.organization,
        establishment=payment.establishment,
        payment=payment,
        payment_method=payment_method,
        cash_session=cash_session,
        amount=amount,
        currency=payment.currency,
        reason=reason,
        provider_reference=provider_reference.strip(),
        created_by=actor,
    )
    _audit(
        refund,
        "REFUND_RECORDED",
        actor,
        new_values={"reference": refund.reference, "amount": str(amount), "status": refund.status},
        reason=reason,
    )
    return refund


@transaction.atomic
def confirm_refund(refund_id, actor):
    refund = Refund.objects.select_for_update(of=("self",)).select_related(
        "payment__establishment",
        "payment__payment_method",
        "payment_method",
        "cash_session__cash_register",
    ).get(pk=refund_id)
    payment = Payment.objects.select_for_update().get(pk=refund.payment_id)
    _require_permission(actor, refund.establishment, "confirm_refund")
    if refund.status != Refund.Status.PENDING:
        raise ValidationError({"status": "Seul un remboursement en attente peut être confirmé."})
    total_refunded = payment.refunds.filter(status=Refund.Status.CONFIRMED).aggregate(
        total=Sum("amount")
    )["total"] or ZERO
    if total_refunded + refund.amount > payment.amount:
        raise ValidationError({"amount": "Le remboursement dépasse le montant encaissé."})
    session = None
    if refund.payment_method.code == "CASH":
        session = _open_cash_session(refund.establishment, refund.cash_session_id)
    refund.status = Refund.Status.CONFIRMED
    refund.confirmed_by = actor
    refund.confirmed_at = timezone.now()
    refund.save(update_fields=["status", "confirmed_by", "confirmed_at", "updated_at"])
    if session:
        CashMovement.objects.create(
            organization=refund.organization,
            establishment=refund.establishment,
            cash_register=session.cash_register,
            session=session,
            movement_type=CashMovement.Type.REFUND_OUT,
            amount=refund.amount,
            currency=refund.currency,
            reference=refund.reference,
            description=f"Remboursement {refund.reference}",
            refund=refund,
            created_by=actor,
        )
    total_refunded += refund.amount
    payment.status = (
        Payment.Status.REFUNDED
        if total_refunded == payment.amount
        else Payment.Status.PARTIALLY_REFUNDED
    )
    payment.save(update_fields=["status", "updated_at"])
    receipt = RefundReceipt.objects.create(
        refund=refund,
        reference=f"RRC-{uuid.uuid4().hex.upper()}",
        snapshot={
            "refund": {
                "reference": refund.reference,
                "amount": str(refund.amount),
                "currency": refund.currency,
                "reason": refund.reason,
                "confirmed_at": refund.confirmed_at.isoformat(),
                "payment_reference": payment.reference,
            },
            "organization": payment.organization.name,
            "establishment": payment.establishment.name,
            "client": str(payment.client),
        },
    )
    _audit(
        refund,
        "REFUND_CONFIRMED",
        actor,
        old_values={"status": Refund.Status.PENDING},
        new_values={"status": refund.status, "confirmed_at": refund.confirmed_at.isoformat()},
    )
    _audit(
        payment,
        "PAYMENT_REFUNDED",
        actor,
        old_values={"status": Payment.Status.CONFIRMED},
        new_values={"status": payment.status, "total_refunded": str(total_refunded)},
    )
    return refund, receipt


@transaction.atomic
def cancel_refund(refund_id, actor, reason):
    refund = Refund.objects.select_for_update().select_related("establishment").get(
        pk=refund_id
    )
    _require_permission(actor, refund.establishment, "cancel_pending_refund")
    if refund.status != Refund.Status.PENDING:
        raise ValidationError({"status": "Seul un remboursement en attente peut être annulé."})
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Le motif d'annulation est obligatoire."})
    refund.status = Refund.Status.CANCELLED
    refund.reason = f"{refund.reason}\nAnnulation : {reason}"
    refund.save(update_fields=["status", "reason", "updated_at"])
    _audit(
        refund,
        "REFUND_CANCELLED",
        actor,
        old_values={"status": Refund.Status.PENDING},
        new_values={"status": refund.status},
        reason=reason,
    )
    return refund


@transaction.atomic
def fail_refund(refund_id, actor, reason):
    refund = Refund.objects.select_for_update().select_related("establishment").get(
        pk=refund_id
    )
    _require_permission(actor, refund.establishment, "fail_refund")
    if refund.status != Refund.Status.PENDING:
        raise ValidationError({"status": "Seul un remboursement en attente peut échouer."})
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Le motif de l'échec est obligatoire."})
    refund.status = Refund.Status.FAILED
    refund.reason = f"{refund.reason}\nÉchec : {reason}"
    refund.save(update_fields=["status", "reason", "updated_at"])
    _audit(
        refund,
        "REFUND_FAILED",
        actor,
        old_values={"status": Refund.Status.PENDING},
        new_values={"status": refund.status},
        reason=reason,
    )
    return refund


@transaction.atomic
def open_cash_session(*, cash_register_id, opening_amount, actor, comment=""):
    cash_register = CashRegister.objects.select_for_update().select_related(
        "establishment"
    ).get(pk=cash_register_id)
    _require_permission(actor, cash_register.establishment, "open_cash_session")
    if not cash_register.is_active:
        raise ValidationError({"cash_register": "Cette caisse est désactivée."})
    if not isinstance(opening_amount, Decimal) or not opening_amount.is_finite() or opening_amount < ZERO:
        raise ValidationError({"opening_amount": "Le fonds initial doit être positif ou nul."})
    if opening_amount != opening_amount.quantize(CENT):
        raise ValidationError({"opening_amount": "Le fonds initial ne peut pas dépasser deux décimales."})
    if CashSession.objects.filter(
        cash_register=cash_register,
        status=CashSession.Status.OPEN,
    ).exists():
        raise ValidationError({"cash_register": "Une session est déjà ouverte pour cette caisse."})
    session = CashSession.objects.create(
        organization=cash_register.organization,
        establishment=cash_register.establishment,
        cash_register=cash_register,
        opened_by=actor,
        opening_amount=opening_amount,
        opening_comment=comment.strip(),
    )
    if opening_amount:
        CashMovement.objects.create(
            organization=session.organization,
            establishment=session.establishment,
            cash_register=cash_register,
            session=session,
            movement_type=CashMovement.Type.OPENING_BALANCE,
            amount=opening_amount,
            currency=cash_register.currency,
            description="Fonds initial",
            created_by=actor,
        )
    _audit(
        session,
        "CASH_SESSION_OPENED",
        actor,
        new_values={"opening_amount": str(opening_amount), "currency": cash_register.currency},
    )
    return session


def cash_session_totals(session):
    movements = session.movements.exclude(
        movement_type=CashMovement.Type.OPENING_BALANCE
    ).values("movement_type").annotate(total=Sum("amount"))
    totals = {row["movement_type"]: row["total"] for row in movements}
    incoming_types = {
        CashMovement.Type.PAYMENT_IN,
        CashMovement.Type.CASH_IN,
        CashMovement.Type.ADJUSTMENT_IN,
    }
    outgoing_types = {
        CashMovement.Type.REFUND_OUT,
        CashMovement.Type.EXPENSE_OUT,
        CashMovement.Type.CASH_OUT,
        CashMovement.Type.ADJUSTMENT_OUT,
    }
    total_in = sum((totals.get(item, ZERO) for item in incoming_types), ZERO)
    total_out = sum((totals.get(item, ZERO) for item in outgoing_types), ZERO)
    theoretical = session.opening_amount + total_in - total_out
    return {"total_in": total_in, "total_out": total_out, "theoretical_amount": theoretical}


@transaction.atomic
def close_cash_session(*, session_id, counted_amount, actor, comment=""):
    session = CashSession.objects.select_for_update().select_related(
        "cash_register",
        "establishment",
    ).get(pk=session_id)
    _require_permission(actor, session.establishment, "close_cash_session")
    if session.status != CashSession.Status.OPEN:
        raise ValidationError({"status": "Cette session est déjà clôturée."})
    has_pending_cash_payment = Payment.objects.filter(
        cash_session=session,
        payment_method__code="CASH",
        status=Payment.Status.PENDING,
    ).exists()
    has_pending_cash_refund = Refund.objects.filter(
        cash_session=session,
        payment_method__code="CASH",
        status=Refund.Status.PENDING,
    ).exists()
    if has_pending_cash_payment or has_pending_cash_refund:
        raise ValidationError(
            {
                "pending_operations": (
                    "Des paiements ou remboursements en espèces sont encore en attente. "
                    "Confirmez-les, annulez-les ou marquez-les en échec avant de clôturer la caisse."
                )
            }
        )
    if not isinstance(counted_amount, Decimal) or not counted_amount.is_finite() or counted_amount < ZERO:
        raise ValidationError({"counted_amount": "Le montant compté doit être positif ou nul."})
    if counted_amount != counted_amount.quantize(CENT):
        raise ValidationError({"counted_amount": "Le montant compté ne peut pas dépasser deux décimales."})
    totals = cash_session_totals(session)
    variance = counted_amount - totals["theoretical_amount"]
    settings_obj = FinancialSettings.objects.filter(
        establishment=session.establishment
    ).first()
    if variance != ZERO and (settings_obj is None or settings_obj.cash_variance_comment_required) and not comment.strip():
        raise ValidationError({"comment": "Un commentaire est obligatoire en cas d'écart."})
    closed_at = timezone.now()
    closure = CashSessionClosure.objects.create(
        session=session,
        closed_by=actor,
        opening_amount=session.opening_amount,
        total_in=totals["total_in"],
        total_out=totals["total_out"],
        theoretical_amount=totals["theoretical_amount"],
        counted_amount=counted_amount,
        variance=variance,
        comment=comment.strip(),
        closed_at=closed_at,
    )
    session.status = CashSession.Status.CLOSED
    session.closed_at = closed_at
    session.closed_by = actor
    session.theoretical_amount = totals["theoretical_amount"]
    session.counted_amount = counted_amount
    session.variance = variance
    session.closing_comment = comment.strip()
    session.save(
        update_fields=[
            "status",
            "closed_at",
            "closed_by",
            "theoretical_amount",
            "counted_amount",
            "variance",
            "closing_comment",
            "updated_at",
        ]
    )
    _audit(
        session,
        "CASH_SESSION_CLOSED",
        actor,
        new_values={
            "theoretical_amount": str(totals["theoretical_amount"]),
            "counted_amount": str(counted_amount),
            "variance": str(variance),
        },
        reason=comment.strip(),
    )
    return session, closure


@transaction.atomic
def reopen_cash_session(*, session_id, actor, reason):
    session = CashSession.objects.select_for_update().select_related(
        "establishment"
    ).get(pk=session_id)
    _require_permission(actor, session.establishment, "reopen_cash_session")
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Le motif de réouverture est obligatoire."})
    if session.status != CashSession.Status.CLOSED:
        raise ValidationError({"status": "Seule une session clôturée peut être rouverte."})
    session.status = CashSession.Status.OPEN
    session.closed_at = None
    session.closed_by = None
    session.theoretical_amount = None
    session.counted_amount = None
    session.variance = None
    session.closing_comment = ""
    session.save(
        update_fields=[
            "status",
            "closed_at",
            "closed_by",
            "theoretical_amount",
            "counted_amount",
            "variance",
            "closing_comment",
            "updated_at",
        ]
    )
    _audit(
        session,
        "CASH_SESSION_REOPENED",
        actor,
        old_values={"status": CashSession.Status.CLOSED},
        new_values={"status": session.status},
        reason=reason,
    )
    return session


@transaction.atomic
def record_cash_movement(*, session_id, movement_type, amount, description, actor):
    session = CashSession.objects.select_for_update().select_related(
        "cash_register",
        "establishment",
    ).get(pk=session_id)
    _require_permission(actor, session.establishment, "manage_cash_movements")
    if session.status != CashSession.Status.OPEN:
        raise ValidationError({"session": "Une session ouverte est requise."})
    if movement_type not in {
        CashMovement.Type.CASH_IN,
        CashMovement.Type.CASH_OUT,
        CashMovement.Type.ADJUSTMENT_IN,
        CashMovement.Type.ADJUSTMENT_OUT,
    }:
        raise ValidationError({"movement_type": "Type de mouvement manuel non autorisé."})
    amount = _money(amount)
    movement = CashMovement.objects.create(
        organization=session.organization,
        establishment=session.establishment,
        cash_register=session.cash_register,
        session=session,
        movement_type=movement_type,
        amount=amount,
        currency=session.cash_register.currency,
        description=description.strip(),
        created_by=actor,
    )
    _audit(
        session,
        "CASH_MOVEMENT_RECORDED",
        actor,
        new_values={"movement_type": movement_type, "amount": str(amount)},
        reason=description.strip(),
    )
    return movement


@transaction.atomic
def create_expense(*, establishment, category, amount, currency, actor, **fields):
    _require_permission(actor, establishment, "add_expense")
    amount = _money(amount)
    if category.organization_id != establishment.organization_id:
        raise ValidationError({"category_id": "La catégorie appartient à une autre organisation."})
    if currency != _operational_currency(establishment):
        raise ValidationError({"currency": "La dépense doit utiliser la devise de l'établissement."})
    expense = Expense.objects.create(
        organization=establishment.organization,
        establishment=establishment,
        category=category,
        amount=amount,
        currency=currency,
        created_by=actor,
        **fields,
    )
    _audit(
        expense,
        "EXPENSE_CREATED",
        actor,
        new_values={"reference": expense.reference, "amount": str(amount), "status": expense.status},
    )
    return expense


@transaction.atomic
def update_expense(expense_id, actor, **fields):
    expense = Expense.objects.select_for_update().select_related(
        "establishment",
        "category",
    ).get(pk=expense_id)
    _require_permission(actor, expense.establishment, "add_expense")
    if expense.status != Expense.Status.DRAFT:
        raise ValidationError({"status": "Seule une dépense en brouillon peut être modifiée."})
    old_values = {
        "label": expense.label,
        "amount": str(expense.amount),
        "currency": expense.currency,
        "category_id": str(expense.category_id),
    }
    if "category" in fields:
        category = fields.pop("category")
        if category.organization_id != expense.organization_id:
            raise ValidationError({"category": "La catégorie appartient à une autre organisation."})
        expense.category = category
    if "amount" in fields:
        fields["amount"] = _money(fields["amount"])
    if "currency" in fields and fields["currency"] != _operational_currency(expense.establishment):
        raise ValidationError({"currency": "La dépense doit utiliser la devise de l'établissement."})
    for field, value in fields.items():
        setattr(expense, field, value)
    expense.save()
    _audit(
        expense,
        "EXPENSE_UPDATED",
        actor,
        old_values=old_values,
        new_values={
            "label": expense.label,
            "amount": str(expense.amount),
            "currency": expense.currency,
            "category_id": str(expense.category_id),
        },
    )
    return expense


@transaction.atomic
def submit_expense(expense_id, actor):
    expense = Expense.objects.select_for_update().select_related("establishment").get(pk=expense_id)
    _require_permission(actor, expense.establishment, "add_expense")
    if expense.status != Expense.Status.DRAFT:
        raise ValidationError({"status": "Seule une dépense en brouillon peut être soumise."})
    expense.status = Expense.Status.PENDING_APPROVAL
    expense.save(update_fields=["status", "updated_at"])
    _audit(
        expense,
        "EXPENSE_SUBMITTED",
        actor,
        old_values={"status": Expense.Status.DRAFT},
        new_values={"status": expense.status},
    )
    return expense


@transaction.atomic
def approve_expense(expense_id, actor):
    expense = Expense.objects.select_for_update().select_related("establishment").get(pk=expense_id)
    _require_permission(actor, expense.establishment, "approve_expense")
    if expense.status != Expense.Status.PENDING_APPROVAL:
        raise ValidationError({"status": "Cette dépense ne peut pas être validée."})
    expense.status = Expense.Status.APPROVED
    expense.approved_by = actor
    expense.save(update_fields=["status", "approved_by", "updated_at"])
    _audit(expense, "EXPENSE_APPROVED", actor, new_values={"status": expense.status})
    return expense


@transaction.atomic
def pay_expense(expense_id, actor, payment_method, *, cash_session_id=None):
    expense = Expense.objects.select_for_update().select_related("establishment").get(pk=expense_id)
    _require_permission(actor, expense.establishment, "pay_expense")
    if expense.status != Expense.Status.APPROVED:
        raise ValidationError({"status": "Seule une dépense validée peut être payée."})
    _method_for_establishment(expense.establishment, payment_method)
    session = None
    if payment_method.code == "CASH":
        session = _open_cash_session(expense.establishment, cash_session_id)
        if session.cash_register.currency != expense.currency:
            raise ValidationError({"currency": "La devise de la caisse ne correspond pas à la dépense."})
    elif cash_session_id:
        raise ValidationError({"cash_session_id": "Seul un paiement en espèces utilise une caisse."})
    expense.payment_method = payment_method
    expense.cash_session = session
    expense.status = Expense.Status.PAID
    expense.paid_by = actor
    expense.paid_at = timezone.now()
    expense.save(
        update_fields=[
            "payment_method",
            "cash_session",
            "status",
            "paid_by",
            "paid_at",
            "updated_at",
        ]
    )
    if session:
        CashMovement.objects.create(
            organization=expense.organization,
            establishment=expense.establishment,
            cash_register=session.cash_register,
            session=session,
            movement_type=CashMovement.Type.EXPENSE_OUT,
            amount=expense.amount,
            currency=expense.currency,
            reference=expense.reference,
            description=f"Dépense {expense.reference} — {expense.label}",
            expense=expense,
            created_by=actor,
        )
    _audit(
        expense,
        "EXPENSE_PAID",
        actor,
        old_values={"status": Expense.Status.APPROVED},
        new_values={"status": expense.status, "payment_method": payment_method.code},
    )
    return expense


@transaction.atomic
def cancel_expense(expense_id, actor, reason):
    expense = Expense.objects.select_for_update().select_related("establishment").get(pk=expense_id)
    _require_permission(actor, expense.establishment, "cancel_expense")
    if expense.status in {Expense.Status.PAID, Expense.Status.CANCELLED}:
        raise ValidationError({"status": "Une dépense payée ou déjà annulée ne peut pas être annulée."})
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Le motif d'annulation est obligatoire."})
    expense.status = Expense.Status.CANCELLED
    expense.cancellation_reason = reason
    expense.save(update_fields=["status", "cancellation_reason", "updated_at"])
    _audit(
        expense,
        "EXPENSE_CANCELLED",
        actor,
        new_values={"status": expense.status},
        reason=reason,
    )
    return expense


def financial_dashboard(establishments, start=None, end=None):
    payments = Payment.objects.filter(
        establishment__in=establishments,
        status__in=[Payment.Status.CONFIRMED, Payment.Status.PARTIALLY_REFUNDED, Payment.Status.REFUNDED],
    )
    expenses = Expense.objects.filter(
        establishment__in=establishments,
        status=Expense.Status.PAID,
    )
    refunds = Refund.objects.filter(
        establishment__in=establishments,
        status=Refund.Status.CONFIRMED,
    )
    pending = Payment.objects.filter(
        establishment__in=establishments,
        status=Payment.Status.PENDING,
    )
    subscriptions = Subscription.objects.filter(
        establishment__in=establishments,
        status__in=[
            Subscription.Status.PENDING_PAYMENT,
            Subscription.Status.SCHEDULED,
            Subscription.Status.ACTIVE,
        ],
    ).select_related("establishment")
    if start:
        payments = payments.filter(confirmed_at__date__gte=start)
        expenses = expenses.filter(paid_at__date__gte=start)
        refunds = refunds.filter(confirmed_at__date__gte=start)
        pending = pending.filter(created_at__date__gte=start)
        subscriptions = subscriptions.filter(subscribed_at__date__gte=start)
    if end:
        payments = payments.filter(confirmed_at__date__lte=end)
        expenses = expenses.filter(paid_at__date__lte=end)
        refunds = refunds.filter(confirmed_at__date__lte=end)
        pending = pending.filter(created_at__date__lte=end)
        subscriptions = subscriptions.filter(subscribed_at__date__lte=end)
    group_total = lambda queryset, field: list(
        queryset.values(field).annotate(total=Sum("amount")).order_by(field)
    )
    revenue = group_total(payments, "currency")
    expense_totals = group_total(expenses, "currency")
    refund_totals = group_total(refunds, "currency")
    by_currency = {}
    for row in revenue:
        by_currency[row["currency"]] = row["total"]
    for row in expense_totals:
        by_currency.setdefault(row["currency"], ZERO)
        by_currency[row["currency"]] -= row["total"]
    for row in refund_totals:
        by_currency.setdefault(row["currency"], ZERO)
        by_currency[row["currency"]] -= row["total"]
    unpaid_by_currency = {}
    unpaid_count = 0
    subscriptions = subscriptions.prefetch_related(
        "payment_allocations__payment__refunds"
    )
    for subscription in subscriptions:
        paid = ZERO
        for allocation in subscription.payment_allocations.all():
            payment = allocation.payment
            if payment.status not in {
                Payment.Status.CONFIRMED,
                Payment.Status.PARTIALLY_REFUNDED,
                Payment.Status.REFUNDED,
            }:
                continue
            refunded = sum(
                (
                    refund.amount
                    for refund in payment.refunds.all()
                    if refund.status == Refund.Status.CONFIRMED
                ),
                ZERO,
            )
            refunded_share = (refunded * allocation.amount / payment.amount).quantize(CENT)
            paid += max(ZERO, allocation.amount - refunded_share)
        remaining = max(ZERO, subscription.amount_due - paid)
        if remaining:
            unpaid_count += 1
            unpaid_by_currency[subscription.currency] = (
                unpaid_by_currency.get(subscription.currency, ZERO) + remaining
            )
    return {
        "revenue_by_currency": revenue,
        "expenses_by_currency": expense_totals,
        "refunds_by_currency": refund_totals,
        "net_operations_by_currency": [
            {"currency": currency, "total": amount}
            for currency, amount in sorted(by_currency.items())
        ],
        "pending_payments_by_currency": group_total(pending, "currency"),
        "unpaid_subscriptions_by_currency": [
            {"currency": currency, "total": amount}
            for currency, amount in sorted(unpaid_by_currency.items())
        ],
        "payment_count": payments.count(),
        "refund_count": refunds.count(),
        "expense_count": expenses.count(),
        "pending_payment_count": pending.count(),
        "unpaid_subscription_count": unpaid_count,
    }


def _date(value):
    if value in (None, ""):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError) as exc:
        raise ValidationError({"date": "Date attendue au format AAAA-MM-JJ."}) from exc


def parse_report_dates(start, end):
    parsed_start = _date(start)
    parsed_end = _date(end)
    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise ValidationError({"end": "La date de fin doit être postérieure à la date de début."})
    return parsed_start, parsed_end


def report_period_dates(period, start=None, end=None):
    today = timezone.localdate()
    period = (period or "custom").strip().lower()
    if period == "today":
        return today, today
    if period == "yesterday":
        yesterday = today - timedelta(days=1)
        return yesterday, yesterday
    if period == "this_week":
        return today - timedelta(days=today.weekday()), today
    if period == "this_month":
        return today.replace(day=1), today
    if period == "last_month":
        last_day_previous_month = today.replace(day=1) - timedelta(days=1)
        return last_day_previous_month.replace(day=1), last_day_previous_month
    if period == "this_year":
        return today.replace(month=1, day=1), today
    if period != "custom":
        raise ValidationError({"period": "Période non reconnue."})
    return parse_report_dates(start, end)
