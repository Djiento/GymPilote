from django.contrib import admin

from .models import (
    CashMovement,
    CashRegister,
    CashSession,
    CashSessionClosure,
    EstablishmentPaymentMethod,
    Expense,
    ExpenseAttachment,
    ExpenseCategory,
    FinancialAuditEvent,
    FinancialSettings,
    Payment,
    PaymentAllocation,
    PaymentMethod,
    Receipt,
    ReceiptPrintEvent,
    Refund,
    RefundReceipt,
)


@admin.register(PaymentMethod)
class PaymentMethodAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "requires_reference")
    list_filter = ("is_active", "requires_reference")
    search_fields = ("code", "name")


@admin.register(EstablishmentPaymentMethod)
class EstablishmentPaymentMethodAdmin(admin.ModelAdmin):
    list_display = ("establishment", "payment_method", "is_active", "updated_at")
    list_filter = ("is_active", "payment_method")
    search_fields = ("establishment__name", "payment_method__name")


@admin.register(FinancialSettings)
class FinancialSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "establishment",
        "allow_partial_subscription_activation",
        "minimum_subscription_deposit_percent",
        "cash_variance_comment_required",
    )
    list_filter = ("allow_partial_subscription_activation",)


@admin.register(CashRegister)
class CashRegisterAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "establishment", "currency", "is_active")
    list_filter = ("is_active", "currency")
    search_fields = ("name", "code", "establishment__name")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "organization", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "code", "organization__name")


class ReadOnlyFinanceAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return bool(obj and super().has_view_permission(request, obj))

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnlyFinanceAdmin):
    list_display = ("reference", "client", "establishment", "amount", "currency", "status")
    list_filter = ("status", "currency", "payment_method")
    search_fields = ("reference", "client__first_name", "client__last_name")


@admin.register(PaymentAllocation)
class PaymentAllocationAdmin(ReadOnlyFinanceAdmin):
    list_display = ("payment", "subscription", "amount", "currency")


@admin.register(Refund)
class RefundAdmin(ReadOnlyFinanceAdmin):
    list_display = ("reference", "payment", "amount", "currency", "status")
    list_filter = ("status", "currency")
    search_fields = ("reference", "payment__reference")


@admin.register(Receipt)
class ReceiptAdmin(ReadOnlyFinanceAdmin):
    list_display = ("reference", "payment", "issued_at")
    search_fields = ("reference", "payment__reference")


@admin.register(RefundReceipt)
class RefundReceiptAdmin(ReadOnlyFinanceAdmin):
    list_display = ("reference", "refund", "issued_at")


@admin.register(CashSession)
class CashSessionAdmin(ReadOnlyFinanceAdmin):
    list_display = ("cash_register", "opened_by", "opened_at", "status", "closed_at")
    list_filter = ("status",)


@admin.register(CashSessionClosure)
class CashSessionClosureAdmin(ReadOnlyFinanceAdmin):
    list_display = ("session", "closed_by", "closed_at", "theoretical_amount", "variance")


@admin.register(CashMovement)
class CashMovementAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "cash_register",
        "movement_type",
        "amount",
        "currency",
        "created_by",
        "created_at",
    )
    list_filter = ("movement_type", "currency")
    search_fields = ("reference", "description")


@admin.register(Expense)
class ExpenseAdmin(ReadOnlyFinanceAdmin):
    list_display = ("reference", "label", "establishment", "amount", "currency", "status")
    list_filter = ("status", "currency", "category")
    search_fields = ("reference", "label", "supplier")


@admin.register(ExpenseAttachment)
class ExpenseAttachmentAdmin(ReadOnlyFinanceAdmin):
    list_display = ("expense", "original_name", "uploaded_by", "created_at")


@admin.register(FinancialAuditEvent)
class FinancialAuditEventAdmin(ReadOnlyFinanceAdmin):
    list_display = ("entity_type", "event_type", "actor", "establishment", "occurred_at")
    list_filter = ("entity_type", "event_type")
    search_fields = ("entity_type", "event_type", "reason")


@admin.register(ReceiptPrintEvent)
class ReceiptPrintEventAdmin(ReadOnlyFinanceAdmin):
    list_display = ("receipt", "printed_by", "duplicate", "printed_at")
