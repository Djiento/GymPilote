from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from attendance.models import Attendance
from accounts.permissions import can_assign_role
from accounts.roles import role_group_name
from establishments.models import Establishment, EstablishmentMembership
from establishments.models import StaffInvitation
from establishments.serializers import StaffInvitationSerializer
from establishments.services import create_staff_invitation
from finance.models import Payment, Refund
from subscriptions.models import Subscription
from training.models import (
    FoodDiaryEntry,
    NutritionAssignment,
    TrainingAssignment,
    WorkoutLog,
    SessionRegistration,
    TrainingSession,
)
from training.serializers import (
    FoodDiaryEntrySerializer,
    NutritionProgramSerializer,
    TrainingProgramSerializer,
    WorkoutLogSerializer,
    SessionRegistrationSerializer,
)
from training.services import register_session_member, unregister_session_member

from .models import Client
from .permissions import accessible_clients, has_client_permission


class ClientPortalPermission(IsAuthenticated):
    """Portal resources are always resolved through the authenticated account."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view) or not request.user.is_active:
            return False
        client = Client.objects.filter(user=request.user).first()
        if client is None:
            return False
        linked_establishment_ids = client.establishment_links.filter(
            is_active=True,
            establishment__is_active=True,
            establishment__organization__is_active=True,
        ).values_list("establishment_id", flat=True)
        return EstablishmentMembership.objects.filter(
            user=request.user,
            establishment_id__in=linked_establishment_ids,
            is_active=True,
            role__name=role_group_name("CLIENT"),
            establishment__is_active=True,
            establishment__organization__is_active=True,
        ).exists()


class PortalClientMixin:
    permission_classes = [ClientPortalPermission]

    def is_swagger_fake_view(self):
        return getattr(self, "swagger_fake_view", False)

    def get_client(self):
        client = Client.objects.filter(user=self.request.user).first()
        if client is None:
            raise NotFound("Aucun dossier client n'est lié à ce compte.")
        return client


class PortalEstablishmentSerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()
    primary_color = serializers.SerializerMethodField()
    secondary_color = serializers.SerializerMethodField()
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = Establishment
        fields = ("id", "name", "display_name", "primary_color", "secondary_color", "logo_url")

    def _settings(self, obj):
        try:
            return obj.settings
        except ObjectDoesNotExist:
            return None

    def get_display_name(self, obj):
        return self._settings(obj).display_name if self._settings(obj) else ""

    def get_primary_color(self, obj):
        return self._settings(obj).primary_color if self._settings(obj) else "#2563EB"

    def get_secondary_color(self, obj):
        return self._settings(obj).secondary_color if self._settings(obj) else "#111827"

    def get_logo_url(self, obj):
        settings = self._settings(obj)
        if not settings or not settings.logo:
            return None
        request = self.context.get("request")
        url = settings.logo.url
        return request.build_absolute_uri(url) if request else url


class PortalProfileSerializer(serializers.ModelSerializer):
    establishments = serializers.SerializerMethodField()
    account_email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = Client
        fields = (
            "id", "code", "first_name", "last_name", "birth_date", "sex",
            "phone", "secondary_phone", "email", "address", "city", "country",
            "profile_photo", "status", "account_email", "establishments",
        )
        read_only_fields = ("id", "code", "status", "account_email", "establishments")

    def get_establishments(self, client):
        establishments = client.establishments.filter(
            is_active=True,
            client_links__is_active=True,
        ).filter(client_links__client=client).select_related("settings")
        return PortalEstablishmentSerializer(
            establishments, many=True, context=self.context
        ).data


class PortalProfileView(PortalClientMixin, APIView):
    http_method_names = ["get", "patch", "head", "options"]

    def get(self, request):
        return Response(PortalProfileSerializer(self.get_client(), context={"request": request}).data)

    def patch(self, request):
        client = self.get_client()
        serializer = PortalProfileSerializer(
            client,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ClientPortalInvitationView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, client_id):
        client = get_object_or_404(
            accessible_clients(request.user, "change_client"),
            pk=client_id,
        )
        client = Client.objects.select_for_update().get(pk=client.pk)
        if not has_client_permission(request.user, client, "change_client"):
            raise PermissionDenied("Vous ne pouvez pas gérer ce dossier client.")
        if client.user_id:
            raise ValidationError({"client": "Un compte est déjà lié à ce dossier."})
        if not client.email:
            raise ValidationError({"email": "Ajoutez une adresse e-mail au dossier avant l'invitation."})
        if client.status != Client.Status.ACTIVE:
            raise ValidationError({"status": "Seul un dossier client actif peut être invité au portail."})

        eligible_establishments = client.establishment_links.filter(
            is_active=True,
            establishment__is_active=True,
        ).select_related("establishment", "establishment__organization")
        establishment = next(
            (
                link.establishment
                for link in eligible_establishments
                if can_assign_role(request.user, link.establishment, "CLIENT")
            ),
            None,
        )
        if establishment is None:
            raise PermissionDenied("Vous ne pouvez pas inviter un client depuis ses établissements actifs.")

        matching_profiles = Client.objects.select_for_update().filter(
            organization=client.organization,
            email__iexact=client.email,
            establishment_links__establishment=establishment,
            establishment_links__is_active=True,
        )
        if matching_profiles.count() != 1 or not matching_profiles.filter(pk=client.pk).exists():
            raise ValidationError({"email": "Cette adresse doit correspondre à un seul dossier client dans l'établissement."})

        group = Group.objects.get(name=role_group_name("CLIENT"))
        invitation = create_staff_invitation(
            establishment=establishment,
            email=client.email,
            first_name=client.first_name,
            last_name=client.last_name,
            role=group,
            invited_by=request.user,
        )
        return Response(
            StaffInvitationSerializer(invitation, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class PortalSubscriptionSerializer(serializers.ModelSerializer):
    establishment_name = serializers.CharField(source="establishment.name", read_only=True)
    current_pause = serializers.SerializerMethodField()
    days_remaining = serializers.SerializerMethodField()

    class Meta:
        model = Subscription
        fields = (
            "id", "number", "plan_name_snapshot", "plan_code_snapshot",
            "duration_value_snapshot", "duration_unit_snapshot", "start_date",
            "end_date", "original_amount", "discount_amount", "amount_due",
            "currency", "status", "subscribed_at", "establishment_name", "current_pause",
            "days_remaining",
        )
        read_only_fields = fields

    def get_current_pause(self, subscription):
        pause = next(
            (item for item in subscription.pauses.all()
             if item.actual_resume_date is None and item.closed_at is None),
            None,
        )
        if pause is None:
            return None
        return {
            "start_date": pause.start_date,
            "planned_resume_date": pause.planned_resume_date,
            "reason": pause.reason,
        }

    def get_days_remaining(self, subscription):
        return max(0, (subscription.end_date - timezone.localdate()).days + 1)


class PortalSubscriptionListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = PortalSubscriptionSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return Subscription.objects.none()
        return Subscription.objects.filter(client=self.get_client()).select_related(
            "establishment"
        ).prefetch_related("pauses").order_by("-subscribed_at", "-id")


class PortalSubscriptionDetailView(PortalClientMixin, generics.RetrieveAPIView):
    serializer_class = PortalSubscriptionSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return Subscription.objects.none()
        return Subscription.objects.filter(client=self.get_client()).select_related(
            "establishment"
        ).prefetch_related("pauses")


class PortalRefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ("id", "reference", "amount", "currency", "status", "reason", "created_at")
        read_only_fields = fields


class PortalPaymentSerializer(serializers.ModelSerializer):
    payment_method_name = serializers.CharField(source="payment_method.name", read_only=True)
    refunds = PortalRefundSerializer(many=True, read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id", "reference", "amount", "currency", "status", "description",
            "payment_method_name", "created_at", "confirmed_at", "refunds",
        )
        read_only_fields = fields


class PortalPaymentListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = PortalPaymentSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return Payment.objects.none()
        return Payment.objects.filter(client=self.get_client()).select_related(
            "payment_method"
        ).prefetch_related("refunds").order_by("-created_at", "-id")


class PortalPaymentDetailView(PortalClientMixin, generics.RetrieveAPIView):
    serializer_class = PortalPaymentSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return Payment.objects.none()
        return Payment.objects.filter(client=self.get_client()).select_related(
            "payment_method"
        ).prefetch_related("refunds")


class PortalAttendanceSerializer(serializers.ModelSerializer):
    establishment_name = serializers.CharField(source="establishment.name", read_only=True)

    class Meta:
        model = Attendance
        fields = ("id", "checked_in_at", "checked_out_at", "status", "establishment_name")
        read_only_fields = fields


class PortalAttendanceListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = PortalAttendanceSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return Attendance.objects.none()
        return Attendance.objects.filter(client=self.get_client()).select_related(
            "establishment"
        ).order_by("-checked_in_at", "-id")


class PortalTrainingAssignmentSerializer(serializers.ModelSerializer):
    program = TrainingProgramSerializer(source="snapshot_program", read_only=True)
    coach_name = serializers.SerializerMethodField()
    establishment_name = serializers.CharField(source="establishment.name", read_only=True)

    class Meta:
        model = TrainingAssignment
        fields = (
            "id", "start_date", "planned_end_date", "individual_goal", "comments",
            "status", "program", "coach_name", "establishment_name",
        )
        read_only_fields = fields

    def get_coach_name(self, assignment):
        return assignment.coach.user.get_full_name() or assignment.coach.user.email


class PortalTrainingAssignmentListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = PortalTrainingAssignmentSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return TrainingAssignment.objects.none()
        return TrainingAssignment.objects.filter(client=self.get_client()).select_related(
            "snapshot_program", "coach__user", "establishment"
        ).prefetch_related("snapshot_program__days__exercises__exercise").order_by(
            "-start_date", "-created_at"
        )


class PortalWorkoutListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = WorkoutLogSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return WorkoutLog.objects.none()
        return WorkoutLog.objects.filter(client=self.get_client()).select_related(
            "coach__user", "assignment", "scheduled_session", "establishment"
        ).prefetch_related("exercises__exercise").order_by("-performed_at", "-id")


class PortalNutritionAssignmentSerializer(serializers.ModelSerializer):
    program = NutritionProgramSerializer(source="snapshot_program", read_only=True)
    coach_name = serializers.SerializerMethodField()
    establishment_name = serializers.CharField(source="establishment.name", read_only=True)

    class Meta:
        model = NutritionAssignment
        fields = (
            "id", "starts_on", "ends_on", "individual_goal", "observations", "status",
            "program", "coach_name", "establishment_name",
        )
        read_only_fields = fields

    def get_coach_name(self, assignment):
        return assignment.coach.user.get_full_name() or assignment.coach.user.email


class PortalNutritionAssignmentListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = PortalNutritionAssignmentSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return NutritionAssignment.objects.none()
        return NutritionAssignment.objects.filter(member=self.get_client()).select_related(
            "snapshot_program", "coach__user", "establishment"
        ).prefetch_related("snapshot_program__weeks__days__meals__items__food").order_by(
            "-starts_on", "-created_at"
        )


class PortalNutritionDiaryListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = FoodDiaryEntrySerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return FoodDiaryEntry.objects.none()
        return FoodDiaryEntry.objects.filter(member=self.get_client()).select_related(
            "assignment", "planned_meal", "establishment"
        ).prefetch_related("items__food").order_by("-meal_date", "-created_at")


class PortalDashboardView(PortalClientMixin, APIView):
    def get(self, request):
        client = self.get_client()
        active_subscription = Subscription.objects.filter(
            client=client,
            status__in=(Subscription.Status.ACTIVE, Subscription.Status.PAUSED),
        ).select_related("establishment").order_by("-end_date").first()
        recent_payments = Payment.objects.filter(client=client).select_related(
            "payment_method"
        ).order_by("-created_at", "-id")[:5]
        recent_attendance = Attendance.objects.filter(client=client).select_related(
            "establishment"
        ).order_by("-checked_in_at", "-id")[:5]
        linked_establishment_ids = client.establishment_links.filter(
            is_active=True,
            establishment__is_active=True,
            establishment__organization__is_active=True,
        ).values_list("establishment_id", flat=True)
        upcoming_registrations = SessionRegistration.objects.filter(
            client=client,
            status__in=(
                SessionRegistration.Status.BOOKED,
                SessionRegistration.Status.WAITLISTED,
            ),
            session__establishment_id__in=linked_establishment_ids,
            session__status=TrainingSession.Status.SCHEDULED,
            session__starts_at__gte=timezone.now(),
        ).select_related(
            "session",
            "session__establishment",
            "session__coach__user",
        ).order_by("session__starts_at", "session__id")[:5]
        upcoming_sessions = []
        for registration in upcoming_registrations:
            session = registration.session
            upcoming_sessions.append({
                "id": str(registration.pk),
                "session_id": str(session.pk),
                "title": session.title,
                "starts_at": session.starts_at,
                "ends_at": session.ends_at,
                "room": session.room,
                "status": session.status,
                "registration_status": registration.status,
                "waitlist_position": registration.waitlist_position,
                "establishment_name": session.establishment.name,
                "coach_name": (
                    session.coach.user.get_full_name()
                    or session.coach.user.email
                ),
            })
        active_assignments = TrainingAssignment.objects.filter(
            client=client,
            status__in=(
                TrainingAssignment.Status.ACTIVE,
                TrainingAssignment.Status.PAUSED,
            ),
        ).select_related("snapshot_program", "establishment").order_by(
            "-start_date", "-created_at"
        )
        latest_workout = WorkoutLog.objects.filter(
            client=client,
        ).select_related(
            "assignment__snapshot_program",
            "scheduled_session",
        ).order_by("-performed_at", "-id").first()
        workout_count = WorkoutLog.objects.filter(client=client).count()
        from notifications.models import Notification
        return Response({
            "profile": PortalProfileSerializer(client, context={"request": request}).data,
            "active_subscription": PortalSubscriptionSerializer(active_subscription).data if active_subscription else None,
            "recent_payments": PortalPaymentSerializer(recent_payments, many=True).data,
            "recent_attendance": PortalAttendanceSerializer(recent_attendance, many=True).data,
            "upcoming_sessions": upcoming_sessions,
            "training_summary": {
                "active_assignments_count": active_assignments.count(),
                "workout_count": workout_count,
                "latest_workout": {
                    "id": str(latest_workout.pk),
                    "performed_at": latest_workout.performed_at,
                    "status": latest_workout.status,
                    "perceived_difficulty": latest_workout.perceived_difficulty,
                    "session_title": (
                        latest_workout.scheduled_session.title
                        if latest_workout.scheduled_session_id
                        else (
                            latest_workout.assignment.snapshot_program.name
                            if latest_workout.assignment_id
                            else None
                        )
                    ),
                } if latest_workout else None,
            },
            "unread_notifications": Notification.objects.filter(
                recipient=request.user, is_read=False
            ).count(),
        })


class PortalBookingSerializer(serializers.ModelSerializer):
    establishment_name = serializers.CharField(source="establishment.name", read_only=True)
    coach_name = serializers.SerializerMethodField()
    booked_count = serializers.IntegerField(read_only=True)
    registration = serializers.SerializerMethodField()

    class Meta:
        model = TrainingSession
        fields = (
            "id", "kind", "title", "description", "starts_at", "ends_at",
            "capacity", "waitlist_enabled", "room", "status", "establishment_name",
            "coach_name", "booked_count", "registration",
        )
        read_only_fields = fields

    def get_coach_name(self, session):
        return session.coach.user.get_full_name() or session.coach.user.email

    def get_registration(self, session):
        registrations = getattr(session, "portal_registrations", [])
        if not registrations:
            return None
        return SessionRegistrationSerializer(registrations[0]).data


class PortalBookingListView(PortalClientMixin, generics.ListAPIView):
    serializer_class = PortalBookingSerializer

    def get_queryset(self):
        if self.is_swagger_fake_view():
            return TrainingSession.objects.none()
        client = self.get_client()
        linked_establishments = client.establishment_links.filter(
            is_active=True,
            establishment__is_active=True,
        ).values("establishment_id")
        return TrainingSession.objects.filter(
            establishment_id__in=linked_establishments,
            status=TrainingSession.Status.SCHEDULED,
            starts_at__gte=timezone.now(),
        ).annotate(
            booked_count=Count(
                "registrations",
                filter=Q(registrations__status__in=(
                    SessionRegistration.Status.BOOKED,
                    SessionRegistration.Status.ATTENDED,
                )),
            )
        ).select_related(
            "establishment", "coach__user"
        ).prefetch_related(
            Prefetch(
                "registrations",
                queryset=SessionRegistration.objects.filter(
                    client=client,
                    status__in=(SessionRegistration.Status.BOOKED, SessionRegistration.Status.WAITLISTED),
                ),
                to_attr="portal_registrations",
            )
        ).order_by("starts_at", "id")


class PortalBookingCreateSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()


class PortalBookingCreateView(PortalClientMixin, APIView):
    def post(self, request):
        serializer = PortalBookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = get_object_or_404(
            TrainingSession.objects.filter(
                establishment__in=self.get_client().establishments.filter(
                    is_active=True,
                    client_links__is_active=True,
                    client_links__client=self.get_client(),
                ),
                status=TrainingSession.Status.SCHEDULED,
            ),
            pk=serializer.validated_data["session_id"],
        )
        try:
            registration = register_session_member(
                session_id=session.pk,
                client=self.get_client(),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            if isinstance(detail, dict) and "permission" in detail:
                raise PermissionDenied(detail["permission"]) from exc
            raise ValidationError(detail) from exc
        return Response(SessionRegistrationSerializer(registration).data, status=201)


class PortalBookingCancelView(PortalClientMixin, APIView):
    def post(self, request, session_id):
        client = self.get_client()
        session = get_object_or_404(
            TrainingSession.objects.filter(
                establishment__in=client.establishments.filter(
                    is_active=True,
                    client_links__is_active=True,
                    client_links__client=client,
                ),
            ),
            pk=session_id,
        )
        try:
            registration = unregister_session_member(
                session_id=session.pk,
                client=client,
                actor=request.user,
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            if isinstance(detail, dict) and "permission" in detail:
                raise PermissionDenied(detail["permission"]) from exc
            raise ValidationError(detail) from exc
        return Response(SessionRegistrationSerializer(registration).data)
