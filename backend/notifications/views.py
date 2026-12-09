from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import *
from .permissions import notification_organizations
from .serializers import *
from .services import create_internal_notification, process_notification_delivery
from establishments.models import EstablishmentMembership


class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).select_related("organization")

    def create(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            manageable_orgs = notification_organizations(request.user, "manage_notifications")
            if not manageable_orgs.exists():
                raise PermissionDenied()
            organization = manageable_orgs.filter(pk=request.data.get("organization")).first()
            if not organization:
                raise NotFound()
        else:
            organization = get_object_or_404(notification_organizations(request.user, "manage_notifications"), pk=request.data.get("organization"))
        recipient = get_object_or_404(request.user.__class__.objects.filter(is_active=True), pk=request.data.get("recipient"))
        recipient_in_organization = (
            recipient.pk == organization.owner_id
            or EstablishmentMembership.objects.filter(
                user=recipient,
                is_active=True,
                establishment__organization=organization,
            ).exists()
        )
        if not recipient_in_organization:
            raise NotFound()
        notification = create_internal_notification(
            organization=organization,
            recipient=recipient,
            title=request.data.get("title", ""),
            message=request.data.get("message", ""),
            category=request.data.get("category", "OTHER"),
            link=request.data.get("link", ""),
            object_type=request.data.get("object_type", ""),
            object_id=request.data.get("object_id"),
            deduplication_key=request.data.get("deduplication_key", ""),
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
        return NotificationPreference.objects.filter(user=self.request.user)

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


class MessageTemplateViewSet(viewsets.ModelViewSet):
    serializer_class = MessageTemplateSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return MessageTemplate.objects.filter(
            organization__in=notification_organizations(self.request.user)
        ).order_by("channel", "code", "id")

    def perform_create(self, serializer):
        organization = notification_organizations(self.request.user, "manage_notifications").first()
        if not organization:
            raise PermissionDenied()
        serializer.save(organization=organization)

    def perform_update(self, serializer):
        template = serializer.instance
        if not notification_organizations(self.request.user, "manage_notifications").filter(pk=template.organization_id).exists():
            raise PermissionDenied()
        serializer.save(organization=template.organization)

    def perform_destroy(self, instance):
        if not notification_organizations(self.request.user, "manage_notifications").filter(pk=instance.organization_id).exists():
            raise PermissionDenied()
        instance.delete()


class NotificationDeliveryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationDeliverySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return NotificationDelivery.objects.filter(organization__in=notification_organizations(self.request.user))

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        with transaction.atomic():
            delivery = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
            if not notification_organizations(request.user, "manage_notifications").filter(pk=delivery.organization_id).exists():
                raise PermissionDenied()
            if delivery.status != NotificationDelivery.Status.FAILED:
                raise ValidationError({"status": "Seules les livraisons en échec peuvent être relancées."})
            if delivery.attempts >= delivery.max_attempts:
                raise ValidationError({"attempts": "Le nombre maximal de tentatives est atteint."})
            delivery.next_attempt_at = timezone.now()
            delivery.status = NotificationDelivery.Status.PENDING
            delivery.save(update_fields=["next_attempt_at", "status", "updated_at"])
        delivery = process_notification_delivery(delivery.pk)
        return Response(NotificationDeliverySerializer(delivery).data)
