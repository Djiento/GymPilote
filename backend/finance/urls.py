from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CashRegisterViewSet,
    CashSessionViewSet,
    ExpenseAttachmentViewSet,
    ExpenseCategoryViewSet,
    ExpenseViewSet,
    FinancialAuditEventViewSet,
    FinancialDashboardView,
    FinancialExportView,
    FinancialReportView,
    FinancialSettingsView,
    PaymentMethodConfigView,
    PaymentMethodViewSet,
    PaymentViewSet,
    ReceiptLookupView,
    RefundViewSet,
)


router = DefaultRouter()
router.register("payment-methods", PaymentMethodViewSet, basename="payment-method")
router.register("payments", PaymentViewSet, basename="payment")
router.register("refunds", RefundViewSet, basename="refund")
router.register("cash-registers", CashRegisterViewSet, basename="cash-register")
router.register("cash-sessions", CashSessionViewSet, basename="cash-session")
router.register("expense-categories", ExpenseCategoryViewSet, basename="expense-category")
router.register("expenses", ExpenseViewSet, basename="expense")
router.register("expense-attachments", ExpenseAttachmentViewSet, basename="expense-attachment")
router.register("financial-audit", FinancialAuditEventViewSet, basename="financial-audit")

urlpatterns = [
    path("", include(router.urls)),
    path(
        "payment-method-configs/",
        PaymentMethodConfigView.as_view(),
        name="payment-method-configs",
    ),
    path(
        "financial-settings/",
        FinancialSettingsView.as_view(),
        name="financial-settings",
    ),
    path(
        "financial-reports/dashboard/",
        FinancialDashboardView.as_view(),
        name="financial-dashboard",
    ),
    path(
        "financial-reports/payments/",
        FinancialReportView.as_view(),
        {"kind": "payments"},
        name="financial-payment-report",
    ),
    path(
        "financial-reports/revenue/",
        FinancialReportView.as_view(),
        {"kind": "revenue"},
        name="financial-revenue-report",
    ),
    path(
        "financial-reports/expenses/",
        FinancialReportView.as_view(),
        {"kind": "expenses"},
        name="financial-expense-report",
    ),
    path(
        "financial-reports/cash/",
        FinancialReportView.as_view(),
        {"kind": "cash"},
        name="financial-cash-report",
    ),
    path(
        "financial-reports/export/",
        FinancialExportView.as_view(),
        name="financial-report-export",
    ),
    path(
        "receipts/<str:reference>/",
        ReceiptLookupView.as_view(),
        name="financial-receipt",
    ),
]
