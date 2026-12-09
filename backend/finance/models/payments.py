import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from establishments.models import CURRENCY_CHOICES, Establishment


class PaymentMethod(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    requires_reference = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "code"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class EstablishmentPaymentMethod(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.CASCADE,
        related_name="finance_payment_methods",
    )
    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.PROTECT,
        related_name="establishment_configs",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["establishment", "payment_method"],
                name="unique_est_payment_method",
            ),
        ]


class FinancialSettings(models.Model):
    establishment = models.OneToOneField(
        Establishment,
        on_delete=models.CASCADE,
        related_name="financial_settings",
    )
    allow_partial_subscription_activation = models.BooleanField(default=False)
    minimum_subscription_deposit_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=100,
    )
    cash_variance_comment_required = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [
            ("manage_financial_settings", "Peut configurer les paramètres financiers"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(minimum_subscription_deposit_percent__gt=0)
                & Q(minimum_subscription_deposit_percent__lte=100),
                name="financial_deposit_percent_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(allow_partial_subscription_activation=True)
                    | Q(minimum_subscription_deposit_percent=100)
                ),
                name="financial_partial_activation_consistent",
            ),
        ]

    def clean(self):
        if (
            self.minimum_subscription_deposit_percent < 100
            and not self.allow_partial_subscription_activation
        ):
            raise ValidationError(
                {
                    "minimum_subscription_deposit_percent": (
                        "Un seuil inférieur à 100 % exige l'activation partielle."
                    )
                }
            )


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        CONFIRMED = "CONFIRMED", "Confirmé"
        FAILED = "FAILED", "Échoué"
        CANCELLED = "CANCELLED", "Annulé"
        PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED", "Partiellement remboursé"
        REFUNDED = "REFUNDED", "Remboursé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    cash_session = models.ForeignKey(
        "finance.CashSession",
        on_delete=models.PROTECT,
        related_name="payments",
        blank=True,
        null=True,
    )
    reference = models.CharField(max_length=40)
    idempotency_key = models.CharField(max_length=100, blank=True, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    provider_reference = models.CharField(max_length=120, blank=True)
    provider_transaction_id = models.CharField(max_length=120, blank=True)
    customer_phone = models.CharField(max_length=30, blank=True)
    card_type = models.CharField(max_length=30, blank=True)
    check_number = models.CharField(max_length=80, blank=True)
    bank_name = models.CharField(max_length=120, blank=True)
    issuer_name = models.CharField(max_length=160, blank=True)
    instrument_issue_date = models.DateField(blank=True, null=True)
    transfer_date = models.DateField(blank=True, null=True)
    recipient_account_mask = models.CharField(max_length=40, blank=True)
    instrument_status = models.CharField(max_length=20, blank=True)
    description = models.CharField(max_length=300, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="recorded_payments",
        blank=True,
        null=True,
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="confirmed_payments",
        blank=True,
        null=True,
    )
    confirmed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        permissions = [
            ("confirm_payment", "Peut confirmer un paiement"),
            ("fail_payment", "Peut marquer un paiement en échec"),
            ("cancel_pending_payment", "Peut annuler un paiement en attente"),
            ("view_payment_notes", "Peut consulter les notes de paiement"),
            ("manage_payment_methods", "Peut configurer les moyens de paiement"),
            ("view_refund", "Peut consulter les remboursements"),
            ("create_refund", "Peut créer un remboursement"),
            ("confirm_refund", "Peut confirmer un remboursement"),
            ("view_receipt", "Peut consulter les reçus"),
            ("view_financial_reports", "Peut consulter les rapports financiers"),
            ("export_financial_reports", "Peut exporter les rapports financiers"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "reference"],
                name="unique_payment_reference_org",
            ),
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="unique_payment_idempotency_org",
            ),
            models.UniqueConstraint(
                fields=["organization", "payment_method", "provider_transaction_id"],
                condition=~Q(provider_transaction_id=""),
                name="unique_payment_provider_transaction",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status__in=[
                            "CONFIRMED",
                            "PARTIALLY_REFUNDED",
                            "REFUNDED",
                        ],
                        confirmed_at__isnull=False,
                    )
                    | Q(
                        status__in=["PENDING", "FAILED", "CANCELLED"],
                        confirmed_at__isnull=True,
                    )
                ),
                name="payment_confirmation_timestamp_consistent",
            ),
        ]
        indexes = [
            models.Index(
                fields=["establishment", "status", "created_at"],
                name="payment_est_status_date_idx",
            ),
            models.Index(
                fields=["client", "created_at"],
                name="payment_client_date_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"PAY-{uuid.uuid4().hex.upper()}"
        if self.card_type and self.payment_method_id:
            if self.payment_method.code != "CARD":
                raise ValidationError(
                    {"card_type": "Le type de carte n'est valide que pour les paiements par carte."}
                )
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.amount} {self.currency}"


class PaymentAllocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="allocations",
    )
    subscription = models.ForeignKey(
        "subscriptions.Subscription",
        on_delete=models.PROTECT,
        related_name="payment_allocations",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_payment_allocations",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["payment", "subscription"],
                name="unique_payment_subscription_allocation",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_allocation_amount_positive",
            ),
        ]


