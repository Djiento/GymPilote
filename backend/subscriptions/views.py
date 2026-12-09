from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from clients.models import Client
from clients.permissions import accessible_clients, has_client_permission
from establishments.models import Establishment
from organizations.models import Organization

from . import services
from .dates import establishment_today
from .models import (
    Subscription,
    SubscriptionEvent,
    SubscriptionPlanAvailability,
)
from .permissions import (
    accessible_subscription_plans,
    accessible_subscriptions,
    establishments_with_subscription_permission,
    has_establishment_subscription_permission,
    has_organization_subscription_permission,
    has_subscription_permission,
    has_subscription_plan_permission,
)
from .serializers import (
    ManualActivationSerializer,
    PauseSerializer,
    ReasonSerializer,
    ResumeSerializer,
    SubscriptionChangePlanSerializer,
    SubscriptionCreateSerializer,
    SubscriptionEstablishmentSerializer,
    SubscriptionEstablishmentWriteSerializer,
    SubscriptionEventSerializer,
    SubscriptionPlanAvailabilitySerializer,
    SubscriptionPlanPriceSerializer,
    SubscriptionPlanSerializer,
    SubscriptionRenewSerializer,
    SubscriptionSerializer,
)


def _service_result(callback, *args, **kwargs):
    try:
        return callback(*args, **kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail) from exc


def _date_parameter(params, name):
    value = params.get(name)
    if not value:
        return None
    parsed = parse_date(value)
    if parsed is None:
        raise ValidationError({name: "Utilisez une date au format AAAA-MM-JJ."})
    return parsed


def _organization_queryset_for(user, codename):
    if user.is_superuser:
        return Organization.objects.all()
    establishment_ids = establishments_with_subscription_permission(
        user,
        codename,
    ).values("organization_id")
    return Organization.objects.filter(
        Q(owner=user) | Q(pk__in=establishment_ids)
    ).distinct()


class SubscriptionPlanPermission(IsAuthenticated):
    permission_codes = {
        "list": "view_subscription_plan",
        "retrieve": "view_subscription_plan",
        "create": "manage_subscription_plans",
        "update": "manage_subscription_plans",
        "partial_update": "manage_subscription_plans",
        "destroy": "manage_subscription_plans",
        "prices": "manage_subscription_prices",
        "deactivate_price": "manage_subscription_prices",
        "availability": "manage_subscription_availability",
    }

    def has_object_permission(self, request, view, obj):
        codename = self.permission_codes.get(view.action, "view_subscription_plan")
        if view.action in {"prices", "availability"} and request.method == "GET":
            codename = "view_subscription_plan"
        return has_subscription_plan_permission(request.user, obj, codename)


