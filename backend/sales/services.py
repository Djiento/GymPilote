from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from finance.models import Payment, PaymentMethod
from finance.services import record_payment, confirm_payment
from inventory.models import StockBalance, StockMovement
from .models import Sale, SaleReturnLine
from .permissions import can_manage_sales
from .models import SaleReturn
from finance.services import create_refund, confirm_refund
from django.db import IntegrityError


ZERO = Decimal("0")


def _require(actor, establishment, codename="manage_sales"):
    if not can_manage_sales(actor, establishment, codename):
        raise ValidationError({"permission": "Vous n'êtes pas autorisé à effectuer une vente."})


@transaction.atomic
def finalize_sale(*, sale, actor, payment_method_code=None, cash_session_id=None, idempotency_key="", auto_confirm=False):
    _require(actor, sale.establishment)
    sale = Sale.objects.select_for_update().select_related("establishment", "organization").get(pk=sale.pk)
    if sale.status not in {Sale.Status.DRAFT, Sale.Status.PENDING_PAYMENT}:
        raise ValidationError({"status": "Cette vente ne peut pas être finalisée."})
    if not sale.lines.exists():
        raise ValidationError({"lines": "Une vente doit contenir au moins un produit."})

    if payment_method_code:
        if sale.client_id is None:
            sale.status = Sale.Status.PENDING_PAYMENT
            sale.save(update_fields=["status", "updated_at"])
            raise ValidationError({"client_id": "Une vente sans adhérent doit utiliser un paiement local explicite hors module Finance."})
        try:
            method = PaymentMethod.objects.get(code=payment_method_code, is_active=True)
        except PaymentMethod.DoesNotExist:
            raise ValidationError({"payment_method": "Moyen de paiement introuvable ou désactivé."})
        payment = record_payment(
            establishment=sale.establishment,
            client=sale.client,
            payment_method=method,
            amount=sale.total,
            actor=actor,
            currency=sale.currency,
            cash_session_id=cash_session_id,
            idempotency_key=idempotency_key or sale.idempotency_key,
            description=f"Vente {sale.number}",
        )
        sale.payment = payment
        if auto_confirm:
            payment = confirm_payment(payment.pk, actor)
        else:
            sale.status = Sale.Status.PENDING_PAYMENT
            sale.save(update_fields=["payment", "status", "updated_at"])
            return sale

    if sale.payment is not None and sale.payment.status != Payment.Status.CONFIRMED:
        raise ValidationError({"payment": "La vente ne peut pas être finalisée avant confirmation du paiement."})

    for line in sale.lines.select_for_update().select_related("product").order_by("product_id"):
        if not line.product.is_active:
            raise ValidationError({"product": "Un produit archivé ne peut pas être vendu."})
        balance = StockBalance.objects.select_for_update().filter(
            establishment=sale.establishment,
            product=line.product,
        ).first()
        if not balance or balance.quantity < line.quantity:
            raise ValidationError({"stock": "Stock insuffisant pour ce produit."})
        balance.quantity -= line.quantity
        balance.save(update_fields=["quantity"])
        StockMovement.objects.create(
            organization=sale.organization,
            establishment=sale.establishment,
            product=line.product,
            movement_type=StockMovement.Type.SALE,
            quantity=line.quantity,
            unit_cost=balance.average_cost,
            source_type="sale",
            source_id=sale.pk,
            reason="Sortie après vente",
            actor=actor,
        )
    sale.status = Sale.Status.FINALIZED
    sale.save(update_fields=["status", "updated_at"])
    return sale


@transaction.atomic
def confirm_sale_payment(*, sale, actor):
    _require(actor, sale.establishment)
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status != Sale.Status.PENDING_PAYMENT or sale.payment_id is None:
        raise ValidationError({"status": "Cette vente n'attend pas un paiement financier."})
    payment = confirm_payment(sale.payment_id, actor)
    sale.payment = payment
    sale.save(update_fields=["payment"])
    return finalize_sale(sale=sale, actor=actor)


