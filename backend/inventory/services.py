from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import *
from .permissions import can_manage_inventory


ZERO = Decimal("0")


def _require(actor, establishment, codename="manage_inventory"):
    if not can_manage_inventory(actor, establishment, codename):
        raise ValidationError({"permission": "Vous n'êtes pas autorisé à effectuer cette opération."})


@transaction.atomic
def receive_purchase_order(*, order, quantities, actor, idempotency_key, notes=""):
    _require(actor, order.establishment, "manage_purchase_orders")
    if not idempotency_key:
        raise ValidationError({"idempotency_key": "Une clé d'idempotence est requise."})
    # Serialize all receipts for an order, including retries with different keys.
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    existing = PurchaseReceipt.objects.select_for_update().filter(order=order, idempotency_key=idempotency_key).first()
    if existing:
        return existing
    if order.status not in {PurchaseOrder.Status.VALIDATED, PurchaseOrder.Status.PARTIALLY_RECEIVED}:
        raise ValidationError({"status": "Cette commande ne peut pas être réceptionnée."})

    receipt = PurchaseReceipt.objects.create(
        order=order,
        received_by=actor,
        idempotency_key=idempotency_key,
        notes=notes,
    )
    received_any = False
    for line in order.lines.select_for_update().select_related("product").order_by("product_id"):
        quantity = Decimal(str(quantities.get(str(line.pk), "0")))
        if quantity <= ZERO:
            continue
        remaining = line.quantity - line.received_quantity
        if quantity > remaining:
            raise ValidationError({"quantity": "La quantité reçue dépasse la quantité restante."})
        PurchaseReceiptLine.objects.create(receipt=receipt, order_line=line, quantity=quantity)
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            organization=order.organization,
            establishment=order.establishment,
            product=line.product,
            defaults={"quantity": ZERO, "average_cost": line.unit_price},
        )
        old_quantity = balance.quantity
        old_cost = balance.average_cost
        new_quantity = old_quantity + quantity
        if new_quantity:
            balance.average_cost = (
                (old_quantity * old_cost) + (quantity * line.unit_price)
            ) / new_quantity
        balance.quantity = new_quantity
        balance.save(update_fields=["quantity", "average_cost"])
        line.received_quantity = line.received_quantity + quantity
        line.save(update_fields=["received_quantity"])
        StockMovement.objects.create(
            organization=order.organization,
            establishment=order.establishment,
            product=line.product,
            movement_type=StockMovement.Type.PURCHASE,
            quantity=quantity,
            unit_cost=line.unit_price,
            source_type="purchase_order",
            source_id=order.pk,
            reason="Réception d'achat",
            actor=actor,
        )
        received_any = True
    if not received_any:
        receipt.delete()
        raise ValidationError({"quantity": "Aucune quantité reçue."})
    if all(line.received_quantity >= line.quantity for line in order.lines.all()):
        order.status = PurchaseOrder.Status.RECEIVED
    else:
        order.status = PurchaseOrder.Status.PARTIALLY_RECEIVED
    order.save(update_fields=["status", "updated_at"])
    return receipt


@transaction.atomic
def validate_purchase_order(*, order, actor):
    _require(actor, order.establishment, "manage_purchase_orders")
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status != PurchaseOrder.Status.DRAFT:
        raise ValidationError({"status": "Seule une commande brouillon peut être validée."})
    if not order.lines.exists():
        raise ValidationError({"lines": "Une commande doit contenir au moins un produit."})
    order.status = PurchaseOrder.Status.VALIDATED
    order.save(update_fields=["status", "updated_at"])
    return order


@transaction.atomic
def adjust_stock(*, establishment, product, quantity, movement_type, actor, reason=""):
    _require(actor, establishment, "manage_inventory")
    quantity = Decimal(str(quantity))
    if quantity <= ZERO:
        raise ValidationError({"quantity": "La quantité doit être strictement positive."})
    balance, _ = StockBalance.objects.select_for_update().get_or_create(
        organization=establishment.organization,
        establishment=establishment,
        product=product,
        defaults={"quantity": ZERO, "average_cost": ZERO},
    )
    if movement_type == StockMovement.Type.ADJUSTMENT_NEGATIVE:
        if balance.quantity < quantity:
            raise ValidationError({"quantity": "Stock insuffisant."})
        balance.quantity -= quantity
    elif movement_type == StockMovement.Type.ADJUSTMENT_POSITIVE:
        balance.quantity += quantity
    else:
        raise ValidationError({"movement_type": "Type d'ajustement invalide."})
    balance.save(update_fields=["quantity"])
    return StockMovement.objects.create(
        organization=establishment.organization,
        establishment=establishment,
        product=product,
        movement_type=movement_type,
        quantity=quantity,
        reason=reason,
        actor=actor,
    )