class SubscriptionPlanViewSet(viewsets.ModelViewSet):
    serializer_class = SubscriptionPlanSerializer
    permission_classes = [SubscriptionPlanPermission]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return accessible_subscription_plans(self.request.user).select_related(
            "organization",
            "created_by",
        ).prefetch_related("availability")

    def get_serializer(self, *args, **kwargs):
        serializer = super().get_serializer(*args, **kwargs)
        if isinstance(serializer, SubscriptionPlanSerializer):
            user = self.request.user
            if self.action == "create":
                serializer.fields["organization"].queryset = (
                    _organization_queryset_for(user, "manage_subscription_plans")
                )
            elif self.action in {"update", "partial_update"}:
                serializer.fields["organization"].read_only = True
        return serializer

    def perform_create(self, serializer):
        organization = serializer.validated_data["organization"]
        if not has_organization_subscription_permission(
            self.request.user,
            organization,
            "manage_subscription_plans",
        ):
            raise PermissionDenied("Vous ne pouvez pas gérer les formules de cette organisation.")
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        if not has_subscription_plan_permission(
            self.request.user,
            serializer.instance,
            "manage_subscription_plans",
        ):
            raise PermissionDenied("Vous ne pouvez pas modifier cette formule.")
        serializer.save()

    def perform_destroy(self, instance):
        raise PermissionDenied(
            "La suppression définitive des formules est désactivée. Désactivez-la plutôt."
        )

    @action(detail=True, methods=["get", "post"], url_path="prices")
    def prices(self, request, pk=None):
        plan = self.get_object()
        if request.method == "GET":
            queryset = plan.prices.filter(
                establishment__in=establishments_with_subscription_permission(
                    request.user,
                    "view_subscription_plan",
                )
            ).select_related("establishment", "created_by")
            return Response(
                SubscriptionPlanPriceSerializer(queryset, many=True).data
            )

        serializer = SubscriptionPlanPriceSerializer(data=request.data)
        serializer.fields["establishment_id"].queryset = (
            establishments_with_subscription_permission(
                request.user,
                "manage_subscription_prices",
            ).filter(organization_id=plan.organization_id)
        )
        serializer.is_valid(raise_exception=True)
        establishment = serializer.validated_data["establishment"]
        if not has_establishment_subscription_permission(
            request.user,
            establishment,
            "manage_subscription_prices",
        ):
            raise PermissionDenied("Vous ne pouvez pas gérer les tarifs de cet établissement.")
        price = _service_result(
            services.create_plan_price,
            plan=plan,
            establishment=establishment,
            amount=serializer.validated_data["amount"],
            valid_from=serializer.validated_data["valid_from"],
            valid_until=serializer.validated_data.get("valid_until"),
            actor=request.user,
        )
        return Response(
            SubscriptionPlanPriceSerializer(price).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path=r"prices/(?P<price_id>[^/.]+)/deactivate",
    )
    def deactivate_price(self, request, pk=None, price_id=None):
        plan = self.get_object()
        if not has_subscription_plan_permission(
            request.user,
            plan,
            "manage_subscription_prices",
        ):
            raise PermissionDenied("Vous ne pouvez pas gérer les tarifs de cette formule.")
        price = get_object_or_404(
            plan.prices.filter(
                establishment__in=establishments_with_subscription_permission(
                    request.user,
                    "manage_subscription_prices",
                )
            ),
            pk=price_id,
        )
        result = _service_result(
            services.deactivate_plan_price,
            plan.pk,
            price.pk,
        )
        return Response(SubscriptionPlanPriceSerializer(result).data)

    @action(detail=True, methods=["get", "post"], url_path="availability")
    def availability(self, request, pk=None):
        plan = self.get_object()
        if request.method == "GET":
            queryset = plan.availability.filter(
                establishment__in=establishments_with_subscription_permission(
                    request.user,
                    "view_subscription_plan",
                )
            ).select_related("establishment")
            return Response(
                SubscriptionPlanAvailabilitySerializer(queryset, many=True).data
            )

        serializer = SubscriptionPlanAvailabilitySerializer(data=request.data)
        serializer.fields["establishment_id"].queryset = (
            establishments_with_subscription_permission(
                request.user,
                "manage_subscription_availability",
            ).filter(organization_id=plan.organization_id)
        )
        serializer.is_valid(raise_exception=True)
        establishment = serializer.validated_data["establishment"]
        if not has_establishment_subscription_permission(
            request.user,
            establishment,
            "manage_subscription_availability",
        ):
            raise PermissionDenied("Vous ne pouvez pas gérer cette disponibilité.")
        availability, _ = SubscriptionPlanAvailability.objects.update_or_create(
            plan=plan,
            establishment=establishment,
            defaults={"is_available": serializer.validated_data["is_available"]},
        )
        return Response(
            SubscriptionPlanAvailabilitySerializer(availability).data,
            status=status.HTTP_200_OK,
        )


