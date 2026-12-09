import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from establishments.models import CURRENCY_CHOICES, Establishment


def validate_attachment_size(file):
    if file.size > 10 * 1024 * 1024:
        raise ValidationError("Le justificatif ne peut pas dépasser 10 Mo.")
    position = file.tell()
    header = file.read(8)
    file.seek(position)
    valid_headers = {
        "pdf": header.startswith(b"%PDF-"),
        "jpg": header.startswith(b"\xff\xd8\xff"),
        "jpeg": header.startswith(b"\xff\xd8\xff"),
        "png": header.startswith(b"\x89PNG\r\n\x1a\n"),
    }
    extension = file.name.rsplit(".", 1)[-1].lower()
    if not valid_headers.get(extension, False):
        raise ValidationError("Le contenu du justificatif ne correspond pas à son extension.")


class ExpenseCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="expense_categories",
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=32)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        permissions = [
            ("manage_expense_categories", "Peut gérer les catégories de dépenses"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"],
                name="unique_expense_category_code_org",
            ),
        ]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.name = self.name.strip()
        super().save(*args, **kwargs)


class Expense(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        PENDING_APPROVAL = "PENDING_APPROVAL", "À valider"
        APPROVED = "APPROVED", "Validée"
        PAID = "PAID", "Payée"
        CANCELLED = "CANCELLED", "Annulée"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    payment_method = models.ForeignKey(
        "finance.PaymentMethod",
        on_delete=models.PROTECT,
        related_name="expenses",
        blank=True,
        null=True,
    )
    cash_session = models.ForeignKey(
        "finance.CashSession",
        on_delete=models.PROTECT,
        related_name="expenses",
        blank=True,
        null=True,
    )
    reference = models.CharField(max_length=40)
    label = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    supplier = models.CharField(max_length=180, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    expense_date = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_expenses",
        blank=True,
        null=True,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="approved_expenses",
        blank=True,
        null=True,
    )
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="paid_expenses",
        blank=True,
        null=True,
    )
    paid_at = models.DateTimeField(blank=True, null=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-expense_date", "-created_at"]
        permissions = [
            ("approve_expense", "Peut valider une dépense"),
            ("pay_expense", "Peut payer une dépense"),
            ("cancel_expense", "Peut annuler une dépense"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "reference"],
                name="unique_expense_reference_org",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="expense_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(status="PAID", paid_at__isnull=False)
                | (~Q(status="PAID") & Q(paid_at__isnull=True)),
                name="expense_payment_timestamp_consistent",
            ),
        ]
        indexes = [
            models.Index(
                fields=["establishment", "status", "expense_date"],
                name="expense_est_status_date_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"EXP-{uuid.uuid4().hex.upper()}"
        super().save(*args, **kwargs)


class ExpenseAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(
        Expense,
        on_delete=models.PROTECT,
        related_name="attachments",
    )
    file = models.FileField(
        upload_to="finance/expenses/",
        validators=[
            FileExtensionValidator(allowed_extensions=["pdf", "jpg", "jpeg", "png"]),
            validate_attachment_size,
        ],
    )
    original_name = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(default=timezone.now)

    def delete(self, *args, **kwargs):
        raise ValidationError("Un justificatif ne peut pas être supprimé.")
