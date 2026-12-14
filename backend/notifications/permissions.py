from django.db.models import Q
from organizations.models import Organization
from establishments.models import Establishment
from accounts.permissions import has_establishment_permission


def notification_establishments(user, codename="view_notifications"):
    if not user or not user.is_authenticated or not user.is_active:
        return Establishment.objects.none()
    if user.is_superuser:
        return Establishment.objects.all()
    return Establishment.objects.filter(
        Q(organization__owner=user)
        | Q(
            memberships__user=user,
            memberships__is_active=True,
            memberships__role__permissions__codename=codename,
            memberships__role__permissions__content_type__app_label="notifications",
        )
    ).distinct()


def notification_organizations(user, codename="view_notifications"):
    if not user or not user.is_authenticated or not user.is_active:
        return Organization.objects.none()
    if user.is_superuser:
        return Organization.objects.all()
    return Organization.objects.filter(
        Q(owner=user)
        | Q(
            establishments__memberships__user=user,
            establishments__memberships__is_active=True,
            establishments__memberships__role__permissions__codename=codename,
            establishments__memberships__role__permissions__content_type__app_label="notifications",
        )
    ).distinct()