class SubscriptionPermission(IsAuthenticated):
    permission_codes = {
        "list": "view_subscription",
        "retrieve": "view_subscription",
        "create": "add_subscription",
        "activate": "activate_subscription",
        "renew": "renew_subscription",
        "pause": "pause_subscription",
        "resume": "resume_subscription",
        "suspend": "suspend_subscription",
        "reactivate": "reactivate_subscription",
        "cancel": "cancel_subscription",
        "change_plan": "change_subscription_plan",
        "history": "view_subscription_history",
        "establishments": "manage_subscription_establishments",
        "expiring": "view_subscription",
        "expired": "view_subscription",
        "statistics": "view_subscription_statistics",
    }

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        codename = self.permission_codes.get(view.action, "view_subscription")
        if view.action in {"list", "create", "expiring", "expired", "statistics"}:
            if request.user.is_superuser:
                return True
            if Organization.objects.filter(owner=request.user).exists():
                return True
            return establishments_with_subscription_permission(
                request.user,
                codename,
            ).exists()
        return True

    def has_object_permission(self, request, view, obj):
        codename = self.permission_codes.get(view.action, "view_subscription")
        if view.action == "establishments" and request.method == "GET":
            codename = "view_subscription"
        return has_subscription_permission(request.user, obj, codename)