class Refund(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        CONFIRMED = "CONFIRMED", "Confirmé"
        FAILED = "FAILED", "Échoué"
        CANCELLED = "CANCELLED", "Annulé"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    cash_session = models.ForeignKey(
        "finance.CashSession",
        on_delete=models.PROTECT,
        related_name="refunds",
        blank=True,
        null=True,
    )
    reference = models.CharField(max_length=40)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    reason = models.CharField(max_length=500)
    provider_reference = models.CharField(max_length=120, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_refunds",
        blank=True,
        null=True,
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="confirmed_refunds",
        blank=True,
        null=True,
    )
    confirmed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        permissions = [
            ("create_refund", "Peut créer un remboursement"),
            ("confirm_refund", "Peut confirmer un remboursement"),
            ("fail_refund", "Peut marquer un remboursement en échec"),
            ("cancel_pending_refund", "Peut annuler un remboursement en attente"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "reference"],
                name="unique_refund_reference_org",
            ),
            models.UniqueConstraint(
                fields=["organization", "payment_method", "provider_reference"],
                condition=~Q(provider_reference=""),
                name="unique_refund_provider_reference",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="refund_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(status="CONFIRMED", confirmed_at__isnull=False)
                | Q(status__in=["PENDING", "FAILED", "CANCELLED"], confirmed_at__isnull=True),
                name="refund_confirmation_timestamp_consistent",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"RFD-{uuid.uuid4().hex.upper()}"
        super().save(*args, **kwargs)


class Receipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.OneToOneField(
        Payment,
        on_delete=models.PROTECT,
        related_name="receipt",
    )
    reference = models.CharField(max_length=40, unique=True)
    snapshot = models.JSONField()
    logo_snapshot = models.ImageField(
        upload_to="finance/receipt-logos/",
        blank=True,
        null=True,
    )
    issued_at = models.DateTimeField(default=timezone.now)

    def save(self, *args, **kwargs):
        if self.pk and Receipt.objects.filter(pk=self.pk).exists():
            raise ValidationError("Un reçu émis est immuable.")
        if not self.reference:
            self.reference = f"RCT-{uuid.uuid4().hex.upper()}"
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Un reçu émis ne peut pas être supprimé.")


class ReceiptPrintEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    receipt = models.ForeignKey(
        Receipt,
        on_delete=models.PROTECT,
        related_name="print_events",
    )
    printed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    duplicate = models.BooleanField(default=False)
    printed_at = models.DateTimeField(default=timezone.now)


class RefundReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    refund = models.OneToOneField(
        Refund,
        on_delete=models.PROTECT,
        related_name="receipt",
    )
    reference = models.CharField(max_length=40, unique=True)
    snapshot = models.JSONField()
    issued_at = models.DateTimeField(default=timezone.now)

    def save(self, *args, **kwargs):
        if self.pk and RefundReceipt.objects.filter(pk=self.pk).exists():
            raise ValidationError("Un justificatif de remboursement est immuable.")
        if not self.reference:
            self.reference = f"RRC-{uuid.uuid4().hex.upper()}"
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Un justificatif de remboursement ne peut pas être supprimé.")
