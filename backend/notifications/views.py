from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import *
from .permissions import notification_organizations
from .serializers import *
from .communications import (
    CHANNEL_ADAPTERS,
    CommunicationProviderError,
    provider_settings,
    record_provider_test,
    save_provider_configuration,
)
from .services import (
    create_internal_notification,
    process_notification_delivery,
    quarantine_delivery_locked,
)
from .automation import delivery_quarantine_reason, preview_template
from .models import (
    ClientNotificationPreference,
    EstablishmentNotificationSettings,
    NotificationAutomationRule,
    NotificationEventType,
)
from .permissions import notification_establishments
from clients.models import Client


class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).select_related("organization")

    def create(self, request, *args, **kwargs):
        serializer = InternalNotificationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        establishment = notification_establishments(
            request.user,
            "manage_notifications",
        ).filter(pk=values["establishment_id"]).select_related("organization").first()
        if not establishment:
            raise NotFound()
        organization = establishment.organization
        recipient = get_object_or_404(
            request.user.__class__.objects.filter(is_active=True).filter(
                Q(pk=organization.owner_id)
                | Q(
                    establishment_memberships__establishment=establishment,
                    establishment_memberships__is_active=True,
                )
            ),
            pk=values["recipient"],
        )
        notification = create_internal_notification(
            organization=organization,
            recipient=recipient,
            title=values["title"],
            message=values["message"],
            category=values["category"],
            link=values.get("link", ""),
            object_type=values.get("object_type", ""),
            object_id=values.get("object_id"),
            deduplication_key=values.get("deduplication_key", ""),
        )
        return Response(NotificationSerializer(notification).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notification = get_object_or_404(self.get_queryset(), pk=pk)
        if not notification.is_read:
            notification.is_read = True
            notification.read_at = timezone.now()
            notification.save(update_fields=["is_read", "read_at"])
        return Response(NotificationSerializer(notification).data)

    @action(detail=False, methods=["post"], url_path="mark-many-read")
    def mark_many_read(self, request):
        ids = request.data.get("ids", [])
        updated = self.get_queryset().filter(pk__in=ids, is_read=False).update(is_read=True, read_at=timezone.now())
        return Response({"updated": updated})


class NotificationPreferenceViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationPreferenceSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return NotificationPreference.objects.filter(user=self.request.user).order_by("channel", "id")

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ExternalProviderViewSet(viewsets.ModelViewSet):
    serializer_class = ExternalProviderSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ExternalProvider.objects.filter(
            organization__in=notification_organizations(self.request.user)
        ).order_by("name", "id")

    def perform_create(self, serializer):
        organization = notification_organizations(self.request.user, "manage_notifications").first()
        if not organization:
            raise PermissionDenied()
        serializer.save(organization=organization)

    def perform_update(self, serializer):
        provider = serializer.instance
        if not notification_organizations(self.request.user, "manage_notifications").filter(pk=provider.organization_id).exists():
            raise PermissionDenied()
        serializer.save(organization=provider.organization)

    def perform_destroy(self, instance):
        if not notification_organizations(self.request.user, "manage_notifications").filter(pk=instance.organization_id).exists():
            raise PermissionDenied()
        instance.delete()


class CommunicationSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def _provider_response(self, user, organization, channel):
        response = provider_settings(organization, channel)
        response["can_manage"] = notification_organizations(
            user,
            "manage_notifications",
        ).filter(pk=organization.pk).exists()
        return response

    def get(self, request):
        organizations = notification_organizations(request.user, "view_notifications")
        results = [
            self._provider_response(request.user, organization, channel)
            for organization in organizations.order_by("name", "id")
            for channel in ExternalProvider.Channel.values
        ]
        return Response({"results": results})

    def patch(self, request):
        serializer = CommunicationConfigurationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        organization = notification_organizations(
            request.user,
            "manage_notifications",
        ).filter(pk=values["organization_id"]).first()
        if not organization:
            raise NotFound()
        try:
            save_provider_configuration(
                organization=organization,
                channel=values["channel"],
                configuration=values["configuration"],
                is_active=values.get("is_active"),
                secret=values.get("secret"),
                clear_secret=values["clear_secret"],
            )
        except ValueError as error:
            raise ValidationError({"configuration": str(error)}) from error
        except CommunicationProviderError as error:
            raise ValidationError({"secret": str(error)}) from error
        return Response(self._provider_response(request.user, organization, values["channel"]))


class CommunicationTestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CommunicationTestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        organization = notification_organizations(
            request.user,
            "manage_notifications",
        ).filter(pk=values["organization_id"]).first()
        if not organization:
            raise NotFound()
        provider = ExternalProvider.objects.filter(
            organization=organization,
            channel=values["channel"],
            adapter=CHANNEL_ADAPTERS[values["channel"]],
        ).order_by("created_at", "id").first()
        if not provider:
            raise NotFound("Enregistrez d'abord la configuration de ce canal.")
        provider = record_provider_test(
            provider,
            destination=values["destination"],
            message=values.get("message", ""),
            subject=values.get("subject", ""),
            template_name=values.get("template_name", ""),
            language=values["language"],
            components=values["components"],
        )
        response = provider_settings(organization, values["channel"])
        response["can_manage"] = True
        return Response(response)


class MessageTemplateViewSet(viewsets.ModelViewSet):
    serializer_class = MessageTemplateSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = MessageTemplate.objects.filter(
            organization__in=notification_organizations(self.request.user)
        ).order_by("channel", "code", "id")
        organization_id = self.request.query_params.get("organization_id")
        if organization_id:
            queryset = queryset.filter(organization_id=organization_id)
        return queryset

    def perform_create(self, serializer):
        organization_id = serializer.validated_data.pop("organization_id", None)
        organizations = notification_organizations(self.request.user, "manage_notifications")
        organization = organizations.filter(pk=organization_id).first() if organization_id else organizations.first()
        if not organization:
            raise PermissionDenied()
        serializer.save(organization=organization)

    def perform_update(self, serializer):
        template = serializer.instance
        if not notification_organizations(self.request.user, "manage_notifications").filter(pk=template.organization_id).exists():
            raise PermissionDenied()
        organization_id = serializer.validated_data.pop("organization_id", None)
        if organization_id and str(organization_id) != str(template.organization_id):
            raise ValidationError({"organization_id": "Un modèle ne peut pas changer d'organisation."})
        serializer.save(organization=template.organization)

    def perform_destroy(self, instance):
        if not notification_organizations(self.request.user, "manage_notifications").filter(pk=instance.organization_id).exists():
            raise PermissionDenied()
        instance.delete()

    @action(detail=False, methods=["post"], url_path="preview")
    def preview(self, request):
        serializer = MessageTemplatePreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        if not notification_organizations(request.user, "manage_notifications").filter(
            pk=values["organization_id"]
        ).exists():
            raise NotFound()
        try:
            result = preview_template(
                **{key: value for key, value in values.items() if key != "organization_id"}
            )
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "message_dict") else error.messages) from error
        return Response(result)


class EstablishmentNotificationSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        establishments = notification_establishments(request.user).select_related(
            "organization",
            "notification_settings",
        ).order_by("organization__name", "name", "id")
        manageable_ids = set(
            notification_establishments(request.user, "manage_notifications").values_list("pk", flat=True)
        )
        results = []
        for establishment in establishments:
            settings_record = getattr(establishment, "notification_settings", None)
            results.append({
                "establishment_id": str(establishment.pk),
                "establishment_name": establishment.name,
                "organization_id": str(establishment.organization_id),
                "organization_name": establishment.organization.name,
                "is_enabled": settings_record.is_enabled if settings_record else False,
                "default_language": settings_record.default_language if settings_record else "fr",
                "can_manage": establishment.pk in manageable_ids,
            })
        return Response({"results": results})

    def patch(self, request):
        serializer = EstablishmentNotificationSettingsInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        establishment = notification_establishments(
            request.user,
            "manage_notifications",
        ).filter(pk=values["establishment_id"]).first()
        if not establishment:
            raise NotFound()
        settings_record, _ = EstablishmentNotificationSettings.objects.get_or_create(
            establishment=establishment,
        )
        for field in ("is_enabled", "default_language"):
            if field in values:
                setattr(settings_record, field, values[field])
        settings_record.save(update_fields=["is_enabled", "default_language", "updated_at"])
        return Response({
            "establishment_id": str(establishment.pk),
            "establishment_name": establishment.name,
            "organization_id": str(establishment.organization_id),
            "organization_name": establishment.organization.name,
            "is_enabled": settings_record.is_enabled,
            "default_language": settings_record.default_language,
            "can_manage": True,
        })


class NotificationAutomationRuleViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationAutomationRuleSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = NotificationAutomationRule.objects.filter(
            establishment__in=notification_establishments(self.request.user)
        ).select_related("establishment", "template").order_by(
            "establishment__name", "event_type", "channel", "lead_days", "lead_minutes"
        )
        establishment_id = self.request.query_params.get("establishment_id")
        if establishment_id:
            queryset = queryset.filter(establishment_id=establishment_id)
        return queryset

    def perform_create(self, serializer):
        establishment_id = serializer.validated_data.pop("establishment_id", None)
        establishment = notification_establishments(
            self.request.user,
            "manage_notifications",
        ).filter(pk=establishment_id).first() if establishment_id else None
        if not establishment:
            raise NotFound()
        template = serializer.validated_data["template"]
        if template.organization_id != establishment.organization_id:
            raise ValidationError({"template": "Le modèle doit appartenir à l'organisation de l'établissement."})
        serializer.save(establishment=establishment)

    def perform_update(self, serializer):
        rule = serializer.instance
        if not notification_establishments(
            self.request.user,
            "manage_notifications",
        ).filter(pk=rule.establishment_id).exists():
            raise NotFound()
        establishment_id = serializer.validated_data.pop("establishment_id", None)
        if establishment_id and str(establishment_id) != str(rule.establishment_id):
            raise ValidationError({"establishment_id": "Une règle ne peut pas changer d'établissement."})
        template = serializer.validated_data.get("template", rule.template)
        if template.organization_id != rule.establishment.organization_id:
            raise ValidationError({"template": "Le modèle doit appartenir à l'organisation de l'établissement."})
        serializer.save(establishment=rule.establishment)

    def perform_destroy(self, instance):
        if not notification_establishments(
            self.request.user,
            "manage_notifications",
        ).filter(pk=instance.establishment_id).exists():
            raise NotFound()
        instance.delete()


class ClientNotificationPreferenceView(APIView):
    permission_classes = [IsAuthenticated]

    def _client(self, user):
        client = Client.objects.filter(user=user).first()
        if not client:
            raise NotFound()
        return client

    def get(self, request):
        client = self._client(request.user)
        preference = ClientNotificationPreference.objects.filter(client=client).first()
        if preference is None:
            preference = ClientNotificationPreference(client=client)
        return Response(ClientNotificationPreferenceSerializer(preference).data)

    def patch(self, request):
        client = self._client(request.user)
        serializer = ClientNotificationPreferenceSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        preference, _ = ClientNotificationPreference.objects.get_or_create(client=client)
        values = serializer.validated_data
        becoming_promotional = (
            values.get("promotional_enabled", preference.promotional_enabled)
            and not preference.promotional_enabled
        )
        for field, value in values.items():
            setattr(preference, field, value)
        if not preference.promotional_enabled:
            preference.promotional_consent_at = None
        elif becoming_promotional or preference.promotional_consent_at is None:
            preference.promotional_consent_at = timezone.now()
        preference.save()
        return Response(ClientNotificationPreferenceSerializer(preference).data)


class NotificationDeliveryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationDeliverySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        sites = notification_establishments(self.request.user)
        legacy_organizations = notification_organizations(self.request.user).filter(
            owner=self.request.user
        )
        if self.request.user.is_superuser:
            legacy_organizations = notification_organizations(self.request.user)
        queryset = NotificationDelivery.objects.filter(
            Q(
                establishment__in=sites,
                establishment__organization_id=F("organization_id"),
            )
            | Q(establishment__isnull=True, organization__in=legacy_organizations)
        ).select_related("establishment", "client", "template", "provider")
        establishment_id = self.request.query_params.get("establishment_id")
        if establishment_id:
            establishment = sites.filter(pk=establishment_id).first()
            if not establishment:
                return queryset.none()
            queryset = queryset.filter(
                Q(
                    establishment=establishment,
                    organization_id=establishment.organization_id,
                )
                | Q(
                    establishment__isnull=True,
                    organization_id=establishment.organization_id,
                    organization__in=legacy_organizations,
                )
            )
        return queryset

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        with transaction.atomic():
            delivery = get_object_or_404(
                self.get_queryset().select_for_update(of=("self",)),
                pk=pk,
            )
            can_manage = (
                notification_establishments(request.user, "manage_notifications").filter(
                    pk=delivery.establishment_id,
                    organization_id=delivery.organization_id,
                ).exists()
                if delivery.establishment_id
                else (
                    request.user.is_superuser
                    or (
                        delivery.organization.owner_id
                        and delivery.organization.owner_id == request.user.pk
                    )
                )
            )
            if not can_manage:
                raise PermissionDenied()
            if delivery.status != NotificationDelivery.Status.FAILED:
                raise ValidationError({"status": "Seules les livraisons en échec peuvent être relancées."})
            if delivery.quarantined_at:
                raise ValidationError(
                    {"quarantine_reason": delivery.quarantine_reason or "Livraison mise en quarantaine."}
                )
            quarantine_reason = delivery_quarantine_reason(delivery)
            if quarantine_reason:
                quarantine_delivery_locked(delivery, quarantine_reason)
                return Response(NotificationDeliverySerializer(delivery).data)
            if delivery.attempts >= delivery.max_attempts:
                raise ValidationError({"attempts": "Le nombre maximal de tentatives est atteint."})
            delivery.next_attempt_at = timezone.now()
            delivery.status = NotificationDelivery.Status.PENDING
            delivery.save(update_fields=["next_attempt_at", "status", "updated_at"])
        delivery = process_notification_delivery(delivery.pk)
        return Response(NotificationDeliverySerializer(delivery).data)