class SubscriptionViewSet(viewsets.ModelViewSet):
    serializer_class = SubscriptionSerializer
    permission_classes = [SubscriptionPermission]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        queryset = accessible_subscriptions(
            self.request.user,
            self.permission_codes_for_queryset(),
        ).select_related(
            "organization",
            "client",
            "plan",
            "establishment",
            "previous_subscription",
            "registered_by",
        ).prefetch_related(
            "establishment_access__establishment",
            "pauses",
        )
        params = self.request.query_params
        for field in ("status", "organization_id", "client_id", "plan_id", "establishment_id"):
            value = params.get(field)
            if value:
                if field == "status" and value not in Subscription.Status.values:
                    raise ValidationError({"status": "Statut de souscription invalide."})
                if field != "status":
                    try:
                        import uuid

                        uuid.UUID(value)
                    except (ValueError, TypeError, AttributeError) as exc:
                        raise ValidationError(
                            {field: "Identifiant UUID invalide."}
                        ) from exc
                queryset = queryset.filter(**{field: value})
        start_after = _date_parameter(params, "start_after")
        if start_after:
            queryset = queryset.filter(start_date__gte=start_after)
        start_before = _date_parameter(params, "start_before")
        if start_before:
            queryset = queryset.filter(start_date__lte=start_before)
        end_after = _date_parameter(params, "end_after")
        if end_after:
            queryset = queryset.filter(end_date__gte=end_after)
        end_before = _date_parameter(params, "end_before")
        if end_before:
            queryset = queryset.filter(end_date__lte=end_before)
        search = params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(number__icontains=search)
                | Q(client__first_name__icontains=search)
                | Q(client__last_name__icontains=search)
                | Q(plan_name_snapshot__icontains=search)
            )
        ordering = params.get("ordering")
        if ordering:
            allowed = {
                "subscribed_at",
                "-subscribed_at",
                "start_date",
                "-start_date",
                "end_date",
                "-end_date",
            }
            if ordering not in allowed:
                raise ValidationError({"ordering": "Critère de tri non autorisé."})
            queryset = queryset.order_by(ordering, "id")
        return queryset.distinct()

    def permission_codes_for_queryset(self):
        if self.action in {"expiring", "expired", "statistics"}:
            return "view_subscription_statistics" if self.action == "statistics" else "view_subscription"
        return "view_subscription"

    def get_serializer(self, *args, **kwargs):
        serializer = super().get_serializer(*args, **kwargs)
        if isinstance(serializer, (SubscriptionCreateSerializer, SubscriptionRenewSerializer)):
            if "client_id" in serializer.fields:
                serializer.fields["client_id"].queryset = accessible_clients(
                    self.request.user,
                    "add_client",
                ).filter(status=Client.Status.ACTIVE)
            serializer.fields["plan_id"].queryset = accessible_subscription_plans(
                self.request.user,
            ).filter(is_active=True)
            serializer.fields["establishment_id"].queryset = (
                establishments_with_subscription_permission(
                    self.request.user,
                    "add_subscription",
                ).filter(is_active=True)
            )
            if "authorized_establishment_ids" in serializer.fields:
                extra_establishments = establishments_with_subscription_permission(
                    self.request.user,
                    "manage_subscription_establishments",
                )
                serializer.fields[
                    "authorized_establishment_ids"
                ].child_relation.queryset = (
                    extra_establishments
                    | establishments_with_subscription_permission(
                        self.request.user,
                        "add_subscription",
                    )
                ).distinct()
        return serializer

    def get_serializer_class(self):
        if self.action == "create":
            return SubscriptionCreateSerializer
        if self.action == "renew":
            return SubscriptionRenewSerializer
        if self.action == "change_plan":
            return SubscriptionChangePlanSerializer
        if self.action in {"activate", "suspend", "reactivate", "cancel"}:
            return ManualActivationSerializer if self.action == "activate" else ReasonSerializer
        if self.action == "pause":
            return PauseSerializer
        if self.action == "resume":
            return ResumeSerializer
        if self.action == "establishments" and self.request.method == "POST":
            return SubscriptionEstablishmentWriteSerializer
        return SubscriptionSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        subscription = _service_result(
            services.create_subscription,
            client=data["client"],
            plan=data["plan"],
            establishment=data["establishment"],
            actor=request.user,
            start_date=data.get("start_date"),
            discount_amount=data["discount_amount"],
            discount_reason=data.get("discount_reason", ""),
            notes=data.get("notes", ""),
            authorized_establishments=data.get("authorized_establishments"),
        )
        output = SubscriptionSerializer(
            subscription,
            context=self.get_serializer_context(),
        )
        return Response(output.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        raise PermissionDenied(
            "Les champs d'une souscription sont protégés; utilisez les actions métier."
        )

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "Une souscription ne peut pas être supprimée. Annulez-la avec un motif."
        )

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        subscription = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = _service_result(
            services.activate_subscription,
            subscription.pk,
            request.user,
            reason=serializer.validated_data["reason"],
        )
        return Response(SubscriptionSerializer(result, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"])
    def renew(self, request, pk=None):
        previous = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = _service_result(
            services.renew_subscription,
            previous.pk,
            actor=request.user,
            plan=data["plan"],
            establishment=data["establishment"],
            start_date=data.get("start_date"),
            discount_amount=data["discount_amount"],
            discount_reason=data.get("discount_reason", ""),
            notes=data.get("notes", ""),
            authorized_establishments=data.get("authorized_establishments"),
        )
        return Response(
            SubscriptionSerializer(result, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        subscription = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pause = _service_result(
            services.pause_subscription,
            subscription.pk,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(
            {
                "pause": self._serialize_pause(pause),
                "subscription": self._serialize_subscription(subscription.pk),
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        subscription = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result, pause = _service_result(
            services.resume_subscription,
            subscription.pk,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(
            {
                "pause": self._serialize_pause(pause),
                "subscription": SubscriptionSerializer(
                    result,
                    context=self.get_serializer_context(),
                ).data,
            }
        )

    @action(detail=True, methods=["post"])
    def suspend(self, request, pk=None):
        return self._reason_action(request, "suspend_subscription")

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        return self._reason_action(request, "reactivate_subscription")

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._reason_action(request, "cancel_subscription")

    def _reason_action(self, request, service_name):
        subscription = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = _service_result(
            getattr(services, service_name),
            subscription.pk,
            actor=request.user,
            reason=serializer.validated_data["reason"],
        )
        return Response(
            SubscriptionSerializer(
                result,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=["post"], url_path="change-plan")
    def change_plan(self, request, pk=None):
        previous = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = _service_result(
            services.change_subscription_plan,
            previous.pk,
            actor=request.user,
            plan=data["plan"],
            establishment=data["establishment"],
            effective_date=data.get("effective_date"),
            reason=data["reason"],
            discount_amount=data["discount_amount"],
            discount_reason=data.get("discount_reason", ""),
            notes=data.get("notes", ""),
            authorized_establishments=data.get("authorized_establishments"),
        )
        return Response(
            SubscriptionSerializer(result, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        subscription = self.get_object()
        if not has_subscription_permission(
            request.user,
            subscription,
            "view_subscription_history",
        ):
            raise PermissionDenied("Vous ne pouvez pas consulter cet historique.")
        events = subscription.events.select_related("actor")
        return Response(SubscriptionEventSerializer(events, many=True).data)

    @action(
        detail=True,
        methods=["get", "post", "delete"],
        url_path="establishments",
    )
    def establishments(self, request, pk=None):
        subscription = self.get_object()
        if request.method == "GET":
            links = subscription.establishment_access.select_related("establishment")
            if not has_subscription_permission(
                request.user,
                subscription,
                "manage_subscription_establishments",
            ):
                links = links.filter(
                    is_active=True,
                    establishment__in=establishments_with_subscription_permission(
                        request.user,
                        "view_subscription",
                    ),
                )
            return Response(
                SubscriptionEstablishmentSerializer(links, many=True).data
            )

        if request.method == "DELETE":
            establishment_id = request.data.get("establishment_id")
            if not establishment_id:
                raise ValidationError({"establishment_id": "Ce champ est obligatoire."})
            establishment = get_object_or_404(
                Establishment.objects.filter(
                    organization_id=subscription.organization_id,
                ),
                pk=establishment_id,
            )
            link = _service_result(
                services.set_subscription_establishment_access,
                subscription.pk,
                establishment,
                actor=request.user,
                is_active=False,
            )
            return Response(SubscriptionEstablishmentSerializer(link).data)

        serializer = SubscriptionEstablishmentWriteSerializer(data=request.data)
        serializer.fields["establishment_id"].queryset = Establishment.objects.filter(
            organization_id=subscription.organization_id,
        )
        serializer.is_valid(raise_exception=True)
        link = _service_result(
            services.set_subscription_establishment_access,
            subscription.pk,
            serializer.validated_data["establishment_id"],
            actor=request.user,
            is_active=serializer.validated_data["is_active"],
        )
        return Response(
            SubscriptionEstablishmentSerializer(link).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["get"])
    def expiring(self, request):
        days_value = request.query_params.get("days", "7")
        try:
            days = int(days_value)
        except ValueError as exc:
            raise ValidationError({"days": "La période doit être un nombre de jours."}) from exc
        queryset = services.subscriptions_expiring(
            self.filter_queryset(self.get_queryset()),
            days=days,
        )
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(
                SubscriptionSerializer(
                    page,
                    many=True,
                    context=self.get_serializer_context(),
                ).data
            )
        return Response(
            SubscriptionSerializer(
                queryset,
                many=True,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=False, methods=["get"])
    def expired(self, request):
        queryset = services.expired_subscriptions(
            self.filter_queryset(self.get_queryset())
        )
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(
                SubscriptionSerializer(
                    page,
                    many=True,
                    context=self.get_serializer_context(),
                ).data
            )
        return Response(
            SubscriptionSerializer(
                queryset,
                many=True,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        start_date = _date_parameter(request.query_params, "from")
        end_date = _date_parameter(request.query_params, "to")
        if start_date:
            queryset = queryset.filter(subscribed_at__date__gte=start_date)
        if end_date:
            queryset = queryset.filter(subscribed_at__date__lte=end_date)
        if start_date and end_date and end_date < start_date:
            raise ValidationError({"to": "La date de fin précède la date de début."})

        counts = {
            row["status"]: row["total"]
            for row in queryset.values("status").annotate(total=Count("id"))
        }
        result = {
            "period": {
                "from": start_date.isoformat() if start_date else None,
                "to": end_date.isoformat() if end_date else None,
            },
            "counts": {
                status_code: counts.get(status_code, 0)
                for status_code, _label in Subscription.Status.choices
            },
            "renewals": queryset.filter(
                previous_subscription__isnull=False,
                events__event_type=SubscriptionEvent.Type.RENEWED,
            ).distinct().count(),
            "by_plan": list(
                queryset.values("plan_name_snapshot")
                .annotate(total=Count("id"))
                .order_by("plan_name_snapshot")
            ),
            "by_establishment": list(
                queryset.values(
                    "establishment_id",
                    "establishment__name",
                )
                .annotate(total=Count("id"))
                .order_by("establishment__name")
            ),
            "created_by_day": list(
                queryset.values("subscribed_at__date")
                .annotate(total=Count("id"))
                .order_by("subscribed_at__date")
            ),
            "expiring_soon": services.subscriptions_expiring(queryset, days=15).count(),
        }
        return Response(result)

    def _serialize_pause(self, pause):
        from .serializers import SubscriptionPauseSerializer

        return SubscriptionPauseSerializer(pause).data

    def _serialize_subscription(self, subscription_id):
        subscription = self.get_queryset().get(pk=subscription_id)
        return SubscriptionSerializer(
            subscription,
            context=self.get_serializer_context(),
        ).data


class ClientSubscriptionsView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SubscriptionSerializer

    def get(self, request, client_id):
        client = get_object_or_404(
            accessible_clients(request.user, "view_client"),
            pk=client_id,
        )
        if not has_client_permission(request.user, client, "view_client"):
            raise PermissionDenied("Vous ne pouvez pas consulter ce dossier client.")

        history = accessible_subscriptions(
            request.user,
            "view_subscription",
        ).filter(client=client).select_related(
            "organization",
            "client",
            "plan",
            "establishment",
            "previous_subscription",
            "registered_by",
        ).prefetch_related(
            "establishment_access__establishment",
            "pauses",
        )
        if not request.user.is_superuser and client.organization.owner_id != request.user.pk:
            has_subscription_access = client.establishment_links.filter(
                is_active=True,
                establishment__in=establishments_with_subscription_permission(
                    request.user,
                    "view_subscription",
                ),
            ).exists()
            if not has_subscription_access:
                raise PermissionDenied(
                    "Vous ne pouvez pas consulter les abonnements de ce client."
                )

        establishment_ids = history.order_by().values_list(
            "establishment_id",
            flat=True,
        ).distinct()
        establishments = Establishment.objects.filter(
            pk__in=establishment_ids,
        ).select_related("settings")
        today_by_establishment = {
            establishment.pk: establishment_today(establishment)
            for establishment in establishments
        }
        current_query = Q(pk__in=[])
        upcoming_query = Q(pk__in=[])
        for establishment_id, today in today_by_establishment.items():
            current_query |= Q(
                establishment_id=establishment_id,
                status__in=(
                    Subscription.Status.ACTIVE,
                    Subscription.Status.PAUSED,
                    Subscription.Status.SUSPENDED,
                ),
                start_date__lte=today,
                end_date__gte=today,
            )
            upcoming_query |= Q(
                establishment_id=establishment_id,
                status=Subscription.Status.SCHEDULED,
                start_date__gt=today,
            )
        current_subscription = history.filter(current_query).order_by(
            "-start_date",
            "-subscribed_at",
        ).first()
        upcoming_subscription = history.filter(upcoming_query).order_by(
            "start_date",
            "subscribed_at",
        ).first()

        page = self.paginate_queryset(history)
        history_data = SubscriptionSerializer(
            page if page is not None else history,
            many=True,
            context=self.get_serializer_context(),
        ).data
        if page is None:
            history_data = {
                "count": len(history_data),
                "next": None,
                "previous": None,
                "results": history_data,
            }
        else:
            history_data = self.get_paginated_response(history_data).data

        return Response(
            {
                "current_subscription": (
                    SubscriptionSerializer(
                        current_subscription,
                        context=self.get_serializer_context(),
                    ).data
                    if current_subscription
                    else None
                ),
                "upcoming_subscription": (
                    SubscriptionSerializer(
                        upcoming_subscription,
                        context=self.get_serializer_context(),
                    ).data
                    if upcoming_subscription
                    else None
                ),
                "history": history_data,
            }
        )
