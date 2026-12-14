import csv
import html
from io import BytesIO
from pathlib import Path
from decimal import Decimal

import reportlab
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from establishments.models import Establishment
from clients.models import Client

from .models import (
    CashMovement,
    CashRegister,
    CashSession,
    Expense,
    ExpenseAttachment,
    ExpenseCategory,
    EstablishmentPaymentMethod,
    FinancialAuditEvent,
    FinancialSettings,
    Payment,
    PaymentMethod,
    Receipt,
    Refund,
    RefundReceipt,
)
from .permissions import establishments_with_finance_permission
from .serializers import (
    CashCloseSerializer,
    CashMovementCreateSerializer,
    CashMovementSerializer,
    CashOpenSerializer,
    CashRegisterSerializer,
    CashReopenSerializer,
    CashSessionSerializer,
    ExpenseAttachmentSerializer,
    ExpenseCategoryCreateSerializer,
    ExpenseCategorySerializer,
    ExpenseCreateSerializer,
    ExpenseReadSerializer,
    ExpenseUpdateSerializer,
    FinancialAuditEventSerializer,
    FinancialSettingsSerializer,
    PaymentMethodConfigSerializer,
    PaymentCreateSerializer,
    PaymentConfirmationSerializer,
    PaymentMethodSerializer,
    PaymentReadSerializer,
    RefundCreateSerializer,
    RefundReadSerializer,
)
from .services import (
    allocate_payment,
    approve_expense,
    cancel_expense,
    cancel_payment,
    close_cash_session,
    confirm_payment,
    confirm_refund,
    create_expense,
    create_refund,
    financial_dashboard,
    fail_payment,
    fail_refund,
    open_cash_session,
    report_period_dates,
    pay_expense,
    record_cash_movement,
    record_payment,
    reopen_cash_session,
    submit_expense,
    update_expense,
)


def _service_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except DjangoValidationError as exc:
        if hasattr(exc, "message_dict"):
            detail = exc.message_dict
        else:
            detail = exc.messages
        if isinstance(detail, dict) and "permission" in detail:
            raise PermissionDenied(detail["permission"]) from exc
        raise ValidationError(detail) from exc


def _report_establishments(request):
    establishments = establishments_with_finance_permission(
        request.user,
        "view_financial_reports",
    )
    if not establishments.exists():
        raise PermissionDenied("Vous n'êtes pas autorisé à consulter les rapports financiers.")
    return establishments


def _filter_report_scope(request, queryset):
    establishments = _report_establishments(request)
    establishment_id = request.query_params.get("establishment_id")
    if establishment_id:
        establishment = get_object_or_404(establishments, pk=establishment_id)
        return queryset.filter(establishment=establishment), establishments.filter(
            pk=establishment.pk
        )
    return queryset.filter(establishment__in=establishments), establishments


class PaymentMethodViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentMethodSerializer
    permission_classes = [IsAuthenticated]
    queryset = PaymentMethod.objects.filter(is_active=True)


class PaymentMethodConfigView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        establishment = get_object_or_404(
            establishments_with_finance_permission(request.user, "view_payment"),
            pk=request.query_params.get("establishment_id"),
        )
        methods = PaymentMethod.objects.filter(is_active=True)
        configured = {
            entry.payment_method_id: entry.is_active
            for entry in EstablishmentPaymentMethod.objects.filter(
                establishment=establishment
            )
        }
        return Response(
            [
                {
                    **PaymentMethodSerializer(method).data,
                    "establishment_active": configured.get(method.pk, True),
                }
                for method in methods
            ]
        )

    @transaction.atomic
    def post(self, request):
        serializer = PaymentMethodConfigSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        establishment = get_object_or_404(
            Establishment.objects.all(),
            pk=serializer.validated_data["establishment_id"],
        )
        from accounts.permissions import has_establishment_permission

        if not has_establishment_permission(
            request.user, establishment, "manage_payment_methods"
        ):
            raise PermissionDenied("Vous ne pouvez pas configurer ces moyens de paiement.")
        method = get_object_or_404(
            PaymentMethod.objects.filter(is_active=True),
            code=serializer.validated_data["payment_method_code"],
        )
        configuration, created = EstablishmentPaymentMethod.objects.update_or_create(
            establishment=establishment,
            payment_method=method,
            defaults={"is_active": serializer.validated_data["is_active"]},
        )
        FinancialAuditEvent.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            entity_type="payment_method",
            object_id=configuration.pk,
            event_type="PAYMENT_METHOD_CONFIGURED",
            actor=request.user,
            new_values={
                "code": method.code,
                "is_active": configuration.is_active,
                "created": created,
            },
        )
        return Response(
            {
                "payment_method": PaymentMethodSerializer(method).data,
                "establishment_active": configuration.is_active,
            }
        )


class FinancialSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        establishment = get_object_or_404(
            establishments_with_finance_permission(request.user, "view_payment"),
            pk=request.query_params.get("establishment_id"),
        )
        values = FinancialSettings.objects.filter(
            establishment=establishment
        ).first()
        if values is None:
            return Response(
                {
                    "allow_partial_subscription_activation": False,
                    "minimum_subscription_deposit_percent": "100.00",
                    "cash_variance_comment_required": True,
                }
            )
        return Response(FinancialSettingsSerializer(values).data)

    @transaction.atomic
    def put(self, request):
        serializer = FinancialSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        establishment = get_object_or_404(
            Establishment.objects.all(),
            pk=request.data.get("establishment_id"),
        )
        from accounts.permissions import has_establishment_permission

        if not has_establishment_permission(
            request.user, establishment, "manage_financial_settings"
        ):
            raise PermissionDenied("Vous ne pouvez pas modifier les paramètres financiers.")
        values, _created = FinancialSettings.objects.get_or_create(
            establishment=establishment,
        )
        for field, value in serializer.validated_data.items():
            setattr(values, field, value)
        try:
            values.full_clean()
            values.save()
        except DjangoValidationError as exc:
            raise ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            ) from exc
        FinancialAuditEvent.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            entity_type="financial_settings",
            object_id=establishment.pk,
            event_type="FINANCIAL_SETTINGS_UPDATED",
            actor=request.user,
            new_values={
                key: str(value) if isinstance(value, Decimal) else value
                for key, value in serializer.validated_data.items()
            },
        )
        return Response(FinancialSettingsSerializer(values).data)


class PaymentViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_payment",
        )
        queryset = Payment.objects.filter(
            establishment__in=establishments
        ).select_related("client", "payment_method", "recorded_by", "confirmed_by")
        status_filter = self.request.query_params.get("status")
        establishment_id = self.request.query_params.get("establishment_id")
        client_id = self.request.query_params.get("client_id")
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        if establishment_id:
            queryset = queryset.filter(establishment_id=establishment_id)
        if client_id:
            queryset = queryset.filter(client_id=client_id)
        return queryset

    def get_serializer_class(self):
        if self.action == "create":
            return PaymentCreateSerializer
        return PaymentReadSerializer

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        establishment = get_object_or_404(
            Establishment.objects.all(),
            pk=data["establishment_id"],
        )
        client = get_object_or_404(Client.objects.all(), pk=data["client_id"])
        method = get_object_or_404(
            PaymentMethod.objects.filter(is_active=True),
            code=data["payment_method_code"],
        )
        fields = dict(data)
        fields.pop("establishment_id")
        fields.pop("client_id")
        fields.pop("payment_method_code")
        payment = _service_call(
            record_payment,
            establishment=establishment,
            client=client,
            payment_method=method,
            actor=request.user,
            **fields,
        )
        response_status = (
            status.HTTP_200_OK
            if getattr(payment, "_idempotent_replay", False)
            else status.HTTP_201_CREATED
        )
        return Response(
            PaymentReadSerializer(payment, context=self.get_serializer_context()).data,
            status=response_status,
        )

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        payment = get_object_or_404(self.get_queryset(), pk=pk)
        serializer = PaymentConfirmationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment, _receipt = _service_call(
            confirm_payment,
            payment.pk,
            request.user,
            **serializer.validated_data,
        )
        return Response(PaymentReadSerializer(payment).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        payment = get_object_or_404(self.get_queryset(), pk=pk)
        reason = request.data.get("reason", "")
        payment = _service_call(cancel_payment, payment.pk, request.user, reason)
        return Response(PaymentReadSerializer(payment).data)

    @action(detail=True, methods=["post"])
    def fail(self, request, pk=None):
        payment = get_object_or_404(self.get_queryset(), pk=pk)
        payment = _service_call(
            fail_payment,
            payment.pk,
            request.user,
            request.data.get("reason", ""),
        )
        return Response(PaymentReadSerializer(payment).data)

    @action(detail=True, methods=["post"], url_path="allocate")
    def allocate(self, request, pk=None):
        payment = get_object_or_404(self.get_queryset(), pk=pk)
        subscription_id = request.data.get("subscription_id")
        amount = request.data.get("amount")
        if not subscription_id or amount is None:
            raise ValidationError(
                {"detail": "subscription_id et amount sont obligatoires."}
            )
        payment = _service_call(
            allocate_payment,
            payment_id=payment.pk,
            subscription_id=subscription_id,
            amount=amount,
            actor=request.user,
        )
        return Response(PaymentReadSerializer(payment).data)

    @action(detail=True, methods=["get"])
    def receipt(self, request, pk=None):
        payment = get_object_or_404(self.get_queryset(), pk=pk)
        if payment.status not in {
            Payment.Status.CONFIRMED,
            Payment.Status.PARTIALLY_REFUNDED,
            Payment.Status.REFUNDED,
        }:
            raise ValidationError({"payment": "Aucun reçu n'est disponible pour ce paiement."})
        try:
            receipt = payment.receipt
        except Receipt.DoesNotExist as exc:
            raise ValidationError({"receipt": "Le reçu n'existe pas."}) from exc
        from .models import ReceiptPrintEvent

        duplicate = receipt.print_events.exists()
        ReceiptPrintEvent.objects.create(
            receipt=receipt,
            printed_by=request.user,
            duplicate=duplicate,
        )
        return _receipt_pdf(receipt, duplicate=duplicate)


class RefundViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = RefundReadSerializer
    queryset = Refund.objects.all()
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_refund",
        )
        return Refund.objects.filter(establishment__in=establishments).select_related(
            "payment", "payment_method", "created_by", "confirmed_by"
        )

    def create(self, request, *args, **kwargs):
        serializer = RefundCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        payment = get_object_or_404(
            Payment.objects.filter(
                establishment__in=establishments_with_finance_permission(
                    request.user,
                    "create_refund",
                )
            ),
            pk=data["payment_id"],
        )
        refund = _service_call(
            create_refund,
            payment_id=payment.pk,
            amount=data["amount"],
            reason=data["reason"],
            payment_method=payment.payment_method,
            actor=request.user,
            cash_session_id=data.get("cash_session_id"),
            provider_reference=data.get("provider_reference", ""),
        )
        return Response(RefundReadSerializer(refund).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        refund = get_object_or_404(self.get_queryset(), pk=pk)
        refund, _receipt = _service_call(confirm_refund, refund.pk, request.user)
        return Response(RefundReadSerializer(refund).data)

    @action(detail=True, methods=["post"])
    def fail(self, request, pk=None):
        refund = get_object_or_404(self.get_queryset(), pk=pk)
        refund = _service_call(
            fail_refund,
            refund.pk,
            request.user,
            request.data.get("reason", ""),
        )
        return Response(RefundReadSerializer(refund).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        from .services import cancel_refund

        refund = get_object_or_404(self.get_queryset(), pk=pk)
        refund = _service_call(
            cancel_refund,
            refund.pk,
            request.user,
            request.data.get("reason", ""),
        )
        return Response(RefundReadSerializer(refund).data)

    @action(detail=True, methods=["get"], url_path="receipt")
    def receipt_pdf(self, request, pk=None):
        refund = get_object_or_404(self.get_queryset(), pk=pk)
        try:
            receipt = refund.receipt
        except RefundReceipt.DoesNotExist as exc:
            raise ValidationError({"receipt": "Le justificatif n'existe pas."}) from exc
        return _refund_receipt_pdf(receipt)


class CashRegisterViewSet(viewsets.ModelViewSet):
    serializer_class = CashRegisterSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_cash",
        )
        return CashRegister.objects.filter(establishment__in=establishments)

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        establishment = get_object_or_404(
            Establishment.objects.all(),
            pk=data["establishment"].pk,
        )
        from accounts.permissions import has_establishment_permission

        if not has_establishment_permission(
            request.user, establishment, "manage_cash_registers"
        ):
            raise PermissionDenied("Vous ne pouvez pas gérer les caisses de cet établissement.")
        register = CashRegister(
            organization=establishment.organization,
            establishment=establishment,
            name=data["name"],
            code=data["code"],
            currency=data["currency"],
            description=data.get("description", ""),
            is_active=data.get("is_active", True),
        )
        try:
            register.save()
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc
        FinancialAuditEvent.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            entity_type="cash_register",
            object_id=register.pk,
            event_type="CASH_REGISTER_CREATED",
            actor=request.user,
            new_values={
                "name": register.name,
                "code": register.code,
                "currency": register.currency,
            },
        )
        return Response(self.get_serializer(register).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="open")
    def open_session(self, request, pk=None):
        register = get_object_or_404(self.get_queryset(), pk=pk)
        serializer = CashOpenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = _service_call(
            open_cash_session,
            cash_register_id=register.pk,
            opening_amount=serializer.validated_data["opening_amount"],
            actor=request.user,
            comment=serializer.validated_data.get("comment", ""),
        )
        return Response(CashSessionSerializer(session).data, status=status.HTTP_201_CREATED)


class CashSessionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CashSessionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_cash",
        )
        queryset = CashSession.objects.filter(
            establishment__in=establishments
        ).select_related("cash_register", "opened_by", "closed_by")
        status_filter = self.request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        return queryset

    @action(detail=True, methods=["get"])
    def summary(self, request, pk=None):
        session = get_object_or_404(self.get_queryset(), pk=pk)
        from .services import cash_session_totals

        totals = cash_session_totals(session)
        return Response(
            {
                "opening_amount": session.opening_amount,
                "total_in": totals["total_in"],
                "total_out": totals["total_out"],
                "theoretical_amount": totals["theoretical_amount"],
                "currency": session.cash_register.currency,
                "status": session.status,
            }
        )

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        session = get_object_or_404(self.get_queryset(), pk=pk)
        serializer = CashCloseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session, _closure = _service_call(
            close_cash_session,
            session_id=session.pk,
            counted_amount=serializer.validated_data["counted_amount"],
            actor=request.user,
            comment=serializer.validated_data.get("comment", ""),
        )
        return Response(CashSessionSerializer(session).data)

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        session = get_object_or_404(self.get_queryset(), pk=pk)
        serializer = CashReopenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = _service_call(
            reopen_cash_session,
            session_id=session.pk,
            actor=request.user,
            reason=serializer.validated_data["reason"],
        )
        return Response(CashSessionSerializer(session).data)

    @action(detail=True, methods=["get", "post"], url_path="movements")
    def movements(self, request, pk=None):
        session = get_object_or_404(self.get_queryset(), pk=pk)
        if request.method == "GET":
            return Response(CashMovementSerializer(session.movements.all(), many=True).data)
        serializer = CashMovementCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        movement = _service_call(
            record_cash_movement,
            session_id=session.pk,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(
            CashMovementSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )


class ExpenseCategoryViewSet(viewsets.ModelViewSet):
    serializer_class = ExpenseCategorySerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_expense",
        )
        organization_ids = establishments.values_list("organization_id", flat=True)
        return ExpenseCategory.objects.filter(
            organization_id__in=organization_ids
        ).distinct()

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = ExpenseCategoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        from accounts.permissions import has_establishment_permission

        establishments = establishments_with_finance_permission(
            request.user,
            "manage_expense_categories",
        )
        establishment = get_object_or_404(
            establishments,
            organization_id=data["organization_id"],
        )
        if not has_establishment_permission(
            request.user,
            establishment,
            "manage_expense_categories",
        ):
            raise PermissionDenied("Vous ne pouvez pas gérer ces catégories.")
        category = ExpenseCategory.objects.create(
            organization=establishment.organization,
            name=data["name"],
            code=data["code"],
            is_active=data.get("is_active", True),
        )
        FinancialAuditEvent.objects.create(
            organization=establishment.organization,
            establishment=establishment,
            entity_type="expense_category",
            object_id=category.pk,
            event_type="EXPENSE_CATEGORY_CREATED",
            actor=request.user,
            new_values={"name": category.name, "code": category.code},
        )
        return Response(self.get_serializer(category).data, status=status.HTTP_201_CREATED)


class ExpenseViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = ExpenseReadSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_expense",
        )
        queryset = Expense.objects.filter(
            establishment__in=establishments
        ).select_related("category", "payment_method", "cash_session")
        status_filter = self.request.query_params.get("status")
        establishment_id = self.request.query_params.get("establishment_id")
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        if establishment_id:
            queryset = queryset.filter(establishment_id=establishment_id)
        return queryset

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = ExpenseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        establishment = get_object_or_404(
            Establishment.objects.all(),
            pk=data.pop("establishment_id"),
        )
        category = get_object_or_404(
            ExpenseCategory.objects.filter(is_active=True),
            pk=data.pop("category_id"),
        )
        expense = _service_call(
            create_expense,
            establishment=establishment,
            category=category,
            actor=request.user,
            **data,
        )
        return Response(ExpenseReadSerializer(expense).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        expense = get_object_or_404(self.get_queryset(), pk=kwargs["pk"])
        serializer = ExpenseUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        fields = dict(serializer.validated_data)
        if "category_id" in fields:
            fields["category"] = get_object_or_404(
                ExpenseCategory.objects.filter(
                    is_active=True,
                    organization_id=expense.organization_id,
                ),
                pk=fields.pop("category_id"),
            )
        expense = _service_call(
            update_expense,
            expense.pk,
            request.user,
            **fields,
        )
        return Response(ExpenseReadSerializer(expense).data)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        expense = get_object_or_404(self.get_queryset(), pk=pk)
        expense = _service_call(submit_expense, expense.pk, request.user)
        return Response(ExpenseReadSerializer(expense).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        expense = get_object_or_404(self.get_queryset(), pk=pk)
        expense = _service_call(approve_expense, expense.pk, request.user)
        return Response(ExpenseReadSerializer(expense).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        expense = get_object_or_404(self.get_queryset(), pk=pk)
        method = get_object_or_404(
            PaymentMethod.objects.filter(is_active=True),
            code=request.data.get("payment_method_code"),
        )
        expense = _service_call(
            pay_expense,
            expense.pk,
            request.user,
            method,
            cash_session_id=request.data.get("cash_session_id"),
        )
        return Response(ExpenseReadSerializer(expense).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        expense = get_object_or_404(self.get_queryset(), pk=pk)
        expense = _service_call(
            cancel_expense,
            expense.pk,
            request.user,
            request.data.get("reason", ""),
        )
        return Response(ExpenseReadSerializer(expense).data)


class ExpenseAttachmentViewSet(viewsets.ModelViewSet):
    serializer_class = ExpenseAttachmentSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_expense",
        )
        return ExpenseAttachment.objects.filter(
            expense__establishment__in=establishments
        )

    def create(self, request, *args, **kwargs):
        expense = get_object_or_404(
            Expense.objects.filter(
                establishment__in=establishments_with_finance_permission(
                    request.user, "add_expense"
                )
            ),
            pk=request.data.get("expense_id"),
        )
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": "Un fichier justificatif est obligatoire."})
        attachment = ExpenseAttachment(
            expense=expense,
            file=upload,
            original_name=upload.name[:255],
            uploaded_by=request.user,
        )
        try:
            attachment.full_clean()
            attachment.save()
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc
        FinancialAuditEvent.objects.create(
            organization=expense.organization,
            establishment=expense.establishment,
            entity_type="expense_attachment",
            object_id=attachment.pk,
            event_type="EXPENSE_ATTACHMENT_ADDED",
            actor=request.user,
            new_values={"expense_reference": expense.reference},
        )
        return Response(
            ExpenseAttachmentSerializer(attachment).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        attachment = get_object_or_404(self.get_queryset(), pk=pk)
        return _attachment_response(attachment)


class FinancialAuditEventViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = FinancialAuditEventSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return FinancialAuditEvent.objects.none()
        establishments = establishments_with_finance_permission(
            self.request.user,
            "view_financial_audit",
        )
        if not establishments.exists():
            raise PermissionDenied("Vous n'êtes pas autorisé à consulter le journal financier.")
        queryset = FinancialAuditEvent.objects.filter(
            establishment__in=establishments
        ).select_related("actor")
        entity_type = self.request.query_params.get("entity_type")
        event_type = self.request.query_params.get("event_type")
        if entity_type:
            queryset = queryset.filter(entity_type=entity_type)
        if event_type:
            queryset = queryset.filter(event_type=event_type)
        return queryset


class FinancialDashboardView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "reports"

    def get(self, request):
        _, scope = _filter_report_scope(request, Payment.objects.none())
        start, end = report_period_dates(
            request.query_params.get("period"),
            request.query_params.get("start"),
            request.query_params.get("end"),
        )
        data = financial_dashboard(scope, start, end)
        return Response(data)


class FinancialReportView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "reports"
    kind = None

    def get(self, request):
        start, end = report_period_dates(
            request.query_params.get("period"),
            request.query_params.get("start"),
            request.query_params.get("end"),
        )
        if self.kind == "payments":
            queryset, _scope = _filter_report_scope(request, Payment.objects.all())
            pending_payments = Q(status=Payment.Status.PENDING)
            confirmed_payments = Q(
                status__in=[
                    Payment.Status.CONFIRMED,
                    Payment.Status.PARTIALLY_REFUNDED,
                    Payment.Status.REFUNDED,
                ]
            )
            if start:
                queryset = queryset.filter(
                    (pending_payments & Q(created_at__date__gte=start))
                    | (confirmed_payments & Q(confirmed_at__date__gte=start))
                )
            if end:
                queryset = queryset.filter(
                    (pending_payments & Q(created_at__date__lte=end))
                    | (confirmed_payments & Q(confirmed_at__date__lte=end))
                )
            result = list(
                queryset.values(
                    "establishment_id",
                    "payment_method__code",
                    "payment_method__name",
                    "currency",
                    "status",
                )
                .annotate(total=Sum("amount"))
                .order_by("establishment_id", "payment_method__code", "currency", "status")
            )
            return Response({"results": result})
        if self.kind == "revenue":
            queryset, _scope = _filter_report_scope(request, Payment.objects.all())
            queryset = queryset.filter(
                status__in=[
                    Payment.Status.CONFIRMED,
                    Payment.Status.PARTIALLY_REFUNDED,
                    Payment.Status.REFUNDED,
                ]
            )
            if start:
                queryset = queryset.filter(confirmed_at__date__gte=start)
            if end:
                queryset = queryset.filter(confirmed_at__date__lte=end)
            result = list(
                queryset.values("establishment_id", "currency")
                .annotate(total=Sum("amount"))
                .order_by("establishment_id", "currency")
            )
            return Response({"results": result})
        if self.kind == "expenses":
            queryset, _scope = _filter_report_scope(request, Expense.objects.all())
            if start:
                queryset = queryset.filter(expense_date__gte=start)
            if end:
                queryset = queryset.filter(expense_date__lte=end)
            return Response(
                {
                    "results": list(
                        queryset.values("establishment_id", "currency", "status")
                        .annotate(total=Sum("amount"))
                        .order_by("establishment_id", "currency", "status")
                    )
                }
            )
        if self.kind == "cash":
            _, scope = _filter_report_scope(request, CashSession.objects.all())
            queryset = CashSession.objects.filter(establishment__in=scope).select_related(
                "cash_register"
            )
            if start:
                queryset = queryset.filter(opened_at__date__gte=start)
            if end:
                queryset = queryset.filter(opened_at__date__lte=end)
            return Response(CashSessionSerializer(queryset, many=True).data)
        return Response({"results": []})


class FinancialExportView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "reports"

    def get(self, request):
        queryset, _scope = _filter_report_scope(request, Payment.objects.all())
        queryset = queryset.filter(
            status__in=[
                Payment.Status.CONFIRMED,
                Payment.Status.PARTIALLY_REFUNDED,
                Payment.Status.REFUNDED,
            ]
        )
        start, end = report_period_dates(
            request.query_params.get("period"),
            request.query_params.get("start"),
            request.query_params.get("end"),
        )
        if start:
            queryset = queryset.filter(confirmed_at__date__gte=start)
        if end:
            queryset = queryset.filter(confirmed_at__date__lte=end)
        writer_response = HttpResponse(content_type="text/csv; charset=utf-8")
        writer_response["Content-Disposition"] = 'attachment; filename="financial-payments.csv"'
        writer_response.write("\ufeff")
        writer = csv.writer(writer_response)
        writer.writerow(["Référence", "Date", "Établissement", "Moyen", "Montant", "Devise", "Statut"])
        for payment in queryset.select_related("establishment", "payment_method"):
            cells = [
                payment.reference,
                payment.confirmed_at.isoformat() if payment.confirmed_at else "",
                payment.establishment.name,
                payment.payment_method.name,
                payment.amount,
                payment.currency,
                payment.status,
            ]
            writer.writerow(
                [_spreadsheet_safe(value) for value in cells]
            )
        return writer_response


class ReceiptLookupView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, reference):
        receipt = get_object_or_404(
            Receipt.objects.select_related("payment"),
            reference=reference,
        )
        allowed = establishments_with_finance_permission(request.user, "view_payment")
        if not allowed.filter(pk=receipt.payment.establishment_id).exists():
            raise PermissionDenied("Vous ne pouvez pas consulter ce reçu.")
        duplicate = receipt.print_events.exists()
        from .models import ReceiptPrintEvent

        ReceiptPrintEvent.objects.create(
            receipt=receipt,
            printed_by=request.user,
            duplicate=duplicate,
        )
        return _receipt_pdf(receipt, duplicate=duplicate)


def _receipt_pdf(receipt, duplicate=False):
    snapshot = receipt.snapshot
    stream = BytesIO()
    document = SimpleDocTemplate(
        stream,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=42,
        bottomMargin=42,
    )
    styles = _pdf_styles()
    elements = [
        _paragraph(
            "DUPLICATA" if duplicate else "REÇU DE PAIEMENT",
            styles["Title"],
        ),
        Spacer(1, 12),
        _paragraph(snapshot["organization"]["name"], styles["Heading2"]),
        _paragraph(snapshot["establishment"]["name"], styles["Normal"]),
        _paragraph(f"Reçu n° {receipt.reference}", styles["Normal"]),
        _paragraph(f"Client : {snapshot['client']['name']}", styles["Normal"]),
        Spacer(1, 12),
    ]
    if receipt.logo_snapshot:
        from reportlab.platypus import Image as PDFImage

        receipt.logo_snapshot.open("rb")
        try:
            logo_bytes = receipt.logo_snapshot.read()
        finally:
            receipt.logo_snapshot.close()
        elements.insert(1, PDFImage(BytesIO(logo_bytes), width=90, height=54, kind="proportional"))
    payment = snapshot["payment"]
    table = Table(
        [
            ["Référence", payment["reference"]],
            ["Date", payment["created_at"]],
            ["Moyen de paiement", payment["method"]],
            ["Montant", f"{payment['amount']} {payment['currency']}"],
        ],
        colWidths=[150, 330],
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E8EEF5")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTNAME", (0, 0), (-1, -1), "GymPiloteVera"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(table)
    for allocation in snapshot.get("allocations", []):
        elements.append(
            _paragraph(
                f"Souscription {allocation['subscription_number']} — "
                f"{allocation['amount']} {allocation['currency']}",
                styles["Normal"],
            )
        )
    footer = snapshot["establishment"].get("receipt_footer")
    if footer:
        elements.extend([Spacer(1, 16), _paragraph(footer, styles["Normal"])])
    elements.extend(
        [
            Spacer(1, 20),
            _paragraph(
                "Document de preuve de paiement — ne constitue pas une facture fiscale certifiée.",
                styles["Italic"],
            ),
        ]
    )
    document.build(elements)
    response = HttpResponse(stream.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{receipt.reference}.pdf"'
    return response


def _spreadsheet_safe(value):
    value = str(value)
    if value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value


def _pdf_styles():
    font_dir = Path(reportlab.__file__).parent / "fonts"
    fonts = {
        "GymPiloteVera": font_dir / "Vera.ttf",
        "GymPiloteVeraBd": font_dir / "VeraBd.ttf",
        "GymPiloteVeraIt": font_dir / "VeraIt.ttf",
        "GymPiloteVeraBI": font_dir / "VeraBI.ttf",
    }
    registered = set(pdfmetrics.getRegisteredFontNames())
    for name, path in fonts.items():
        if name not in registered:
            pdfmetrics.registerFont(TTFont(name, str(path)))
    pdfmetrics.registerFontFamily(
        "GymPiloteVera",
        normal="GymPiloteVera",
        bold="GymPiloteVeraBd",
        italic="GymPiloteVeraIt",
        boldItalic="GymPiloteVeraBI",
    )
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName = "GymPiloteVera"
    styles["Title"].fontName = "GymPiloteVeraBd"
    styles["Heading2"].fontName = "GymPiloteVeraBd"
    styles["Italic"].fontName = "GymPiloteVeraIt"
    return styles


def _paragraph(value, style):
    return Paragraph(html.escape(str(value)), style)


def _attachment_response(attachment):
    attachment.file.open("rb")
    response = FileResponse(
        attachment.file,
        as_attachment=True,
        filename=attachment.original_name,
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _refund_receipt_pdf(receipt):
    snapshot = receipt.snapshot
    stream = BytesIO()
    document = SimpleDocTemplate(stream, pagesize=A4)
    styles = _pdf_styles()
    refund = snapshot["refund"]
    document.build(
        [
            _paragraph("JUSTIFICATIF DE REMBOURSEMENT", styles["Title"]),
            Spacer(1, 18),
            _paragraph(f"Organisation : {snapshot['organization']}", styles["Normal"]),
            _paragraph(f"Établissement : {snapshot['establishment']}", styles["Normal"]),
            _paragraph(f"Client : {snapshot['client']}", styles["Normal"]),
            _paragraph(f"Justificatif : {receipt.reference}", styles["Normal"]),
            _paragraph(f"Paiement d'origine : {refund['payment_reference']}", styles["Normal"]),
            _paragraph(f"Montant : {refund['amount']} {refund['currency']}", styles["Normal"]),
            _paragraph(f"Motif : {refund['reason']}", styles["Normal"]),
            _paragraph(
                "Ce document justifie un remboursement; il ne constitue pas une facture fiscale certifiée.",
                styles["Italic"],
            ),
        ]
    )
    response = HttpResponse(stream.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{receipt.reference}.pdf"'
    return response
