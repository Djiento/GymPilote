from datetime import date
import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from clients.models import Client
from subscriptions.models import Subscription

from .models import AccessAttempt, AccessPolicy, Attendance
from .permissions import establishments_with_attendance_permission
from .reporting import (
    attendance_anomalies,
    attendance_dashboard,
    attendance_report,
    currently_present,
    filter_attendance_period,
    filter_attempt_period,
    peak_hour_report,
    search_members,
)
from .serializers import (
    AccessAttemptSerializer,
    AccessCheckRequestSerializer,
    AccessPolicySerializer,
    AttendanceCorrectionSerializer,
    AttendanceEventSerializer,
    AttendanceListSerializer,
    EntryRequestSerializer,
    ExceptionalEntryRequestSerializer,
    ExitRequestSerializer,
    MemberSearchSerializer,
)
from .services import (
    AccessControlService,
    cancel_attendance,
    check_access,
    correct_attendance,
    register_entry,
    register_exit,
)


def _service_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        if isinstance(detail, dict) and "permission" in detail:
            raise PermissionDenied(detail["permission"]) from exc
        raise ValidationError(detail) from exc


def _accessible_establishment(user, establishment_id, codename):
    return get_object_or_404(
        establishments_with_attendance_permission(user, codename),
        pk=establishment_id,
    )


def _scoped_attendances(user):
    establishments = establishments_with_attendance_permission(
        user,
        "view_attendance",
    )
    return (
        Attendance.objects.filter(establishment__in=establishments)
        .select_related("client", "establishment", "entry_agent", "exit_agent")
    )


def _parse_period(query_params):
    try:
        start = (
            date.fromisoformat(query_params["start_date"])
            if query_params.get("start_date")
            else None
        )
        end = (
            date.fromisoformat(query_params["end_date"])
            if query_params.get("end_date")
            else None
        )
    except ValueError as exc:
        raise ValidationError(
            {"date": "Les dates doivent respecter le format YYYY-MM-DD."}
        ) from exc
    if start and end and end < start:
        raise ValidationError(
            {"end_date": "La date de fin doit être égale ou postérieure au début."}
        )
    return start, end


def _uuid_parameter(value, name):
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError({name: "Identifiant UUID invalide."}) from exc


class AttendanceViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    serializer_class = AttendanceListSerializer
    queryset = Attendance.objects.none()
    throttle_scope = "reports"

    def get_queryset(self):
        establishments = establishments_with_attendance_permission(
            self.request.user,
            "view_attendance",
        )
        queryset = _scoped_attendances(self.request.user)
        establishment_id = _uuid_parameter(
            self.request.query_params.get("establishment_id"),
            "establishment_id",
        )
        if establishment_id:
            establishment = _accessible_establishment(
                self.request.user,
                establishment_id,
                "view_attendance",
            )
            queryset = queryset.filter(establishment=establishment)
            establishments = establishments.filter(pk=establishment.pk)
        client_id = _uuid_parameter(
            self.request.query_params.get("client_id"),
            "client_id",
        )
        if client_id:
            queryset = queryset.filter(client_id=client_id)
        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in Attendance.Status.values:
                raise ValidationError({"status": "Statut de présence invalide."})
            queryset = queryset.filter(status=status_filter)
        method = self.request.query_params.get("entry_method")
        if method:
            if method not in Attendance.EntryMethod.values:
                raise ValidationError({"entry_method": "Mode d'entrée invalide."})
            queryset = queryset.filter(entry_method=method)
        exceptional = self.request.query_params.get("exceptional")
        if exceptional is not None:
            if exceptional.lower() not in ("true", "false"):
                raise ValidationError({"exceptional": "Utilisez true ou false."})
            queryset = queryset.filter(is_exceptional=exceptional.lower() == "true")
        start_date, end_date = _parse_period(self.request.query_params)
        return filter_attendance_period(
            queryset,
            establishments,
            start_date,
            end_date,
        )

    def _paginated_response(self, queryset, serializer_class=None):
        page = self.paginate_queryset(queryset)
        serializer = serializer_class or self.get_serializer_class()
        if page is not None:
            return self.get_paginated_response(serializer(page, many=True).data)
        return Response(serializer(queryset, many=True).data)

    @action(detail=False, methods=["post"], url_path="entry")
    def entry(self, request):
        serializer = EntryRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _accessible_establishment(
            request.user,
            data["establishment_id"],
            "register_attendance_entry",
        )
        result = _service_call(
            register_entry,
            establishment_id=data["establishment_id"],
            client_id=data["client_id"],
            actor=request.user,
            idempotency_key=data["idempotency_key"],
            method=data["method"],
            comment=data.get("comment", ""),
        )
        return self._entry_result_response(result)

    @action(detail=False, methods=["post"], url_path="exceptional-entry")
    def exceptional_entry(self, request):
        serializer = ExceptionalEntryRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _accessible_establishment(
            request.user,
            data["establishment_id"],
            "register_attendance_entry",
        )
        result = _service_call(
            register_entry,
            establishment_id=data["establishment_id"],
            client_id=data["client_id"],
            actor=request.user,
            idempotency_key=data["idempotency_key"],
            method=data["method"],
            exceptional=True,
            exceptional_reason=data.get("exceptional_reason", ""),
            comment=data.get("comment", ""),
        )
        return self._entry_result_response(result)

    def _entry_result_response(self, result):
        payload = {
            "allowed": result.allowed,
            "idempotent_replay": result.idempotent_replay,
            "reason": result.attempt.reason,
            "message": result.attempt.message,
            "attempt": AccessAttemptSerializer(result.attempt).data,
            "attendance": (
                AttendanceListSerializer(
                    result.attendance,
                    context=self.get_serializer_context(),
                ).data
                if result.attendance
                else None
            ),
        }
        response_status = (
            status.HTTP_403_FORBIDDEN
            if not result.allowed
            else (
                status.HTTP_200_OK
                if result.idempotent_replay
                else status.HTTP_201_CREATED
            )
        )
        return Response(payload, status=response_status)

    @action(detail=False, methods=["post"], url_path="exit")
    def exit(self, request):
        serializer = ExitRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _accessible_establishment(
            request.user,
            data["establishment_id"],
            "register_attendance_exit",
        )
        attendance = _service_call(
            register_exit,
            establishment_id=data["establishment_id"],
            client_id=data["client_id"],
            actor=request.user,
        )
        return Response(
            AttendanceListSerializer(
                attendance,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=False, methods=["post"], url_path="check-access")
    def check_access(self, request):
        serializer = AccessCheckRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _accessible_establishment(
            request.user,
            data["establishment_id"],
            "check_attendance_access",
        )
        attempt = _service_call(
            check_access,
            establishment_id=data["establishment_id"],
            client_id=data["client_id"],
            actor=request.user,
            method=data["method"],
        )
        return Response(
            {
                "allowed": attempt.result == AccessAttempt.Result.ALLOWED,
                "reason": attempt.reason,
                "message": attempt.message,
                "attempt": AccessAttemptSerializer(attempt).data,
            }
        )

    @action(detail=False, methods=["get"], url_path="currently-present")
    def currently_present(self, request):
        establishments = establishments_with_attendance_permission(
            request.user,
            "view_attendance",
        )
        queryset = currently_present(establishments).select_related(
            "client",
            "establishment",
            "entry_agent",
        )
        if request.query_params.get("establishment_id"):
            establishment = _accessible_establishment(
                request.user,
                request.query_params["establishment_id"],
                "view_attendance",
            )
            queryset = queryset.filter(establishment=establishment)
        return self._paginated_response(queryset)

    @action(
        detail=False,
        methods=["get"],
        url_path=r"member-history/(?P<client_id>[^/.]+)",
    )
    def member_history(self, request, client_id=None):
        queryset = self.get_queryset().filter(client_id=client_id)
        if not queryset.exists():
            establishments = establishments_with_attendance_permission(
                request.user,
                "view_attendance",
            )
            if not Client.objects.filter(
                pk=client_id,
                establishment_links__establishment__in=establishments,
                establishment_links__is_active=True,
            ).exists():
                raise NotFound("Membre introuvable ou inaccessible.")
        return self._paginated_response(queryset)

    @action(
        detail=False,
        methods=["get"],
        url_path="anomalies",
        throttle_classes=[ScopedRateThrottle],
        throttle_scope="reports",
    )
    def anomalies(self, request):
        start_date, end_date = _parse_period(request.query_params)
        establishments = establishments_with_attendance_permission(
            request.user,
            "view_attendance",
        )
        if request.query_params.get("establishment_id"):
            establishment = _accessible_establishment(
                request.user,
                request.query_params["establishment_id"],
                "view_attendance",
            )
            establishments = establishments.filter(pk=establishment.pk)
        records = attendance_anomalies(
            establishments,
            start_date=start_date,
            end_date=end_date,
        )
        payload = [
            {
                **record,
                "attendance": AttendanceListSerializer(
                    record["attendance"],
                    context=self.get_serializer_context(),
                ).data,
            }
            for record in records
        ]
        page = self.paginate_queryset(payload)
        if page is not None:
            return self.get_paginated_response(page)
        return Response(payload)

    @action(detail=True, methods=["post"], url_path="correct")
    def correct(self, request, pk=None):
        serializer = AttendanceCorrectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        attendance = get_object_or_404(
            _scoped_attendances(request.user),
            pk=pk,
        )
        _accessible_establishment(
            request.user,
            attendance.establishment_id,
            "correct_attendance",
        )
        corrected = _service_call(
            correct_attendance,
            attendance_id=attendance.pk,
            corrected_exit_at=serializer.validated_data["checked_out_at"],
            reason=serializer.validated_data["reason"],
            actor=request.user,
        )
        return Response(
            AttendanceListSerializer(
                corrected,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        reason = request.data.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError({"reason": "Un motif est obligatoire."})
        attendance = get_object_or_404(
            _scoped_attendances(request.user),
            pk=pk,
        )
        _accessible_establishment(
            request.user,
            attendance.establishment_id,
            "cancel_attendance",
        )
        cancelled = _service_call(
            cancel_attendance,
            attendance_id=attendance.pk,
            reason=reason,
            actor=request.user,
        )
        return Response(
            AttendanceListSerializer(
                cancelled,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=["get"], url_path="events")
    def events(self, request, pk=None):
        attendance = get_object_or_404(_scoped_attendances(request.user), pk=pk)
        page = self.paginate_queryset(attendance.events.all())
        if page is not None:
            return self.get_paginated_response(
                AttendanceEventSerializer(page, many=True).data
            )
        return Response(AttendanceEventSerializer(attendance.events.all(), many=True).data)

    @action(detail=False, methods=["get"], url_path="member-search")
    def member_search(self, request):
        query = request.query_params.get("q", "")
        establishment = _accessible_establishment(
            request.user,
            request.query_params.get("establishment_id"),
            "view_attendance",
        )
        clients = _service_call(search_members, establishment, query)
        policy, _ = AccessPolicy.objects.get_or_create(establishment=establishment)
        now = timezone.now()
        results = []
        for client in clients:
            decision = AccessControlService.evaluate(
                client=client,
                establishment=establishment,
                policy=policy,
                moment=now,
            )
            subscription = decision.subscription or (
                Subscription.objects.filter(
                    client=client,
                    organization_id=establishment.organization_id,
                    establishment_access__establishment=establishment,
                    establishment_access__is_active=True,
                )
                .distinct()
                .order_by("-start_date", "-subscribed_at")
                .first()
            )
            presence = Attendance.objects.filter(
                client=client,
                establishment=establishment,
                status=Attendance.Status.PRESENT,
            ).first()
            photo = None
            if client.profile_photo:
                photo = client.profile_photo.url
            results.append(
                {
                    "id": client.pk,
                    "code": client.code,
                    "first_name": client.first_name,
                    "last_name": client.last_name,
                    "profile_photo": photo,
                    "status": client.status,
                    "subscription_status": subscription.status if subscription else None,
                    "subscription_end_date": (
                        subscription.end_date if subscription else None
                    ),
                    "currently_present": presence is not None,
                    "access_allowed": decision.allowed,
                    "access_reason": decision.reason,
                    "access_message": decision.message,
                }
            )
        return Response(MemberSearchSerializer(results, many=True).data)

    @action(
        detail=False,
        methods=["get"],
        url_path="dashboard",
        throttle_classes=[ScopedRateThrottle],
        throttle_scope="reports",
    )
    def dashboard(self, request):
        establishments = establishments_with_attendance_permission(
            request.user,
            "view_attendance_reports",
        )
        if not establishments.exists():
            raise PermissionDenied("Vous ne pouvez pas consulter ces statistiques.")
        if request.query_params.get("establishment_id"):
            establishment = _accessible_establishment(
                request.user,
                request.query_params["establishment_id"],
                "view_attendance_reports",
            )
            establishments = establishments.filter(pk=establishment.pk)
        return Response(attendance_dashboard(establishments))

    @action(
        detail=False,
        methods=["get"],
        url_path="reports",
        throttle_classes=[ScopedRateThrottle],
        throttle_scope="reports",
    )
    def reports(self, request):
        establishments = establishments_with_attendance_permission(
            request.user,
            "view_attendance_reports",
        )
        if not establishments.exists():
            raise PermissionDenied("Vous ne pouvez pas consulter ces rapports.")
        start_date, end_date = _parse_period(request.query_params)
        establishment_id = request.query_params.get("establishment_id")
        if establishment_id:
            establishment = _accessible_establishment(
                request.user,
                establishment_id,
                "view_attendance_reports",
            )
            establishment_id = establishment.pk
        status_filter = request.query_params.get("status")
        if status_filter and status_filter not in Attendance.Status.values:
            raise ValidationError({"status": "Statut de présence invalide."})
        entry_method = request.query_params.get("entry_method")
        if entry_method and entry_method not in Attendance.EntryMethod.values:
            raise ValidationError({"entry_method": "Mode d'entrée invalide."})
        client_id = _uuid_parameter(
            request.query_params.get("client_id"),
            "client_id",
        )
        exceptional = request.query_params.get("exceptional")
        exceptional_value = None
        if exceptional is not None:
            if exceptional.lower() not in ("true", "false"):
                raise ValidationError({"exceptional": "Utilisez true ou false."})
            exceptional_value = exceptional.lower() == "true"
        return Response(
            attendance_report(
                establishments,
                start_date=start_date,
                end_date=end_date,
                establishment_id=establishment_id,
                client_id=client_id,
                status=status_filter,
                entry_method=entry_method,
                exceptional=exceptional_value,
            )
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="peak-hours",
        throttle_classes=[ScopedRateThrottle],
        throttle_scope="reports",
    )
    def peak_hours(self, request):
        establishments = establishments_with_attendance_permission(
            request.user,
            "view_attendance_reports",
        )
        if not establishments.exists():
            raise PermissionDenied("Vous ne pouvez pas consulter ces statistiques.")
        start_date, end_date = _parse_period(request.query_params)
        if request.query_params.get("establishment_id"):
            establishment = _accessible_establishment(
                request.user,
                request.query_params["establishment_id"],
                "view_attendance_reports",
            )
            establishments = establishments.filter(pk=establishment.pk)
        return Response(
            peak_hour_report(
                establishments,
                start_date=start_date,
                end_date=end_date,
            )
        )


class AccessAttemptViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = AccessAttemptSerializer
    queryset = AccessAttempt.objects.none()

    def get_queryset(self):
        establishments = establishments_with_attendance_permission(
            self.request.user,
            "view_access_attempt",
        )
        queryset = AccessAttempt.objects.filter(
            establishment__in=establishments
        ).select_related("establishment", "client", "attendance", "actor")
        establishment_id = self.request.query_params.get("establishment_id")
        if establishment_id:
            establishment = _accessible_establishment(
                self.request.user,
                establishment_id,
                "view_access_attempt",
            )
            queryset = queryset.filter(establishment=establishment)
        result = self.request.query_params.get("result")
        if result and result not in AccessAttempt.Result.values:
            raise ValidationError({"result": "Résultat de tentative invalide."})
        if result:
            queryset = queryset.filter(result=result)
        client_id = self.request.query_params.get("client_id")
        if client_id:
            queryset = queryset.filter(
                client_id=_uuid_parameter(client_id, "client_id")
            )
        method = self.request.query_params.get("method")
        if method:
            if method not in Attendance.EntryMethod.values:
                raise ValidationError({"method": "Mode d'accès invalide."})
            queryset = queryset.filter(method=method)
        exceptional = self.request.query_params.get("exceptional")
        if exceptional is not None:
            if exceptional.lower() not in ("true", "false"):
                raise ValidationError({"exceptional": "Utilisez true ou false."})
            queryset = queryset.filter(is_exceptional=exceptional.lower() == "true")
        start_date, end_date = _parse_period(self.request.query_params)
        return filter_attempt_period(
            queryset,
            establishments,
            start_date,
            end_date,
        )

    @action(detail=False, methods=["get"], url_path="denied")
    def denied(self, _request):
        queryset = self.get_queryset().filter(result=AccessAttempt.Result.DENIED)
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(queryset, many=True).data)


class AccessPolicyView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        establishment = _accessible_establishment(
            request.user,
            request.query_params.get("establishment_id"),
            "view_attendance",
        )
        policy, _ = AccessPolicy.objects.get_or_create(establishment=establishment)
        return Response(AccessPolicySerializer(policy).data)

    @transaction.atomic
    def patch(self, request):
        establishment = _accessible_establishment(
            request.user,
            request.data.get("establishment_id"),
            "manage_access_policy",
        )
        policy, _ = AccessPolicy.objects.select_for_update().get_or_create(
            establishment=establishment
        )
        serializer = AccessPolicySerializer(
            policy,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