@transaction.atomic
def validate_transfer(*, transfer, actor):
    _require(actor, transfer.source, "manage_stock_transfers")
    transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
    if transfer.status != StockTransfer.Status.DRAFT:
        raise ValidationError({"status": "Ce transfert ne peut plus être validé."})
    if (transfer.source.organization_id != transfer.destination.organization_id
            or transfer.organization_id != transfer.source.organization_id):
        raise ValidationError({"destination": "Les établissements doivent appartenir à la même organisation."})
    for line in transfer.lines.select_for_update().order_by("product_id"):
        balance = StockBalance.objects.select_for_update().filter(
            establishment=transfer.source,
            product=line.product,
        ).first()
        if not balance or balance.quantity < line.quantity:
            raise ValidationError({"quantity": "Stock source insuffisant."})
    for line in transfer.lines.order_by("product_id"):
        balance = StockBalance.objects.select_for_update().get(
            establishment=transfer.source,
            product=line.product,
        )
        balance.quantity -= line.quantity
        balance.save(update_fields=["quantity"])
        StockMovement.objects.create(
            organization=transfer.organization,
            establishment=transfer.source,
            product=line.product,
            movement_type=StockMovement.Type.TRANSFER_OUT,
            quantity=line.quantity,
            source_type="stock_transfer",
            source_id=transfer.pk,
            actor=actor,
        )
    transfer.status = StockTransfer.Status.IN_TRANSIT
    transfer.save(update_fields=["status"])
    return transfer


@transaction.atomic
def receive_transfer(*, transfer, actor):
    _require(actor, transfer.destination, "manage_stock_transfers")
    transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
    if transfer.status != StockTransfer.Status.IN_TRANSIT:
        raise ValidationError({"status": "Ce transfert n'est pas en transit."})
    if (transfer.source.organization_id != transfer.destination.organization_id
            or transfer.organization_id != transfer.destination.organization_id):
        raise ValidationError({"destination": "Les établissements doivent appartenir à la même organisation."})
    for line in transfer.lines.select_for_update().order_by("product_id"):
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            organization=transfer.organization,
            establishment=transfer.destination,
            product=line.product,
            defaults={"quantity": ZERO, "average_cost": ZERO},
        )
        balance.quantity += line.quantity
        balance.save(update_fields=["quantity"])
        StockMovement.objects.create(
            organization=transfer.organization,
            establishment=transfer.destination,
            product=line.product,
            movement_type=StockMovement.Type.TRANSFER_IN,
            quantity=line.quantity,
            source_type="stock_transfer",
            source_id=transfer.pk,
            actor=actor,
        )
    transfer.status = StockTransfer.Status.RECEIVED
    transfer.save(update_fields=["status"])
    return transfer


@transaction.atomic
def validate_inventory(*, session, actor):
    _require(actor, session.establishment, "manage_inventory_counts")
    session = InventorySession.objects.select_for_update().get(pk=session.pk)
    if session.status not in {InventorySession.Status.DRAFT, InventorySession.Status.COUNTING}:
        raise ValidationError({"status": "Cet inventaire ne peut plus être validé."})
    if session.lines.exclude(
        product__organization_id=session.organization_id
    ).exists():
        raise ValidationError(
            {"lines": "Chaque produit doit appartenir à l'organisation de l'inventaire."}
        )
    session.status = InventorySession.Status.VALIDATED
    session.validated_by = actor
    session.validated_at = timezone.now()
    session.save(update_fields=["status", "validated_by", "validated_at"])
    for line in session.lines.select_for_update().order_by("product_id"):
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            organization=session.organization,
            establishment=session.establishment,
            product=line.product,
            defaults={"quantity": ZERO, "average_cost": ZERO},
        )
        difference = line.counted_quantity - line.theoretical_quantity
        if difference == ZERO:
            continue
        if balance.quantity + difference < ZERO:
            raise ValidationError({"quantity": "La correction produirait un stock négatif."})
        balance.quantity += difference
        balance.save(update_fields=["quantity"])
        StockMovement.objects.create(
            organization=session.organization,
            establishment=session.establishment,
            product=line.product,
            movement_type=StockMovement.Type.INVENTORY,
            quantity=difference,
            unit_cost=balance.average_cost,
            source_type="inventory",
            source_id=session.pk,
            reason=line.comment or "Correction d'inventaire",
            actor=actor,
        )
    return session
