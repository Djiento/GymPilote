from datetime import date, timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.models import User
from clients.models import Client
from establishments.models import Establishment, EstablishmentMembership

from .models import (
    CoachAvailability,
    CoachAvailabilityException,
    CoachEstablishment,
    CoachMemberLink,
    CoachProfile,
    CoachSpecialty,
    Exercise,
    Food,
    FoodDiaryEntry,
    NutritionAssignment,
    NutritionProgram,
    NutritionReview,
    ProgressAssessment,
    ProgressGoal,
    SessionRegistration,
    TrainingAssignment,
    TrainingProgramExercise,
    TrainingProgram,
    TrainingSession,
    WorkoutLog,
)
from .permissions import (
    can_access_member,
    coach_profiles_visible_to,
    establishments_with_training_permission,
    has_training_permission,
    is_member_account,
)
from .serializers import (
    CoachAvailabilityExceptionSerializer,
    CoachAvailabilitySerializer,
    CoachMemberLinkSerializer,
    CoachProfileSerializer,
    CoachSpecialtySerializer,
    ExerciseSerializer,
    FoodDiaryCreateSerializer,
    FoodDiaryEntrySerializer,
    FoodSerializer,
    NutritionAssignmentCreateSerializer,
    NutritionAssignmentSerializer,
    NutritionProgramSerializer,
    NutritionReviewSerializer,
    ProgressAssessmentSerializer,
    ProgressGoalSerializer,
    SessionRegistrationSerializer,
    TrainingAssignmentCreateSerializer,
    TrainingAssignmentSerializer,
    TrainingProgramSerializer,
    TrainingSessionSerializer,
    TrainingSessionMemberSerializer,
    WorkoutCreateSerializer,
    WorkoutLogSerializer,
)
from .services import (
    assign_member_to_coach,
    assign_nutrition_program,
    assign_training_program,
    cancel_training_session,
    create_availability_exception,
    create_coach_profile,
    delete_availability_exception,
    create_food_diary_entry,
    create_nutrition_program,
    create_nutrition_review,
    create_progress_assessment,
    create_progress_goal,
    create_training_program,
    create_training_session,
    create_workout,
    duplicate_nutrition_program,
    duplicate_training_program,
    nutrition_adherence,
    nutrition_progress_for_member,
    register_session_member,
    save_weekly_availability,
    set_coach_establishments,
    transition_nutrition_assignment,
    transition_training_assignment,
    transition_coach_member_link,
    unregister_session_member,
    update_availability_exception,
    update_food_diary_entry,
    update_nutrition_program,
    update_progress_goal,
    update_training_program,
    update_training_session,
    update_workout,
)


def _service_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        if isinstance(detail, dict) and "permission" in detail:
            raise PermissionDenied(detail["permission"]) from exc
        raise ValidationError(detail) from exc


def _establishment(user, establishment_id, codename):
    return get_object_or_404(
        establishments_with_training_permission(user, codename),
        pk=establishment_id,
        is_active=True,
    )


def _member_for_user_or_scope(user, member_id, establishment, codename, *, allow_self=True):
    member = get_object_or_404(Client.objects.select_related("organization", "user"), pk=member_id)
    if not member.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        raise NotFound()
    if not can_access_member(
        user,
        member,
        establishment,
        codename,
        allow_self=allow_self,
    ):
        raise NotFound()
    return member


def _establishment_for_member(user, member_id, establishment_id, codename):
    establishment = get_object_or_404(Establishment, pk=establishment_id, is_active=True)
    member = get_object_or_404(Client.objects.select_related("user"), pk=member_id)
    self_access = is_member_account(user, member)
    if self_access and member.organization_id == establishment.organization_id:
        if member.establishment_links.filter(
            establishment=establishment,
            is_active=True,
        ).exists():
            return establishment, member
    if not has_training_permission(user, establishment, codename):
        raise NotFound()
    return establishment, _member_for_user_or_scope(
        user, member_id, establishment, codename, allow_self=False
    )


def _training_scope(user, codename):
    return establishments_with_training_permission(user, codename)


def _is_coach_account(user):
    return EstablishmentMembership.objects.filter(
        user=user,
        is_active=True,
        role__name__iexact="coach",
    ).exists()


def _paginated_response(request, queryset, serializer_class):
    paginator = PageNumberPagination()
    page = paginator.paginate_queryset(queryset, request)
    return paginator.get_paginated_response(serializer_class(page, many=True).data)


class CoachViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = CoachProfileSerializer
    queryset = CoachProfile.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return coach_profiles_visible_to(self.request.user, "view_coachprofile").select_related(
            "organization", "user"
        ).prefetch_related("specialties", "establishment_links__establishment")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment_ids = data.pop("establishment_ids", [])
        specialty_ids = data.pop("specialty_ids", [])
        user = data.pop("user")
        if not establishment_ids:
            raise ValidationError({"establishment_ids": "Au moins un établissement est requis."})
        first_establishment = _establishment(
            request.user, establishment_ids[0], "manage_coachprofile"
        )
        specialties = CoachSpecialty.objects.filter(
            pk__in=specialty_ids,
        ).filter(Q(organization=first_establishment.organization) | Q(organization__isnull=True))
        if specialties.count() != len(set(specialty_ids)):
            raise ValidationError({"specialty_ids": "Spécialité inaccessible."})
        profile = _service_call(
            create_coach_profile,
            user=user,
            organization=first_establishment.organization,
            establishment_ids=establishment_ids,
            actor=request.user,
            **data,
        )
        profile.specialties.set(specialties)
        return Response(
            self.get_serializer(profile).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, *args, **kwargs):
        profile = self.get_object()
        active_link = profile.establishment_links.filter(is_active=True).select_related(
            "establishment"
        ).first()
        if active_link is None or not has_training_permission(
            request.user, active_link.establishment, "manage_coachprofile"
        ):
            raise PermissionDenied()
        serializer = self.get_serializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment_ids = data.pop("establishment_ids", None)
        specialty_ids = data.pop("specialty_ids", None)
        data.pop("user", None)
        for field in ("is_nutrition_professional", "nutrition_qualification"):
            if field in data and not has_training_permission(
                request.user,
                active_link.establishment,
                "manage_nutrition_program",
            ):
                raise PermissionDenied()
        for field, value in data.items():
            setattr(profile, field, value)
        profile.save()
        if establishment_ids is not None:
            establishments = list(
                _training_scope(request.user, "manage_coachprofile").filter(
                    pk__in=establishment_ids,
                    organization=profile.organization,
                )
            )
            if len(establishments) != len(set(establishment_ids)):
                raise ValidationError({"establishment_ids": "Établissement inaccessible."})
            _service_call(
                set_coach_establishments,
                coach=profile,
                establishments=establishments,
                actor=request.user,
            )
        if specialty_ids is not None:
            specialties = CoachSpecialty.objects.filter(pk__in=specialty_ids).filter(
                Q(organization=profile.organization) | Q(organization__isnull=True)
            )
            if specialties.count() != len(set(specialty_ids)):
                raise ValidationError({"specialty_ids": "Spécialité inaccessible."})
            profile.specialties.set(specialties)
        return Response(self.get_serializer(profile).data)

    @action(detail=True, methods=["get", "put"], url_path="availability")
    def availability(self, request, pk=None):
        coach = self.get_object()
        establishment_id = request.query_params.get("establishment_id") or request.data.get(
            "establishment_id"
        )
        if not establishment_id:
            raise ValidationError({"establishment_id": "Ce paramètre est requis."})
        establishment = _establishment(request.user, establishment_id, "manage_coach_availability" if request.method == "PUT" else "view_coachprofile")
        if not CoachEstablishment.objects.filter(
            coach=coach, establishment=establishment, is_active=True
        ).exists():
            raise NotFound()
        if request.method == "GET":
            slots = CoachAvailability.objects.filter(coach=coach, establishment=establishment)
            return Response(CoachAvailabilitySerializer(slots, many=True).data)
        serializer = CoachAvailabilitySerializer(data=request.data.get("slots", []), many=True)
        serializer.is_valid(raise_exception=True)
        slots = _service_call(
            save_weekly_availability,
            coach=coach,
            establishment=establishment,
            actor=request.user,
            slots=serializer.validated_data,
        )
        return Response(CoachAvailabilitySerializer(slots, many=True).data)

    @action(detail=True, methods=["post", "put", "delete"], url_path="availability-exceptions")
    def availability_exceptions(self, request, pk=None):
        coach = self.get_object()
        if request.method == "DELETE":
            exception_id = request.query_params.get("exception_id")
            exception = get_object_or_404(
                CoachAvailabilityException,
                pk=exception_id,
                coach=coach,
            )
            delete_availability_exception(exception=exception, actor=request.user)
            return Response(status=status.HTTP_204_NO_CONTENT)
        if request.method == "PUT":
            exception_id = request.data.get("exception_id")
            exception = get_object_or_404(
                CoachAvailabilityException,
                pk=exception_id,
                coach=coach,
            )
            serializer = CoachAvailabilityExceptionSerializer(
                exception,
                data=request.data,
                partial=True,
            )
            serializer.is_valid(raise_exception=True)
            fields = {
                key: value
                for key, value in serializer.validated_data.items()
                if key in {"starts_at", "ends_at", "kind", "reason"}
            }
            exception = _service_call(
                update_availability_exception,
                exception=exception,
                actor=request.user,
                fields=fields,
            )
            return Response(CoachAvailabilityExceptionSerializer(exception).data)
        serializer = CoachAvailabilityExceptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        establishment = _establishment(
            request.user, data["establishment_id"], "manage_coach_availability"
        )
        exception = _service_call(
            create_availability_exception,
            coach=coach,
            establishment=establishment,
            starts_at=data["starts_at"],
            ends_at=data["ends_at"],
            kind=data["kind"],
            reason=data.get("reason", ""),
            actor=request.user,
        )
        return Response(
            CoachAvailabilityExceptionSerializer(exception).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get", "post", "patch"], url_path="members")
    def members(self, request, pk=None):
        coach = self.get_object()
        if request.method == "GET":
            establishment_id = request.query_params.get("establishment_id")
            if not establishment_id:
                raise ValidationError({"establishment_id": "Ce paramètre est requis."})
            establishment = _establishment(
                request.user,
                establishment_id,
                "view_training_progress",
            )
            links = CoachMemberLink.objects.filter(
                coach=coach,
                establishment=establishment,
            ).select_related("coach__user", "client", "establishment")
            if not request.user.is_superuser and establishment.organization.owner_id != request.user.pk:
                if not has_training_permission(request.user, establishment, "manage_coachprofile"):
                    links = links.filter(
                        coach__user=request.user,
                        is_active=True,
                    )
            return _paginated_response(request, links, CoachMemberLinkSerializer)
        if request.method == "PATCH":
            link = get_object_or_404(
                CoachMemberLink,
                pk=request.data.get("link_id"),
                coach=coach,
            )
            status_value = request.data.get("status")
            if status_value not in CoachMemberLink.Status.values:
                raise ValidationError({"status": "Statut de rattachement invalide."})
            link = _service_call(
                transition_coach_member_link,
                link=link,
                actor=request.user,
                target_status=status_value,
                reason=request.data.get("reason", ""),
            )
            return Response(CoachMemberLinkSerializer(link).data)
        establishment = _establishment(
            request.user,
            request.data.get("establishment_id"),
            "manage_coachprofile",
        )
        client = get_object_or_404(
            Client,
            pk=request.data.get("member_id"),
        )
        link = _service_call(
            assign_member_to_coach,
            coach=coach,
            client=client,
            establishment=establishment,
            actor=request.user,
        )
        return Response(CoachMemberLinkSerializer(link).data, status=status.HTTP_201_CREATED)


class CoachSpecialtyViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = CoachSpecialtySerializer
    queryset = CoachSpecialty.objects.all()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return CoachSpecialty.objects.filter(
            Q(organization__isnull=True)
            | Q(organization__establishments__in=_training_scope(self.request.user, "view_coachprofile"))
        ).distinct()

    def perform_create(self, serializer):
        establishment_id = self.request.data.get("establishment_id")
        if establishment_id:
            establishment = _establishment(
                self.request.user, establishment_id, "manage_coachprofile"
            )
            serializer.save(organization=establishment.organization)
        elif self.request.user.is_superuser:
            serializer.save(organization=None)
        else:
            raise PermissionDenied()


class ExerciseViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = ExerciseSerializer
    queryset = Exercise.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        scope = _training_scope(self.request.user, "view_trainingprogram")
        return Exercise.objects.filter(
            Q(organization__isnull=True) | Q(organization__establishments__in=scope)
        ).distinct()

    def perform_create(self, serializer):
        establishment = _establishment(
            self.request.user,
            self.request.data.get("establishment_id"),
            "manage_exercise_catalog",
        )
        serializer.save(organization=establishment.organization)

    def perform_update(self, serializer):
        exercise = self.get_object()
        if exercise.organization_id is None:
            raise PermissionDenied("Le catalogue global est en lecture seule.")
        establishment = _training_scope(self.request.user, "manage_exercise_catalog").filter(
            organization=exercise.organization
        ).first()
        if not establishment:
            raise PermissionDenied()
        serializer.save()


class TrainingProgramViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = TrainingProgramSerializer
    queryset = TrainingProgram.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        scope = _training_scope(self.request.user, "view_trainingprogram")
        queryset = TrainingProgram.objects.filter(
            Q(establishment__in=scope)
            | Q(snapshot_for_client__user=self.request.user)
        ).select_related("organization", "establishment", "coach__user").prefetch_related(
            "days__exercises__exercise"
        )
        if _is_coach_account(self.request.user):
            queryset = queryset.filter(
                Q(coach__user=self.request.user)
                | Q(snapshot_for_client__user=self.request.user)
            )
        return queryset

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment = _establishment(
            request.user, data.pop("establishment_id"), "manage_training_program"
        )
        coach = get_object_or_404(
            CoachProfile,
            pk=data.pop("coach_id"),
            organization=establishment.organization,
        )
        days = data.pop("days", [])
        program = _service_call(
            create_training_program,
            actor=request.user,
            establishment=establishment,
            coach=coach,
            days=days,
            **data,
        )
        return Response(self.get_serializer(program).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        program = self.get_object()
        serializer = self.get_serializer(program, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.pop("establishment_id", None)
        data.pop("coach_id", None)
        days = data.pop("days", None)
        updated = _service_call(
            update_training_program,
            program=program,
            actor=request.user,
            fields=data,
            days=days,
        )
        return Response(self.get_serializer(updated).data)

    @action(detail=True, methods=["post"])
    def duplicate(self, request, pk=None):
        copy = _service_call(
            duplicate_training_program,
            program=self.get_object(),
            actor=request.user,
            name=request.data.get("name"),
        )
        return Response(self.get_serializer(copy).data, status=status.HTTP_201_CREATED)


class TrainingAssignmentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = TrainingAssignmentSerializer
    queryset = TrainingAssignment.objects.none()

    def get_queryset(self):
        queryset = TrainingAssignment.objects.filter(
            Q(establishment__in=_training_scope(self.request.user, "view_training_progress"))
            | Q(client__user=self.request.user)
        ).select_related(
            "client", "coach__user", "source_program", "snapshot_program", "establishment"
        )
        if self.request.user.is_superuser:
            return queryset
        if _is_coach_account(self.request.user):
            return queryset.filter(
                Q(client__coach_links__coach__user=self.request.user,
                  client__coach_links__establishment=F("establishment"),
                  client__coach_links__is_active=True)
                | Q(client__user=self.request.user)
            ).distinct()
        return queryset.filter(
            Q(establishment__organization__owner=self.request.user)
            | Q(establishment__in=_training_scope(self.request.user, "view_training_progress"))
            | Q(client__user=self.request.user)
        ).distinct()

    def create(self, request, *args, **kwargs):
        serializer = TrainingAssignmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        program = get_object_or_404(
            TrainingProgram.objects.filter(
                establishment__in=_training_scope(request.user, "assign_training_program")
            ),
            pk=data["program_id"],
        )
        client = get_object_or_404(Client, pk=data["client_id"])
        coach = get_object_or_404(CoachProfile, pk=data["coach_id"])
        assignment = _service_call(
            assign_training_program,
            program=program,
            client=client,
            coach=coach,
            actor=request.user,
            **{key: value for key, value in data.items() if key not in {"program_id", "client_id", "coach_id"}},
        )
        return Response(self.get_serializer(assignment).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        return self._transition(request, TrainingAssignment.Status.PAUSED)

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        return self._transition(request, TrainingAssignment.Status.ACTIVE)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self._transition(request, TrainingAssignment.Status.COMPLETED)

    def _transition(self, request, target):
        assignment = _service_call(
            transition_training_assignment,
            assignment=self.get_object(),
            actor=request.user,
            target_status=target,
            reason=request.data.get("reason", ""),
        )
        return Response(self.get_serializer(assignment).data)


class TrainingSessionViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = TrainingSessionSerializer
    queryset = TrainingSession.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_serializer_class(self):
        user = self.request.user
        if (
            hasattr(user, "client_profile")
            and not user.is_superuser
            and not user.organizations.exists()
            and not EstablishmentMembership.objects.filter(
                user=user,
                is_active=True,
                role__permissions__codename="manage_training_session",
                role__permissions__content_type__app_label="training",
            ).exists()
        ):
            return TrainingSessionMemberSerializer
        return self.serializer_class

    def get_queryset(self):
        queryset = TrainingSession.objects.filter(
            Q(establishment__in=_training_scope(self.request.user, "view_trainingsession"))
            | Q(establishment__client_links__client__user=self.request.user,
                establishment__client_links__is_active=True)
        ).select_related("organization", "establishment", "coach__user").prefetch_related(
            "registrations__client"
        )
        if self.request.user.is_superuser:
            return queryset
        if _is_coach_account(self.request.user):
            return queryset.filter(
                Q(coach__user=self.request.user)
                | Q(registrations__client__user=self.request.user)
            ).distinct()
        return queryset.filter(
            Q(establishment__organization__owner=self.request.user)
            | Q(establishment__memberships__user=self.request.user, establishment__memberships__is_active=True)
            | Q(registrations__client__user=self.request.user)
            | Q(
                establishment__client_links__client__user=self.request.user,
                establishment__client_links__is_active=True,
            )
        ).distinct()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment = _establishment(
            request.user, data.pop("establishment_id"), "manage_training_session"
        )
        coach = get_object_or_404(CoachProfile, pk=data.pop("coach_id"))
        session = _service_call(
            create_training_session,
            actor=request.user,
            establishment=establishment,
            coach=coach,
            **data,
        )
        return Response(self.get_serializer(session).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        session = self.get_object()
        serializer = self.get_serializer(session, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.pop("establishment_id", None)
        data.pop("coach_id", None)
        updated = _service_call(
            update_training_session,
            session=session,
            actor=request.user,
            fields=data,
        )
        return Response(self.get_serializer(updated).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        session = _service_call(
            cancel_training_session,
            session=self.get_object(),
            actor=request.user,
            reason=request.data.get("reason", ""),
        )
        return Response(self.get_serializer(session).data)

    @action(detail=True, methods=["post"])
    def register(self, request, pk=None):
        session = self.get_object()
        client_id = request.data.get("client_id")
        if not client_id and hasattr(request.user, "client_profile"):
            client_id = request.user.client_profile.pk
        client = get_object_or_404(Client, pk=client_id)
        registration = _service_call(
            register_session_member,
            session_id=session.pk,
            client=client,
            actor=request.user,
        )
        return Response(
            SessionRegistrationSerializer(registration).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def unregister(self, request, pk=None):
        session = self.get_object()
        client_id = request.data.get("client_id")
        if not client_id and hasattr(request.user, "client_profile"):
            client_id = request.user.client_profile.pk
        client = get_object_or_404(Client, pk=client_id)
        registration = _service_call(
            unregister_session_member,
            session_id=session.pk,
            client=client,
            actor=request.user,
        )
        return Response(SessionRegistrationSerializer(registration).data)

    @action(detail=True, methods=["get"])
    def participants(self, request, pk=None):
        session = self.get_object()
        registrations = session.registrations.select_related("client").exclude(
            status=SessionRegistration.Status.CANCELLED
        )
        if hasattr(request.user, "client_profile") and not has_training_permission(
            request.user, session.establishment, "manage_training_session"
        ):
            registrations = registrations.filter(client=request.user.client_profile)
        return Response(SessionRegistrationSerializer(registrations, many=True).data)

    @action(detail=True, methods=["post"], url_path=r"participants/(?P<registration_id>[^/.]+)/attendance")
    def mark_attendance(self, request, pk=None, registration_id=None):
        from attendance.models import Attendance
        from .services import mark_session_attendance

        if not isinstance(request.data.get("attended"), bool):
            raise ValidationError({"attended": "Une valeur booléenne est requise."})
        session = self.get_object()
        registration = get_object_or_404(
            SessionRegistration.objects.filter(session=session),
            pk=registration_id,
        )
        general_attendance_id = request.data.get("attendance_id")
        general_attendance = (
            get_object_or_404(Attendance, pk=general_attendance_id)
            if general_attendance_id
            else None
        )
        updated = _service_call(
            mark_session_attendance,
            registration=registration,
            actor=request.user,
            attended=request.data["attended"],
            general_attendance=general_attendance,
        )
        return Response(SessionRegistrationSerializer(updated).data)


class WorkoutViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = WorkoutLogSerializer
    queryset = WorkoutLog.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        queryset = WorkoutLog.objects.filter(
            Q(establishment__in=_training_scope(self.request.user, "view_training_progress"))
            | Q(client__user=self.request.user)
        ).select_related("client", "coach__user", "assignment", "scheduled_session").prefetch_related(
            "exercises__exercise", "exercises__sets"
        )
        if self.request.user.is_superuser:
            pass
        elif _is_coach_account(self.request.user):
            queryset = queryset.filter(
                Q(coach__user=self.request.user)
                | Q(client__user=self.request.user)
                | Q(client__coach_links__coach__user=self.request.user,
                    client__coach_links__is_active=True)
            ).distinct()
        else:
            queryset = queryset.filter(
                Q(establishment__organization__owner=self.request.user)
                | Q(client__user=self.request.user)
                | Q(coach__user=self.request.user)
                | Q(establishment__memberships__user=self.request.user, establishment__memberships__is_active=True)
            ).distinct()
        client_id = self.request.query_params.get("client_id")
        establishment_id = self.request.query_params.get("establishment_id")
        if client_id:
            queryset = queryset.filter(client_id=client_id)
        if establishment_id:
            queryset = queryset.filter(establishment_id=establishment_id)
        return queryset

    def create(self, request, *args, **kwargs):
        serializer = WorkoutCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        client = get_object_or_404(Client, pk=data.pop("client_id"))
        establishment = get_object_or_404(Establishment, pk=data.pop("establishment_id"))
        coach_id = data.pop("coach_id", None)
        coach = get_object_or_404(CoachProfile, pk=coach_id) if coach_id else None
        assignment_id = data.pop("assignment_id", None)
        session_id = data.pop("scheduled_session_id", None)
        assignment = get_object_or_404(TrainingAssignment, pk=assignment_id) if assignment_id else None
        scheduled_session = get_object_or_404(TrainingSession, pk=session_id) if session_id else None
        raw_exercises = data.pop("exercises", [])
        exercises = []
        from .models import Exercise
        for raw in raw_exercises:
            exercise_data = dict(raw)
            exercise_id = exercise_data.pop("exercise_id", None)
            planned_id = exercise_data.pop("planned_exercise_id", None)
            if not exercise_id:
                raise ValidationError({"exercises": "Chaque exercice doit avoir exercise_id."})
            exercise_data["exercise"] = get_object_or_404(Exercise, pk=exercise_id)
            if planned_id:
                exercise_data["planned_exercise"] = get_object_or_404(
                    TrainingProgramExercise, pk=planned_id
                )
            sets = exercise_data.pop("sets", [])
            exercise_data["sets"] = sets
            exercises.append(exercise_data)
        workout = _service_call(
            create_workout,
            client=client,
            establishment=establishment,
            actor=request.user,
            exercises=exercises,
            coach=coach,
            assignment=assignment,
            scheduled_session=scheduled_session,
            **data,
        )
        return Response(self.get_serializer(workout).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        workout = self.get_object()
        serializer = self.get_serializer(workout, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        exercises = data.pop("exercises", None)
        updated = _service_call(
            update_workout,
            workout=workout,
            actor=request.user,
            fields=data,
            exercises=exercises,
        )
        return Response(self.get_serializer(updated).data)


class FoodViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = FoodSerializer
    queryset = Food.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        scope = _training_scope(self.request.user, "view_nutrition_program")
        return Food.objects.filter(
            Q(organization__isnull=True, establishment__isnull=True)
            | Q(organization__establishments__in=scope)
            | Q(establishment__in=scope)
        ).distinct()

    def perform_create(self, serializer):
        establishment = _establishment(
            self.request.user,
            self.request.data.get("establishment_id"),
            "manage_food_catalog",
        )
        scope = self.request.data.get("scope", "establishment")
        if scope == "organization":
            serializer.save(organization=establishment.organization, establishment=None)
        elif scope == "establishment":
            serializer.save(
                organization=establishment.organization,
                establishment=establishment,
            )
        else:
            raise ValidationError({"scope": "Utilisez organization ou establishment."})

    def perform_update(self, serializer):
        food = self.get_object()
        if food.organization_id is None and food.establishment_id is None:
            raise PermissionDenied("Le catalogue global est en lecture seule.")
        establishment = food.establishment or _training_scope(
            self.request.user, "manage_food_catalog"
        ).filter(organization=food.organization).first()
        if not establishment or not has_training_permission(
            self.request.user, establishment, "manage_food_catalog"
        ):
            raise PermissionDenied()
        serializer.save()


class NutritionProgramViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = NutritionProgramSerializer
    queryset = NutritionProgram.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        scope = _training_scope(self.request.user, "view_nutrition_program")
        queryset = NutritionProgram.objects.filter(
            Q(establishment__in=scope) | Q(member__user=self.request.user)
        ).select_related("organization", "establishment", "coach__user", "member").prefetch_related(
            "weeks__days__meals__foods__alternatives"
        )
        if self.request.user.is_superuser:
            return queryset
        if _is_coach_account(self.request.user):
            return queryset.filter(
                Q(coach__user=self.request.user) | Q(member__user=self.request.user)
            ).distinct()
        return queryset.filter(
            Q(establishment__organization__owner=self.request.user)
            | Q(coach__user=self.request.user)
            | Q(member__user=self.request.user)
            | Q(establishment__memberships__user=self.request.user, establishment__memberships__is_active=True)
        ).distinct()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment = _establishment(
            request.user, data.pop("establishment_id"), "manage_nutrition_program"
        )
        coach = get_object_or_404(CoachProfile, pk=data.pop("coach_id"))
        weeks = data.pop("weeks", [])
        data.pop("professional_qualified", None)
        data.pop("member", None)
        data.pop("is_template", None)
        program = _service_call(
            create_nutrition_program,
            actor=request.user,
            establishment=establishment,
            coach=coach,
            weeks=weeks,
            **data,
        )
        return Response(self.get_serializer(program).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        program = self.get_object()
        serializer = self.get_serializer(program, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.pop("establishment_id", None)
        data.pop("coach_id", None)
        weeks = data.pop("weeks", None)
        updated = _service_call(
            update_nutrition_program,
            program=program,
            actor=request.user,
            fields=data,
            weeks=weeks,
        )
        return Response(self.get_serializer(updated).data)

    @action(detail=True, methods=["post"])
    def duplicate(self, request, pk=None):
        clone = _service_call(
            duplicate_nutrition_program,
            program=self.get_object(),
            actor=request.user,
            name=request.data.get("name"),
        )
        return Response(self.get_serializer(clone).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        serializer = NutritionAssignmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assignment = _service_call(
            assign_nutrition_program,
            program=self.get_object(),
            member=get_object_or_404(Client, pk=data["member_id"]),
            coach=get_object_or_404(CoachProfile, pk=data["coach_id"]),
            actor=request.user,
            **{key: value for key, value in data.items() if key not in {"member_id", "coach_id"}},
        )
        return Response(NutritionAssignmentSerializer(assignment).data, status=status.HTTP_201_CREATED)


class NutritionAssignmentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = NutritionAssignmentSerializer
    queryset = NutritionAssignment.objects.none()

    def get_queryset(self):
        return NutritionAssignment.objects.filter(
            Q(establishment__in=_training_scope(self.request.user, "view_nutrition_progress"))
            | Q(member__user=self.request.user)
        ).select_related(
            "member", "coach__user", "source_program", "snapshot_program", "establishment"
        ).distinct()

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        return self._transition(request, NutritionAssignment.Status.PAUSED)

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        return self._transition(request, NutritionAssignment.Status.ACTIVE)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self._transition(request, NutritionAssignment.Status.COMPLETED)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        return self._transition(request, NutritionAssignment.Status.ARCHIVED)

    def _transition(self, request, status_value):
        assignment = _service_call(
            transition_nutrition_assignment,
            assignment=self.get_object(),
            actor=request.user,
            target_status=status_value,
        )
        return Response(self.get_serializer(assignment).data)


class MemberProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, member_id):
        establishment_id = request.query_params.get("establishment_id")
        if not establishment_id:
            raise ValidationError({"establishment_id": "Ce paramètre est requis."})
        establishment, member = _establishment_for_member(
            request.user, member_id, establishment_id, "view_training_progress"
        )
        assessments = ProgressAssessment.objects.filter(
            client=member, establishment=establishment
        ).select_related("coach__user")[:20]
        goals = ProgressGoal.objects.filter(client=member, establishment=establishment)[:20]
        training_assignments = TrainingAssignment.objects.filter(
            client=member, establishment=establishment
        ).select_related("coach__user", "snapshot_program")
        nutrition_assignments = NutritionAssignment.objects.filter(
            member=member, establishment=establishment
        ).select_related("coach__user", "snapshot_program")
        upcoming_sessions = TrainingSession.objects.filter(
            establishment=establishment,
            registrations__client=member,
            registrations__status=SessionRegistration.Status.BOOKED,
            status=TrainingSession.Status.SCHEDULED,
            starts_at__gte=timezone.now(),
        ).select_related("coach__user").order_by("starts_at")[:10]
        workouts = WorkoutLog.objects.filter(
            client=member, establishment=establishment
        ).prefetch_related("exercises__sets")[:10]
        return Response({
            "member_id": member.pk,
            "training_assignments": TrainingAssignmentSerializer(training_assignments, many=True).data,
            "nutrition_assignments": NutritionAssignmentSerializer(nutrition_assignments, many=True).data,
            "upcoming_sessions": TrainingSessionSerializer(upcoming_sessions, many=True).data,
            "recent_workouts": WorkoutLogSerializer(workouts, many=True).data,
            "assessments": ProgressAssessmentSerializer(assessments, many=True).data,
            "goals": ProgressGoalSerializer(goals, many=True).data,
            "recent_food_diary": FoodDiaryEntrySerializer(
                FoodDiaryEntry.objects.filter(
                    member=member,
                    establishment=establishment,
                ).select_related("planned_meal").prefetch_related("items__food")[:10],
                many=True,
            ).data,
            "recent_nutrition_reviews": NutritionReviewSerializer(
                NutritionReview.objects.filter(
                    assignment__member=member,
                    assignment__establishment=establishment,
                ).select_related("coach__user")[:5],
                many=True,
            ).data,
        })


class MemberAssessmentsView(APIView):
    permission_classes = [IsAuthenticated]

    def _scope(self, request, member_id):
        establishment_id = request.data.get("establishment_id") or request.query_params.get("establishment_id")
        if not establishment_id:
            raise ValidationError({"establishment_id": "Ce paramètre est requis."})
        codename = (
            "manage_training_progress"
            if request.method == "POST"
            else "view_training_progress"
        )
        establishment, member = _establishment_for_member(
            request.user, member_id, establishment_id, codename
        )
        return establishment, member

    def get(self, request, member_id):
        establishment, member = self._scope(request, member_id)
        queryset = ProgressAssessment.objects.filter(
            establishment=establishment, client=member
        ).select_related("coach__user")
        return _paginated_response(request, queryset, ProgressAssessmentSerializer)

    def post(self, request, member_id):
        establishment, member = self._scope(request, member_id)
        serializer = ProgressAssessmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        coach = get_object_or_404(CoachProfile, pk=request.data.get("coach_id"))
        assessment = _service_call(
            create_progress_assessment,
            client=member,
            establishment=establishment,
            coach=coach,
            actor=request.user,
            **{key: value for key, value in serializer.validated_data.items() if key != "coach"},
        )
        return Response(ProgressAssessmentSerializer(assessment).data, status=status.HTTP_201_CREATED)


class MemberGoalsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, member_id):
        establishment, member = _establishment_for_member(
            request.user,
            member_id,
            request.query_params.get("establishment_id"),
            "view_training_progress",
        )
        goals = ProgressGoal.objects.filter(client=member, establishment=establishment)
        return _paginated_response(request, goals, ProgressGoalSerializer)

    def post(self, request, member_id):
        establishment = _establishment(
            request.user, request.data.get("establishment_id"), "manage_training_progress"
        )
        member = _member_for_user_or_scope(
            request.user, member_id, establishment, "manage_training_progress", allow_self=False
        )
        serializer = ProgressGoalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        coach = get_object_or_404(CoachProfile, pk=request.data.get("coach_id"))
        goal = _service_call(
            create_progress_goal,
            client=member,
            establishment=establishment,
            coach=coach,
            actor=request.user,
            **{key: value for key, value in serializer.validated_data.items() if key != "coach"},
        )
        return Response(ProgressGoalSerializer(goal).data, status=status.HTTP_201_CREATED)


class ProgressGoalDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        goal = get_object_or_404(
            ProgressGoal.objects.filter(
                establishment__in=_training_scope(request.user, "manage_training_progress")
            ),
            pk=pk,
        )
        serializer = ProgressGoalSerializer(goal, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = _service_call(
            update_progress_goal,
            goal=goal,
            actor=request.user,
            fields=serializer.validated_data,
        )
        return Response(ProgressGoalSerializer(updated).data)


class MemberFoodDiaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, member_id):
        establishment, member = _establishment_for_member(
            request.user, member_id, request.query_params.get("establishment_id"),
            "view_nutrition_progress",
        )
        entries = FoodDiaryEntry.objects.filter(
            member=member, establishment=establishment
        ).select_related("assignment", "planned_meal", "recorded_by").prefetch_related("items__food")
        start = request.query_params.get("start_date")
        end = request.query_params.get("end_date")
        if start:
            entries = entries.filter(meal_date__gte=start)
        if end:
            entries = entries.filter(meal_date__lte=end)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(entries, request)
        serializer = FoodDiaryEntrySerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request, member_id):
        serializer = FoodDiaryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        establishment, member = _establishment_for_member(
            request.user,
            member_id,
            data.pop("establishment_id"),
            "view_nutrition_progress",
        )
        assignment_id = data.pop("assignment_id", None)
        planned_meal_id = data.pop("planned_meal_id", None)
        assignment = get_object_or_404(NutritionAssignment, pk=assignment_id) if assignment_id else None
        from .models import NutritionMeal
        planned_meal = get_object_or_404(NutritionMeal, pk=planned_meal_id) if planned_meal_id else None
        items = data.pop("items", [])
        # ModelSerializer data contains related model instances for food references.
        entry = _service_call(
            create_food_diary_entry,
            member=member,
            establishment=establishment,
            actor=request.user,
            items=items,
            assignment=assignment,
            planned_meal=planned_meal,
            **data,
        )
        return Response(FoodDiaryEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class FoodDiaryDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        entry = get_object_or_404(FoodDiaryEntry.objects.select_related(
            "member__user", "establishment"
        ), pk=pk)
        if not is_member_account(request.user, entry.member) and not has_training_permission(
            request.user, entry.establishment, "view_nutrition_progress"
        ):
            raise NotFound()
        serializer = FoodDiaryEntrySerializer(entry, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        fields = dict(serializer.validated_data)
        items = fields.pop("items", None)
        entry = _service_call(
            update_food_diary_entry,
            entry=entry,
            actor=request.user,
            fields=fields,
            items=items,
        )
        return Response(FoodDiaryEntrySerializer(entry).data)


class MemberNutritionProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, member_id):
        establishment, member = _establishment_for_member(
            request.user, member_id, request.query_params.get("establishment_id"),
            "view_nutrition_progress",
        )
        assignments = NutritionAssignment.objects.filter(
            member=member, establishment=establishment
        ).select_related("snapshot_program")
        diary = FoodDiaryEntry.objects.filter(
            member=member, establishment=establishment
        ).select_related("planned_meal").prefetch_related("items__food")[:10]
        reviews = NutritionReview.objects.filter(
            assignment__member=member, assignment__establishment=establishment
        ).select_related("coach__user")[:10]
        return Response({
            "assignments": NutritionAssignmentSerializer(assignments, many=True).data,
            "recent_diary": FoodDiaryEntrySerializer(diary, many=True).data,
            "recent_reviews": NutritionReviewSerializer(reviews, many=True).data,
        })


class MemberNutritionSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, member_id):
        establishment, member = _establishment_for_member(
            request.user, member_id, request.query_params.get("establishment_id"),
            "view_nutrition_progress",
        )
        assignment_id = request.query_params.get("assignment_id")
        assignment = get_object_or_404(
            NutritionAssignment.objects.filter(member=member, establishment=establishment),
            pk=assignment_id,
        )
        start = request.query_params.get("start_date")
        end = request.query_params.get("end_date")
        try:
            start_date = date.fromisoformat(start) if start else None
            end_date = date.fromisoformat(end) if end else None
        except ValueError as exc:
            raise ValidationError({"date": "Les dates doivent respecter le format YYYY-MM-DD."}) from exc
        summary = nutrition_adherence(
            assignment,
            start_date=start_date,
            end_date=end_date,
        )
        return Response({"assignment_id": assignment.pk, **summary})


class MemberNutritionReviewsView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, member_id):
        establishment = _establishment(
            request.user, request.data.get("establishment_id"), "manage_nutrition_review"
        )
        member = _member_for_user_or_scope(
            request.user, member_id, establishment, "manage_nutrition_review", allow_self=False
        )
        assignment = get_object_or_404(
            NutritionAssignment.objects.filter(member=member, establishment=establishment),
            pk=request.data.get("assignment_id"),
        )
        serializer = NutritionReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = _service_call(
            create_nutrition_review,
            assignment=assignment,
            actor=request.user,
            period=serializer.validated_data["period"],
            period_start=serializer.validated_data["period_start"],
            period_end=serializer.validated_data["period_end"],
            member_comment=serializer.validated_data.get("member_comment", ""),
            coach_observation=serializer.validated_data.get("coach_observation", ""),
        )
        return Response(NutritionReviewSerializer(review).data, status=status.HTTP_201_CREATED)


class TrainingDashboardView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "reports"

    def get(self, request):
        establishment_id = request.query_params.get("establishment_id")
        if not establishment_id:
            raise ValidationError({"establishment_id": "Ce paramètre est requis."})
        establishment = _establishment(request.user, establishment_id, "view_training_reports")
        start_raw = request.query_params.get("start_date")
        end_raw = request.query_params.get("end_date")
        try:
            start = date.fromisoformat(start_raw) if start_raw else None
            end = date.fromisoformat(end_raw) if end_raw else None
        except ValueError as exc:
            raise ValidationError({"date": "Les dates doivent respecter le format YYYY-MM-DD."}) from exc
        if start and end and end < start:
            raise ValidationError({"end_date": "La fin doit être égale ou postérieure au début."})
        sessions = TrainingSession.objects.filter(establishment=establishment)
        if start:
            sessions = sessions.filter(starts_at__date__gte=start)
        if end:
            sessions = sessions.filter(starts_at__date__lte=end)
        registrations = SessionRegistration.objects.filter(session__in=sessions)
        active_assignments = TrainingAssignment.objects.filter(
            establishment=establishment, status=TrainingAssignment.Status.ACTIVE
        )
        nutrition_active = NutritionAssignment.objects.filter(
            establishment=establishment, status=NutritionAssignment.Status.ACTIVE
        )
        local_today = timezone.localdate()
        active_client_ids = active_assignments.values_list("client_id", flat=True).distinct()
        members_without_recent_workout = Client.objects.filter(
            pk__in=active_client_ids
        ).exclude(
            workout_logs__establishment=establishment,
            workout_logs__performed_at__gte=timezone.now() - timedelta(days=30),
        ).distinct().count()
        training_expiring_soon = active_assignments.filter(
            planned_end_date__gte=local_today,
            planned_end_date__lte=local_today + timedelta(days=30),
        ).count()
        nutrition_expiring_soon = nutrition_active.filter(
            ends_on__gte=local_today,
            ends_on__lte=local_today + timedelta(days=30),
        ).count()
        booked = registrations.filter(
            status__in=[SessionRegistration.Status.BOOKED, SessionRegistration.Status.ATTENDED]
        ).count()
        attended = registrations.filter(status=SessionRegistration.Status.ATTENDED).count()
        return Response({
            "active_coaches": CoachProfile.objects.filter(
                establishment_links__establishment=establishment,
                establishment_links__is_active=True,
                is_active=True,
            ).distinct().count(),
            "active_training_programs": TrainingProgram.objects.filter(
                establishment=establishment, status=TrainingProgram.Status.PUBLISHED,
                snapshot_for_client__isnull=True,
            ).count(),
            "members_followed": active_assignments.values("client_id").distinct().count(),
            "active_nutrition_assignments": nutrition_active.count(),
            "training_assignments_expiring_in_30_days": training_expiring_soon,
            "nutrition_assignments_expiring_in_30_days": nutrition_expiring_soon,
            "members_without_workout_in_30_days": members_without_recent_workout,
            "scheduled_sessions": sessions.filter(status=TrainingSession.Status.SCHEDULED).count(),
            "completed_sessions": sessions.filter(status=TrainingSession.Status.COMPLETED).count(),
            "cancelled_sessions": sessions.filter(status=TrainingSession.Status.CANCELLED).count(),
            "booked_participations": registrations.filter(
                status__in=[SessionRegistration.Status.BOOKED, SessionRegistration.Status.ATTENDED]
            ).count(),
            "participation_rate": attended / booked if booked else None,
            "unique_participants": registrations.filter(
                status__in=[SessionRegistration.Status.BOOKED, SessionRegistration.Status.ATTENDED]
            ).values("client_id").distinct().count(),
            "completed_workouts": WorkoutLog.objects.filter(
                establishment=establishment, status=WorkoutLog.Status.VALIDATED,
                **({"performed_at__date__gte": start} if start else {}),
                **({"performed_at__date__lte": end} if end else {}),
            ).count(),
        })


class TrainingReportsView(TrainingDashboardView):
    def get(self, request):
        response = super().get(request)
        establishment_id = request.query_params.get("establishment_id")
        establishment = _establishment(request.user, establishment_id, "view_training_reports")
        activity = TrainingAssignment.objects.filter(
            establishment=establishment
        ).values("coach__user__first_name", "coach__user__last_name").annotate(
            members=Count("client_id", distinct=True),
            assignments=Count("id"),
        )
        response.data["activity_by_coach"] = list(activity)
        return response


class TrainingAssignmentActionsView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action_name):
        assignment = get_object_or_404(
            TrainingAssignment.objects.filter(
                establishment__in=_training_scope(request.user, "assign_training_program")
            ),
            pk=pk,
        )
        targets = {
            "pause": TrainingAssignment.Status.PAUSED,
            "resume": TrainingAssignment.Status.ACTIVE,
            "complete": TrainingAssignment.Status.COMPLETED,
        }
        target = targets.get(action_name)
        if target is None:
            raise NotFound()
        assignment = _service_call(
            transition_training_assignment,
            assignment=assignment,
            actor=request.user,
            target_status=target,
            reason=request.data.get("reason", ""),
        )
        return Response(TrainingAssignmentSerializer(assignment).data)


class NutritionAssignmentActionsView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action_name):
        assignment = get_object_or_404(
            NutritionAssignment.objects.filter(
                establishment__in=_training_scope(request.user, "view_nutrition_progress")
            ),
            pk=pk,
        )
        targets = {
            "pause": NutritionAssignment.Status.PAUSED,
            "resume": NutritionAssignment.Status.ACTIVE,
            "complete": NutritionAssignment.Status.COMPLETED,
        }
        target = targets.get(action_name)
        if target is None:
            raise NotFound()
        assignment = _service_call(
            transition_nutrition_assignment,
            assignment=assignment,
            actor=request.user,
            target_status=target,
        )
        return Response(NutritionAssignmentSerializer(assignment).data)
