from datetime import date, datetime
from decimal import Decimal
from threading import Event, Thread
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.roles import ensure_role_groups
from clients.models import Client, ClientEstablishment
from establishments.models import (
    Establishment,
    EstablishmentMembership,
    EstablishmentSettings,
)
from finance.models import (
    CashMovement,
    CashRegister,
    CashSession,
    EstablishmentPaymentMethod,
    Expense,
    ExpenseAttachment,
    ExpenseCategory,
    FinancialSettings,
    Payment,
    PaymentMethod,
    Receipt,
    ReceiptPrintEvent,
    Refund,
    FinancialAuditEvent,
)
from finance.services import (
    close_cash_session,
    cancel_payment,
    confirm_payment,
    confirm_refund,
    approve_expense,
    cancel_expense,
    create_expense,
    create_refund,
    open_cash_session,
    pay_expense,
    fail_payment,
    fail_refund,
    cancel_refund,
    record_payment,
    record_cash_movement,
    reopen_cash_session,
    report_period_dates,
    submit_expense,
    update_expense,
    financial_dashboard,
)
from organizations.models import Organization
from subscriptions.models import (
    Subscription,
    SubscriptionPlan,
    SubscriptionPlanAvailability,
)
from subscriptions.services import create_plan_price, create_subscription


User = get_user_model()


class FinanceServiceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="finance-owner@gympilote.test",
            password="SecurePassword123!",
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation finance",
        )
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle centrale",
            code="CENTRALE",
        )
        EstablishmentSettings.objects.create(establishment=self.establishment)
        self.client_record = Client.objects.create(
            organization=self.organization,
            first_name="Awa",
            last_name="Mensah",
            phone="+229 01020304",
            email="awa@gympilote.test",
        )
        ClientEstablishment.objects.create(
            client=self.client_record,
            establishment=self.establishment,
        )
        self.cash = PaymentMethod.objects.get(code="CASH")
        self.momo = PaymentMethod.objects.get(code="MTN_MOMO")
        self.bank = PaymentMethod.objects.get(code="BANK_TRANSFER")

    def make_register_and_session(self, opening=Decimal("0.00")):
        register = CashRegister.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            name="Caisse principale",
            code="MAIN",
            currency="XOF",
        )
        session = open_cash_session(
            cash_register_id=register.pk,
            opening_amount=opening,
            actor=self.owner,
        )
        return register, session

    def make_payment(
        self,
        amount,
        method=None,
        *,
        session=None,
        subscription=None,
        allocation_amount=None,
        **fields,
    ):
        method = method or self.bank
        currency = fields.pop("currency", "XOF")
        return record_payment(
            establishment=self.establishment,
            client=self.client_record,
            payment_method=method,
            amount=Decimal(amount),
            currency=currency,
            actor=self.owner,
            cash_session_id=session.pk if session else None,
            subscription_id=subscription.pk if subscription else None,
            allocation_amount=allocation_amount,
            **fields,
        )

    def make_report_payment(
        self,
        *,
        reference,
        amount,
        status,
        created_at,
        confirmed_at=None,
        establishment=None,
    ):
        return Payment.objects.create(
            organization=self.organization,
            establishment=establishment or self.establishment,
            client=self.client_record,
            payment_method=self.cash,
            reference=reference,
            amount=Decimal(amount),
            currency="XOF",
            status=status,
            created_at=timezone.make_aware(datetime.fromisoformat(created_at)),
            confirmed_at=(
                timezone.make_aware(datetime.fromisoformat(confirmed_at))
                if confirmed_at
                else None
            ),
        )

    def test_cash_payment_confirmation_creates_receipt_and_cash_movement(self):
        register, session = self.make_register_and_session(Decimal("1000.00"))
        payment = self.make_payment(
            "2500.00",
            self.cash,
            session=session,
        )

        self.assertEqual(payment.status, Payment.Status.PENDING)
        payment, receipt = confirm_payment(payment.pk, self.owner)

        self.assertEqual(payment.status, Payment.Status.CONFIRMED)
        self.assertEqual(receipt.payment_id, payment.pk)
        self.assertEqual(receipt.snapshot["payment"]["amount"], "2500.00")
        movement = CashMovement.objects.get(payment=payment)
        self.assertEqual(movement.cash_register_id, register.pk)
        self.assertEqual(movement.amount, Decimal("2500.00"))

        closed, closure = close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("3500.00"),
            actor=self.owner,
        )
        self.assertEqual(closed.theoretical_amount, Decimal("3500.00"))
        self.assertEqual(closure.variance, Decimal("0.00"))
        self.assertEqual(closed.status, CashSession.Status.CLOSED)

    def test_payment_in_waiting_does_not_create_receipt_or_revenue(self):
        payment = self.make_payment(
            "5000.00",
            self.momo,
            provider_reference="MOMO-REF-01",
        )

        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertFalse(Receipt.objects.filter(payment=payment).exists())
        self.assertFalse(CashMovement.objects.filter(payment=payment).exists())

    def test_money_transfer_requires_explicit_confirmation_status(self):
        payment = self.make_payment(
            "5000.00",
            self.bank,
            provider_reference="TRF-1",
            bank_name="Banque locale",
            transfer_date=date.today(),
        )

        with self.assertRaises(ValidationError):
            confirm_payment(payment.pk, self.owner)

        payment.instrument_status = "CONFIRMED"
        payment.save(update_fields=["instrument_status"])
        payment, _receipt = confirm_payment(payment.pk, self.owner)
        self.assertEqual(payment.status, Payment.Status.CONFIRMED)
        self.assertFalse(CashMovement.objects.filter(payment=payment).exists())

    def test_partial_payments_activate_only_when_full_balance_is_confirmed(self):
        plan = SubscriptionPlan.objects.create(
            organization=self.organization,
            name="Mensuel",
            code="MONTHLY",
            duration_value=1,
            duration_unit=SubscriptionPlan.DurationUnit.MONTHS,
        )
        SubscriptionPlanAvailability.objects.create(
            plan=plan,
            establishment=self.establishment,
        )
        create_plan_price(
            plan=plan,
            establishment=self.establishment,
            amount=Decimal("10000.00"),
            valid_from=date(2020, 1, 1),
            actor=self.owner,
        )
        subscription = create_subscription(
            client=self.client_record,
            plan=plan,
            establishment=self.establishment,
            actor=self.owner,
        )
        first = self.make_payment(
            "4000.00",
            self.momo,
            subscription=subscription,
            provider_reference="MOMO-1",
        )
        confirm_payment(first.pk, self.owner)
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.PENDING_PAYMENT)

        second = self.make_payment(
            "6000.00",
            self.momo,
            subscription=subscription,
            provider_reference="MOMO-2",
        )
        confirm_payment(second.pk, self.owner)
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.ACTIVE)

    def test_partial_activation_requires_explicit_establishment_setting(self):
        FinancialSettings.objects.create(
            establishment=self.establishment,
            allow_partial_subscription_activation=True,
            minimum_subscription_deposit_percent=Decimal("50.00"),
        )
        plan = SubscriptionPlan.objects.create(
            organization=self.organization,
            name="Mensuel",
            code="MONTHLY-DEPOSIT",
            duration_value=1,
            duration_unit=SubscriptionPlan.DurationUnit.MONTHS,
        )
        SubscriptionPlanAvailability.objects.create(
            plan=plan,
            establishment=self.establishment,
        )
        create_plan_price(
            plan=plan,
            establishment=self.establishment,
            amount=Decimal("10000.00"),
            valid_from=date(2020, 1, 1),
            actor=self.owner,
        )
        subscription = create_subscription(
            client=self.client_record,
            plan=plan,
            establishment=self.establishment,
            actor=self.owner,
        )
        payment = self.make_payment(
            "5000.00",
            self.momo,
            subscription=subscription,
            provider_reference="MOMO-DEPOSIT",
        )
        confirm_payment(payment.pk, self.owner)
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.ACTIVE)

    def test_refund_is_capped_and_confirmation_is_audited(self):
        register, session = self.make_register_and_session()
        payment = self.make_payment(
            "10000.00",
            self.cash,
            session=session,
        )
        confirm_payment(payment.pk, self.owner)

        with self.assertRaises(ValidationError):
            create_refund(
                payment_id=payment.pk,
                amount=Decimal("10000.01"),
                reason="Trop-perçu",
                payment_method=self.cash,
                actor=self.owner,
                cash_session_id=session.pk,
            )
        refund = create_refund(
            payment_id=payment.pk,
            amount=Decimal("2500.00"),
            reason="Remboursement partiel",
            payment_method=self.cash,
            actor=self.owner,
            cash_session_id=session.pk,
        )
        refund, receipt = confirm_refund(refund.pk, self.owner)

        payment.refresh_from_db()
        self.assertEqual(refund.status, Refund.Status.CONFIRMED)
        self.assertEqual(receipt.refund_id, refund.pk)
        self.assertEqual(payment.status, Payment.Status.PARTIALLY_REFUNDED)
        self.assertEqual(CashMovement.objects.filter(refund=refund).count(), 1)

    def test_multiple_partial_refunds_can_complete_a_full_refund(self):
        _register, session = self.make_register_and_session()
        payment = self.make_payment("10000.00", self.cash, session=session)
        confirm_payment(payment.pk, self.owner)
        first = create_refund(
            payment_id=payment.pk,
            amount=Decimal("4000.00"),
            reason="Premier remboursement",
            payment_method=self.cash,
            actor=self.owner,
            cash_session_id=session.pk,
        )
        confirm_refund(first.pk, self.owner)
        second = create_refund(
            payment_id=payment.pk,
            amount=Decimal("6000.00"),
            reason="Solde remboursé",
            payment_method=self.cash,
            actor=self.owner,
            cash_session_id=session.pk,
        )
        confirm_refund(second.pk, self.owner)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUNDED)
        self.assertEqual(CashMovement.objects.filter(refund__payment=payment).count(), 2)

    def test_pending_refunds_can_be_cancelled_or_marked_failed(self):
        _register, session = self.make_register_and_session()
        payment = self.make_payment("1000.00", self.cash, session=session)
        confirm_payment(payment.pk, self.owner)
        cancelled = create_refund(
            payment_id=payment.pk,
            amount=Decimal("100.00"),
            reason="Annulation demandée",
            payment_method=self.cash,
            actor=self.owner,
            cash_session_id=session.pk,
        )
        failed = create_refund(
            payment_id=payment.pk,
            amount=Decimal("200.00"),
            reason="Remboursement externe",
            payment_method=self.cash,
            actor=self.owner,
            cash_session_id=session.pk,
        )
        cancelled = cancel_refund(cancelled.pk, self.owner, "Demande retirée")
        failed = fail_refund(failed.pk, self.owner, "Opération rejetée")
        self.assertEqual(cancelled.status, Refund.Status.CANCELLED)
        self.assertEqual(failed.status, Refund.Status.FAILED)
        self.assertFalse(CashMovement.objects.filter(refund__in=[cancelled, failed]).exists())

    def test_open_cash_session_is_unique_and_keeps_currency_separate(self):
        register, _session = self.make_register_and_session()
        with self.assertRaises(ValidationError):
            open_cash_session(
                cash_register_id=register.pk,
                opening_amount=Decimal("0.00"),
                actor=self.owner,
            )
        self.assertEqual(register.currency, "XOF")

    def test_cash_variance_requires_reason_and_reopening_is_audited(self):
        _register, session = self.make_register_and_session(Decimal("100.00"))
        with self.assertRaises(ValidationError):
            close_cash_session(
                session_id=session.pk,
                counted_amount=Decimal("90.00"),
                actor=self.owner,
            )
        closed, _closure = close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("90.00"),
            actor=self.owner,
            comment="Écart vérifié",
        )
        self.assertEqual(closed.variance, Decimal("-10.00"))
        reopened = reopen_cash_session(
            session_id=session.pk,
            actor=self.owner,
            reason="Correction de clôture",
        )
        self.assertEqual(reopened.status, CashSession.Status.OPEN)
        self.assertEqual(
            FinancialAuditEvent.objects.filter(
                event_type="CASH_SESSION_REOPENED"
            ).count(),
            1,
        )
        with self.assertRaises(ValidationError):
            reopen_cash_session(
                session_id=session.pk,
                actor=self.owner,
                reason="Réouverture répétée",
            )

    def test_cash_session_cannot_close_with_pending_cash_payment(self):
        _register, session = self.make_register_and_session(Decimal("20000.00"))
        confirmed = self.make_payment("10000.00", self.cash, session=session)
        confirm_payment(confirmed.pk, self.owner)
        pending = self.make_payment("5000.00", self.cash, session=session)
        movement_count = CashMovement.objects.filter(session=session).count()

        with self.assertRaisesMessage(ValidationError, "Confirmez-les"):
            close_cash_session(
                session_id=session.pk,
                counted_amount=Decimal("30000.00"),
                actor=self.owner,
            )

        session.refresh_from_db()
        self.assertEqual(session.status, CashSession.Status.OPEN)
        self.assertIsNone(session.theoretical_amount)
        self.assertEqual(session.closures.count(), 0)
        self.assertEqual(
            CashMovement.objects.filter(session=session).count(),
            movement_count,
        )

        cancel_payment(pending.pk, self.owner, "Paiement non reçu")
        closed, closure = close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("30000.00"),
            actor=self.owner,
        )
        self.assertEqual(closed.status, CashSession.Status.CLOSED)
        self.assertEqual(closure.theoretical_amount, Decimal("30000.00"))

    def test_cash_session_can_close_after_pending_payment_is_confirmed(self):
        _register, session = self.make_register_and_session(Decimal("20000.00"))
        pending = self.make_payment("5000.00", self.cash, session=session)

        with self.assertRaisesMessage(ValidationError, "Confirmez-les"):
            close_cash_session(
                session_id=session.pk,
                counted_amount=Decimal("25000.00"),
                actor=self.owner,
            )

        confirm_payment(pending.pk, self.owner)
        closed, closure = close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("25000.00"),
            actor=self.owner,
        )
        self.assertEqual(closed.status, CashSession.Status.CLOSED)
        self.assertEqual(closure.theoretical_amount, Decimal("25000.00"))

    def test_cash_session_cannot_close_with_pending_cash_refund(self):
        _register, session = self.make_register_and_session(Decimal("20000.00"))
        payment = self.make_payment("10000.00", self.cash, session=session)
        confirm_payment(payment.pk, self.owner)
        refund = create_refund(
            payment_id=payment.pk,
            amount=Decimal("2500.00"),
            reason="Remboursement en attente",
            payment_method=self.cash,
            actor=self.owner,
            cash_session_id=session.pk,
        )
        movement_count = CashMovement.objects.filter(session=session).count()

        with self.assertRaisesMessage(ValidationError, "Confirmez-les"):
            close_cash_session(
                session_id=session.pk,
                counted_amount=Decimal("30000.00"),
                actor=self.owner,
            )

        session.refresh_from_db()
        self.assertEqual(session.status, CashSession.Status.OPEN)
        self.assertEqual(session.closures.count(), 0)
        self.assertEqual(
            CashMovement.objects.filter(session=session).count(),
            movement_count,
        )

        confirm_refund(refund.pk, self.owner)
        closed, closure = close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("27500.00"),
            actor=self.owner,
        )
        self.assertEqual(closed.status, CashSession.Status.CLOSED)
        self.assertEqual(closure.theoretical_amount, Decimal("27500.00"))

    def test_non_cash_pending_payment_does_not_block_cash_session_close(self):
        _register, session = self.make_register_and_session()
        pending = self.make_payment(
            "5000.00",
            self.momo,
            provider_reference="MOMO-PENDING-CLOSE",
        )

        closed, _closure = close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("0.00"),
            actor=self.owner,
        )

        self.assertEqual(closed.status, CashSession.Status.CLOSED)
        self.assertEqual(pending.status, Payment.Status.PENDING)
        self.assertFalse(CashMovement.objects.filter(session=session).exists())

    def test_cash_payment_cannot_be_confirmed_after_its_session_is_closed(self):
        _register, session = self.make_register_and_session()
        payment = self.make_payment("5000.00", self.cash, session=session)
        cancel_payment(payment.pk, self.owner, "Paiement non reçu")
        close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("0.00"),
            actor=self.owner,
        )

        with self.assertRaisesMessage(ValidationError, "en attente"):
            confirm_payment(payment.pk, self.owner)

        self.assertFalse(CashMovement.objects.filter(payment=payment).exists())

    def test_pending_cash_payment_cannot_be_confirmed_on_a_closed_session(self):
        _register, session = self.make_register_and_session()
        payment = self.make_payment("5000.00", self.cash, session=session)
        session.status = CashSession.Status.CLOSED
        session.closed_at = session.opened_at
        session.save(update_fields=["status", "closed_at"])

        with self.assertRaisesMessage(ValidationError, "introuvable ou clôturée"):
            confirm_payment(payment.pk, self.owner)

        self.assertFalse(CashMovement.objects.filter(payment=payment).exists())

    def test_manual_cash_movements_are_rejected_after_closure(self):
        _register, session = self.make_register_and_session()
        close_cash_session(
            session_id=session.pk,
            counted_amount=Decimal("0.00"),
            actor=self.owner,
        )
        with self.assertRaises(ValidationError):
            record_cash_movement(
                session_id=session.pk,
                movement_type=CashMovement.Type.CASH_IN,
                amount=Decimal("5.00"),
                description="Entrée tardive",
                actor=self.owner,
            )


    def test_reporting_periods_resolve_calendar_boundaries(self):
        today = report_period_dates("today")[0]
        self.assertEqual(report_period_dates("today"), (today, today))
        month_start, month_end = report_period_dates("this_month")
        self.assertEqual(month_start.day, 1)
        self.assertEqual(month_end, today)

    def test_expense_categories_are_created_for_existing_organization(self):
        self.assertTrue(
            ExpenseCategory.objects.filter(
                organization=self.organization,
                code="RENT",
                name="Loyer",
            ).exists()
        )

    def test_payment_and_cash_register_must_match_operational_currency(self):
        with self.assertRaises(ValidationError):
            self.make_payment("100.00", self.momo, currency="EUR")
        with self.assertRaises(ValidationError):
            CashRegister.objects.create(
                organization=self.organization,
                establishment=self.establishment,
                name="Caisse en euro",
                code="EUR",
                currency="EUR",
            )

    def test_financial_dashboard_keeps_currency_totals_separate(self):
        second_establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle euro",
            code="EURO",
        )
        EstablishmentSettings.objects.create(
            establishment=second_establishment,
            currency="EUR",
        )
        ClientEstablishment.objects.create(
            client=self.client_record,
            establishment=second_establishment,
        )
        payment_xof = self.make_payment(
            "1000.00",
            self.momo,
            provider_reference="MTN-DASHBOARD",
        )
        confirm_payment(payment_xof.pk, self.owner)
        payment_eur = record_payment(
            establishment=second_establishment,
            client=self.client_record,
            payment_method=self.bank,
            amount=Decimal("10.00"),
            currency="EUR",
            actor=self.owner,
            provider_reference="TRF-EUR-1",
            bank_name="Banque euro",
            transfer_date=date.today(),
            instrument_status="CONFIRMED",
        )
        confirm_payment(payment_eur.pk, self.owner)
        report = financial_dashboard(
            Establishment.objects.filter(
                pk__in=[self.establishment.pk, second_establishment.pk]
            )
        )
        self.assertEqual(
            {row["currency"]: row["total"] for row in report["revenue_by_currency"]},
            {"EUR": Decimal("10.00"), "XOF": Decimal("1000.00")},
        )

    def test_deactivated_payment_method_is_rejected_for_establishment(self):
        EstablishmentPaymentMethod.objects.create(
            establishment=self.establishment,
            payment_method=self.momo,
            is_active=False,
        )
        with self.assertRaises(ValidationError):
            self.make_payment("100.00", self.momo)

    def test_api_creation_and_confirmation_are_explicit_and_scoped(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        response = client.post(
            "/api/payments/",
            {
                "establishment_id": str(self.establishment.pk),
                "client_id": str(self.client_record.pk),
                "payment_method_code": "MTN_MOMO",
                "amount": "1250.00",
                "currency": "XOF",
                "provider_reference": "MTN-API-001",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], Payment.Status.PENDING)
        self.assertNotIn("notes", response.data)

        payment_id = response.data["id"]
        response = client.post(f"/api/payments/{payment_id}/confirm/", {}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], Payment.Status.CONFIRMED)
        first_receipt = client.get(f"/api/payments/{payment_id}/receipt/")
        second_receipt = client.get(f"/api/payments/{payment_id}/receipt/")
        self.assertEqual(first_receipt["Content-Type"], "application/pdf")
        self.assertTrue(first_receipt.content.startswith(b"%PDF"))
        self.assertEqual(
            list(
                ReceiptPrintEvent.objects.filter(
                    receipt__payment_id=payment_id
                ).values_list("duplicate", flat=True)
            ),
            [False, True],
        )

        other_owner = User.objects.create_user(
            email="finance-other@gympilote.test",
            password="SecurePassword123!",
        )
        client.force_authenticate(user=other_owner)
        response = client.get(f"/api/payments/{payment_id}/")
        self.assertEqual(response.status_code, 404)

    def test_mobile_money_and_card_require_external_transaction_references(self):
        test_cases = (
            ("MOOV_MONEY", {"provider_reference": "MOOV-2026-01"}),
            ("CARD", {"provider_transaction_id": "POS-2026-01", "card_type": "VISA"}),
            (
                "CHECK",
                {
                    "check_number": "CHK-001",
                    "bank_name": "Banque locale",
                    "instrument_status": "CLEARED",
                },
            ),
        )
        for code, fields in test_cases:
            with self.subTest(method=code):
                payment = self.make_payment(
                    "1000.00",
                    PaymentMethod.objects.get(code=code),
                    **fields,
                )
                payment, _receipt = confirm_payment(payment.pk, self.owner)
                self.assertEqual(payment.status, Payment.Status.CONFIRMED)

    def test_payment_idempotency_key_prevents_duplicates_and_payload_reuse(self):
        payment = self.make_payment(
            "1000.00",
            self.momo,
            provider_reference="MOMO-IDEMPOTENT",
            idempotency_key="payment-request-001",
        )
        duplicate = self.make_payment(
            "1000.00",
            self.momo,
            provider_reference="MOMO-IDEMPOTENT",
            idempotency_key="payment-request-001",
        )
        self.assertEqual(duplicate.pk, payment.pk)
        self.assertEqual(Payment.objects.filter(idempotency_key="payment-request-001").count(), 1)

        with self.assertRaises(ValidationError):
            self.make_payment(
                "1200.00",
                self.momo,
                provider_reference="MOMO-IDEMPOTENT",
                idempotency_key="payment-request-001",
            )

    def test_mobile_money_provider_transaction_reference_cannot_be_reused(self):
        self.make_payment(
            "1000.00",
            self.momo,
            provider_transaction_id="PROVIDER-TXN-UNIQUE",
        )
        with self.assertRaises(ValidationError):
            self.make_payment(
                "1200.00",
                self.momo,
                provider_transaction_id="PROVIDER-TXN-UNIQUE",
            )

    def test_payment_failure_and_cancellation_are_audited_terminal_states(self):
        failed = self.make_payment("1000.00", self.momo)
        failed = fail_payment(failed.pk, self.owner, "Transaction rejetée")
        cancelled = self.make_payment("1500.00", self.momo)
        cancelled = cancel_payment(cancelled.pk, self.owner, "Doublon de saisie")
        self.assertEqual(failed.status, Payment.Status.FAILED)
        self.assertEqual(cancelled.status, Payment.Status.CANCELLED)
        self.assertEqual(
            FinancialAuditEvent.objects.filter(
                event_type__in=["PAYMENT_FAILED", "PAYMENT_CANCELLED"]
            ).count(),
            2,
        )

    def test_expense_workflow_updates_draft_and_posts_only_cash_payments(self):
        category = ExpenseCategory.objects.get(
            organization=self.organization,
            code="RENT",
        )
        register, session = self.make_register_and_session()
        expense = create_expense(
            establishment=self.establishment,
            category=category,
            amount=Decimal("5000.00"),
            currency="XOF",
            actor=self.owner,
            label="Loyer",
        )
        expense = update_expense(
            expense.pk,
            self.owner,
            label="Loyer mensuel",
            amount=Decimal("6000.00"),
        )
        self.assertEqual(expense.status, Expense.Status.DRAFT)
        expense = submit_expense(expense.pk, self.owner)
        self.assertEqual(expense.status, Expense.Status.PENDING_APPROVAL)
        expense = approve_expense(expense.pk, self.owner)
        expense = pay_expense(
            expense.pk,
            self.owner,
            self.cash,
            cash_session_id=session.pk,
        )
        self.assertEqual(expense.status, Expense.Status.PAID)
        self.assertEqual(CashMovement.objects.filter(expense=expense).count(), 1)
        self.assertEqual(CashMovement.objects.get(expense=expense).cash_register_id, register.pk)

    def test_expense_cancellation_and_non_cash_expense_have_no_cash_movement(self):
        category = ExpenseCategory.objects.get(
            organization=self.organization,
            code="INTERNET",
        )
        expense = create_expense(
            establishment=self.establishment,
            category=category,
            amount=Decimal("2000.00"),
            currency="XOF",
            actor=self.owner,
            label="Internet",
        )
        expense = cancel_expense(expense.pk, self.owner, "Dépense annulée")
        self.assertEqual(expense.status, Expense.Status.CANCELLED)

        expense = create_expense(
            establishment=self.establishment,
            category=category,
            amount=Decimal("2000.00"),
            currency="XOF",
            actor=self.owner,
            label="Internet",
        )
        submit_expense(expense.pk, self.owner)
        approve_expense(expense.pk, self.owner)
        expense = pay_expense(expense.pk, self.owner, self.bank)
        self.assertEqual(expense.status, Expense.Status.PAID)
        self.assertFalse(CashMovement.objects.filter(expense=expense).exists())

    def test_expense_attachments_reject_content_that_disagrees_with_extension(self):
        category = ExpenseCategory.objects.get(
            organization=self.organization,
            code="OTHER",
        )
        expense = create_expense(
            establishment=self.establishment,
            category=category,
            amount=Decimal("1000.00"),
            currency="XOF",
            actor=self.owner,
            label="Fourniture",
        )
        attachment = ExpenseAttachment(
            expense=expense,
            file=SimpleUploadedFile("fake.pdf", b"not a pdf"),
            original_name="fake.pdf",
            uploaded_by=self.owner,
        )
        with self.assertRaises(ValidationError):
            attachment.full_clean()

    def test_cashier_can_access_payments_but_not_financial_reports(self):
        ensure_role_groups(update_existing=True)
        cashier = User.objects.create_user(
            email="finance-cashier@gympilote.test",
            password="SecurePassword123!",
        )
        EstablishmentMembership.objects.create(
            establishment=self.establishment,
            user=cashier,
            role=Group.objects.get(name="cashier"),
        )
        client = APIClient()
        client.force_authenticate(user=cashier)
        self.assertEqual(client.get("/api/payments/").status_code, 200)
        self.assertEqual(
            client.get("/api/financial-reports/dashboard/").status_code,
            403,
        )

    def test_financial_reports_are_scoped_throttled(self):
        cache.clear()
        client = APIClient()
        client.force_authenticate(user=self.owner)
        with patch(
            "rest_framework.throttling.ScopedRateThrottle.THROTTLE_RATES",
            {"reports": "1/minute"},
        ):
            first = client.get("/api/financial-reports/dashboard/")
            second = client.get("/api/financial-reports/dashboard/")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(second.status_code, 429, second.data)
        cache.clear()

    def test_payment_report_handles_empty_results_and_date_and_site_filters(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        empty_response = client.get(
            "/api/financial-reports/payments/",
            {"establishment_id": str(self.establishment.pk)},
        )
        self.assertEqual(empty_response.status_code, 200, empty_response.data)
        self.assertEqual(empty_response.data, {"results": []})

        report_day = "2026-03-10T12:00:00"
        outside_day = "2026-03-09T12:00:00"
        self.make_report_payment(
            reference="REPORT-CONFIRMED",
            amount="120.00",
            status=Payment.Status.CONFIRMED,
            created_at=outside_day,
            confirmed_at=report_day,
        )
        self.make_report_payment(
            reference="REPORT-PENDING",
            amount="30.00",
            status=Payment.Status.PENDING,
            created_at=report_day,
        )
        self.make_report_payment(
            reference="REPORT-FAILED",
            amount="40.00",
            status=Payment.Status.FAILED,
            created_at=report_day,
        )
        other_establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle secondaire",
            code="SECONDAIRE",
        )
        response = client.get(
            "/api/financial-reports/payments/",
            {
                "establishment_id": str(self.establishment.pk),
                "period": "custom",
                "start": "2026-03-10",
                "end": "2026-03-10",
            },
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            {(row["status"], str(row["total"])) for row in response.data["results"]},
            {("CONFIRMED", "120.00"), ("PENDING", "30.00")},
        )

        other_site_response = client.get(
            "/api/financial-reports/payments/",
            {"establishment_id": str(other_establishment.pk)},
        )
        self.assertEqual(other_site_response.status_code, 200, other_site_response.data)
        self.assertEqual(other_site_response.data, {"results": []})

        other_owner = User.objects.create_user(
            email="finance-other-owner@gympilote.test",
            password="SecurePassword123!",
        )
        other_organization = Organization.objects.create(
            owner=other_owner,
            name="Autre organisation finance",
        )
        foreign_establishment = Establishment.objects.create(
            organization=other_organization,
            name="Salle étrangère",
            code="ETRANGERE",
        )
        foreign_response = client.get(
            "/api/financial-reports/payments/",
            {"establishment_id": str(foreign_establishment.pk)},
        )
        self.assertEqual(foreign_response.status_code, 404, foreign_response.data)

    def test_payment_report_rejects_invalid_date_bounds(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)

        response = client.get(
            "/api/financial-reports/payments/",
            {"period": "custom", "start": "not-a-date", "end": "2026-03-10"},
        )

        self.assertEqual(response.status_code, 400, response.data)

    def test_financial_report_routes_dispatch_with_the_configured_kind(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)

        for report_kind in ("payments", "revenue", "expenses", "cash"):
            response = client.get(
                f"/api/financial-reports/{report_kind}/",
                {"establishment_id": str(self.establishment.pk)},
            )
            self.assertEqual(response.status_code, 200, response.data)

    def test_api_configures_expense_categories_and_partial_activation_policy(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        category_response = client.post(
            "/api/expense-categories/",
            {
                "organization_id": str(self.organization.pk),
                "name": "Transport local",
                "code": "LOCAL_TRANSPORT",
            },
            format="json",
        )
        self.assertEqual(
            category_response.status_code,
            201,
            category_response.data,
        )
        response = client.put(
            "/api/financial-settings/",
            {
                "establishment_id": str(self.establishment.pk),
                "allow_partial_subscription_activation": True,
                "minimum_subscription_deposit_percent": "40.00",
                "cash_variance_comment_required": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["minimum_subscription_deposit_percent"],
            "40.00",
        )


@skipUnless(connection.vendor == "postgresql", "Verrouillage testé sur PostgreSQL.")
class CashSessionConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="finance-concurrency@gympilote.test",
            password="SecurePassword123!",
        )
        self.organization = Organization.objects.create(
            owner=self.owner,
            name="Organisation concurrence",
        )
        self.establishment = Establishment.objects.create(
            organization=self.organization,
            name="Salle concurrence",
            code="CONCURRENCE",
        )
        EstablishmentSettings.objects.create(establishment=self.establishment)
        self.client_record = Client.objects.create(
            organization=self.organization,
            first_name="Awa",
            last_name="Mensah",
            phone="+229 01020304",
        )
        ClientEstablishment.objects.create(
            client=self.client_record,
            establishment=self.establishment,
        )
        self.cash = PaymentMethod.objects.get(code="CASH")
        self.register = CashRegister.objects.create(
            organization=self.organization,
            establishment=self.establishment,
            name="Caisse concurrence",
            code="CONCURRENCY",
            currency="XOF",
        )
        self.session = open_cash_session(
            cash_register_id=self.register.pk,
            opening_amount=Decimal("0.00"),
            actor=self.owner,
        )
        self.payment = record_payment(
            establishment=self.establishment,
            client=self.client_record,
            payment_method=self.cash,
            amount=Decimal("1000.00"),
            currency="XOF",
            actor=self.owner,
            cash_session_id=self.session.pk,
        )

    def _post_teardown(self):
        super()._post_teardown()
        methods = (
            ("CASH", "Espèces", False),
            ("MTN_MOMO", "MTN Mobile Money", True),
            ("MOOV_MONEY", "Moov Money", True),
            ("CARD", "Carte bancaire", True),
            ("CHECK", "Chèque", True),
            ("BANK_TRANSFER", "Virement bancaire", True),
        )
        for code, name, requires_reference in methods:
            PaymentMethod.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "is_active": True,
                    "requires_reference": requires_reference,
                },
            )

    def test_close_and_payment_confirmation_serialize_on_cash_session(self):
        confirmation_waiting_for_session = Event()
        confirmation_errors = []

        from finance import services

        original_open_session = services._open_cash_session

        def signal_before_session_lock(establishment, session_id):
            confirmation_waiting_for_session.set()
            return original_open_session(establishment, session_id)

        def confirm_in_another_transaction():
            close_old_connections()
            try:
                confirm_payment(self.payment.pk, self.owner)
            except Exception as exc:
                confirmation_errors.append(exc)
            finally:
                close_old_connections()

        with patch(
            "finance.services._open_cash_session",
            side_effect=signal_before_session_lock,
        ):
            with transaction.atomic():
                CashSession.objects.select_for_update().get(pk=self.session.pk)
                confirmation_thread = Thread(target=confirm_in_another_transaction)
                confirmation_thread.start()
                self.assertTrue(confirmation_waiting_for_session.wait(timeout=5))

                with self.assertRaisesMessage(ValidationError, "Confirmez-les"):
                    close_cash_session(
                        session_id=self.session.pk,
                        counted_amount=Decimal("0.00"),
                        actor=self.owner,
                    )

            confirmation_thread.join(timeout=5)

        self.assertFalse(confirmation_thread.is_alive())
        self.assertEqual(confirmation_errors, [])
        self.session.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(self.session.status, CashSession.Status.OPEN)
        self.assertEqual(self.payment.status, Payment.Status.CONFIRMED)
        self.assertEqual(CashMovement.objects.filter(payment=self.payment).count(), 1)
        self.assertEqual(self.session.closures.count(), 0)

        closed, closure = close_cash_session(
            session_id=self.session.pk,
            counted_amount=Decimal("1000.00"),
            actor=self.owner,
        )
        self.assertEqual(closed.status, CashSession.Status.CLOSED)
        self.assertEqual(closure.theoretical_amount, Decimal("1000.00"))