@transaction.atomic
def cancel_sale(*, sale, actor, reason=""):
    _require(actor, sale.establishment)
    if sale.status == Sale.Status.FINALIZED:
        raise ValidationError({"status": "Une vente finalisée ne peut pas être annulée directement."})
    sale.status = Sale.Status.CANCELLED
    sale.save(update_fields=["status", "updated_at"])
    return sale


@transaction.atomic
def approve_sale_return(*, sale_return, actor, cash_session_id=None, confirm=True):
    _require(actor, sale_return.establishment, "process_returns")
    sale_return = SaleReturn.objects.select_for_update().select_related("sale").get(pk=sale_return.pk)
    if sale_return.status != SaleReturn.Status.PENDING:
        raise ValidationError({"status": "Ce retour ne peut plus être approuvé."})
    sale = Sale.objects.select_for_update().get(pk=sale_return.sale_id)
    if sale.status not in {Sale.Status.FINALIZED, Sale.Status.REFUNDED}:
        raise ValidationError({"sale": "Seule une vente finalisée peut être retournée."})
    requested_by_line = {
        row["sale_line_id"]: row["total"]
        for row in sale_return.lines.values("sale_line_id").annotate(total=Sum("quantity"))
    }
    already_returned = {
        row["sale_line_id"]: row["total"]
        for row in SaleReturnLine.objects.filter(
            sale_return__sale=sale,
            sale_return__status__in=[SaleReturn.Status.APPROVED, SaleReturn.Status.REFUNDED],
        ).values("sale_line_id").annotate(total=Sum("quantity"))
    }
    sold_quantities = dict(sale.lines.values_list("pk", "quantity"))
    if any(
        line_id not in sold_quantities
        or already_returned.get(line_id, ZERO) + quantity > sold_quantities[line_id]
        for line_id, quantity in requested_by_line.items()
    ):
        raise ValidationError({"quantity": "La quantité retournée dépasse la quantité vendue."})
    refund_amount = ZERO
    for line in sale_return.lines.select_for_update().select_related("sale_line__product").order_by("sale_line__product_id"):
        sold_line = line.sale_line
        if sold_line.sale_id != sale.pk:
            raise ValidationError({"lines": "Une ligne retournée appartient à une autre vente."})
        refund_amount += (sold_line.unit_price - sold_line.discount) * line.quantity
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            organization=sale.organization,
            establishment=sale.establishment,
            product=sold_line.product,
            defaults={"quantity": ZERO, "average_cost": ZERO},
        )
        balance.quantity += line.quantity
        balance.save(update_fields=["quantity"])
        StockMovement.objects.create(
            organization=sale.organization,
            establishment=sale.establishment,
            product=sold_line.product,
            movement_type=StockMovement.Type.CUSTOMER_RETURN,
            quantity=line.quantity,
            unit_cost=balance.average_cost,
            source_type="sale_return",
            source_id=sale_return.pk,
            reason=sale_return.reason,
            actor=actor,
        )
    if sale.payment_id is not None:
        refund = create_refund(
            payment_id=sale.payment_id,
            amount=refund_amount,
            reason=sale_return.reason,
            payment_method=sale.payment.payment_method,
            actor=actor,
            cash_session_id=cash_session_id,
        )
        if confirm:
            refund, _receipt = confirm_refund(refund.pk, actor)
        sale_return.refund = refund
    sale_return.status = SaleReturn.Status.REFUNDED if confirm and sale.payment_id else SaleReturn.Status.APPROVED
    sale_return.save(update_fields=["status", "refund"])
    # A partial return must not mark the entire sale refunded. The sale row is
    # locked above, so the aggregate includes every previously processed return.
    returned_total = SaleReturnLine.objects.filter(
        sale_return__sale=sale,
        sale_return__status__in=[SaleReturn.Status.APPROVED, SaleReturn.Status.REFUNDED],
    ).aggregate(total=Sum("quantity"))["total"] or ZERO
    sold_total = sale.lines.aggregate(total=Sum("quantity"))["total"] or ZERO
    if returned_total >= sold_total:
        sale.status = Sale.Status.REFUNDED
        sale.save(update_fields=["status", "updated_at"])
    return sale_return
