import uuid

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from establishments.models import CURRENCY_CHOICES, Establishment


class CashRegister(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="cash_registers",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="cash_registers",
    )
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=32)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        permissions = [
            ("manage_cash_registers", "Peut gérer les caisses"),
            ("open_cash_session", "Peut ouvrir une session de caisse"),
            ("close_cash_session", "Peut clôturer une session de caisse"),
            ("reopen_cash_session", "Peut rouvrir une session de caisse"),
            ("view_cash", "Peut consulter les sessions et mouvements de caisse"),
            ("manage_cash_movements", "Peut enregistrer des mouvements manuels"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["establishment", "code"],
                name="unique_cash_register_code_est",
            ),
            models.CheckConstraint(
                condition=Q(currency__in=["XOF", "XAF", "EUR", "USD", "GHS", "NGN"]),
                name="cash_register_currency_supported",
            ),
        ]

    def clean(self):
        if self.organization_id and self.establishment_id:
            if self.organization_id != self.establishment.organization_id:
                raise ValidationError(
                    {"establishment": "L'établissement et la caisse doivent appartenir à la même organisation."}
                )
            try:
                operational_currency = self.establishment.settings.currency
            except ObjectDoesNotExist as exc:
                raise ValidationError(
                    {"establishment": "La devise opérationnelle de l'établissement n'est pas configurée."}
                ) from exc
            if self.currency != operational_currency:
                raise ValidationError(
                    {"currency": "La devise de la caisse doit correspondre à celle de l'établissement."}
                )

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.currency})"


class CashSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Ouverte"
        CLOSED = "CLOSED", "Clôturée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="cash_sessions",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="cash_sessions",
    )
    cash_register = models.ForeignKey(
        CashRegister,
        on_delete=models.PROTECT,
        related_name="sessions",
    )
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="opened_cash_sessions",
    )
    opened_at = models.DateTimeField(default=timezone.now)
    opening_amount = models.DecimalField(max_digits=12, decimal_places=2)
    opening_comment = models.CharField(max_length=500, blank=True)
    status = models.CharField(
        max_length=8,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    closed_at = models.DateTimeField(blank=True, null=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="closed_cash_sessions",
        blank=True,
        null=True,
    )
    theoretical_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
    )
    counted_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
    )
    variance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
    )
    closing_comment = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-opened_at"]
        permissions = [
            ("open_cash_session", "Peut ouvrir une session de caisse"),
            ("close_cash_session", "Peut clôturer une session de caisse"),
            ("reopen_cash_session", "Peut rouvrir une session de caisse"),
            ("view_cash", "Peut consulter les sessions et mouvements de caisse"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["cash_register"],
                condition=Q(status="OPEN"),
                name="one_open_cash_session",
            ),
            models.CheckConstraint(
                condition=Q(opening_amount__gte=0),
                name="cash_session_opening_nonnegative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="OPEN", closed_at__isnull=True)
                    | Q(status="CLOSED", closed_at__isnull=False)
                ),
                name="cash_session_status_closure_consistent",
            ),
        ]


class CashSessionClosure(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        CashSession,
        on_delete=models.PROTECT,
        related_name="closures",
    )
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    opening_amount = models.DecimalField(max_digits=12, decimal_places=2)
    total_in = models.DecimalField(max_digits=12, decimal_places=2)
    total_out = models.DecimalField(max_digits=12, decimal_places=2)
    theoretical_amount = models.DecimalField(max_digits=12, decimal_places=2)
    counted_amount = models.DecimalField(max_digits=12, decimal_places=2)
    variance = models.DecimalField(max_digits=12, decimal_places=2)
    comment = models.CharField(max_length=500, blank=True)
    closed_at = models.DateTimeField(default=timezone.now)

    def save(self, *args, **kwargs):
        if self.pk and CashSessionClosure.objects.filter(pk=self.pk).exists():
            raise ValidationError("Une clôture de caisse est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Une clôture de caisse ne peut pas être supprimée.")


class CashMovement(models.Model):
    class Type(models.TextChoices):
        OPENING_BALANCE = "OPENING_BALANCE", "Fonds initial"
        PAYMENT_IN = "PAYMENT_IN", "Encaissement"
        REFUND_OUT = "REFUND_OUT", "Remboursement"
        EXPENSE_OUT = "EXPENSE_OUT", "Dépense"
        CASH_IN = "CASH_IN", "Entrée manuelle"
        CASH_OUT = "CASH_OUT", "Sortie manuelle"
        ADJUSTMENT_IN = "ADJUSTMENT_IN", "Ajustement entrant"
        ADJUSTMENT_OUT = "ADJUSTMENT_OUT", "Ajustement sortant"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="cash_movements",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="cash_movements",
    )
    cash_register = models.ForeignKey(
        CashRegister,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    session = models.ForeignKey(
        CashSession,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    movement_type = models.CharField(max_length=20, choices=Type.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    reference = models.CharField(max_length=120, blank=True)
    description = models.CharField(max_length=500)
    payment = models.ForeignKey(
        "finance.Payment",
        on_delete=models.PROTECT,
        related_name="cash_movements",
        blank=True,
        null=True,
    )
    refund = models.ForeignKey(
        "finance.Refund",
        on_delete=models.PROTECT,
        related_name="cash_movements",
        blank=True,
        null=True,
    )
    expense = models.ForeignKey(
        "finance.Expense",
        on_delete=models.PROTECT,
        related_name="cash_movements",
        blank=True,
        null=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_cash_movements",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="cash_movement_amount_positive",
            ),
            models.UniqueConstraint(
                fields=["payment"],
                condition=Q(payment__isnull=False),
                name="unique_cash_payment_movement",
            ),
            models.UniqueConstraint(
                fields=["refund"],
                condition=Q(refund__isnull=False),
                name="unique_cash_refund_movement",
            ),
            models.UniqueConstraint(
                fields=["expense"],
                condition=Q(expense__isnull=False),
                name="unique_cash_expense_movement",
            ),
        ]
        indexes = [
            models.Index(
                fields=["cash_register", "created_at"],
                name="cash_register_date_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and CashMovement.objects.filter(pk=self.pk).exists():
            raise ValidationError("Un mouvement de caisse est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Un mouvement de caisse ne peut pas être supprimé.")
