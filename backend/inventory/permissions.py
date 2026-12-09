from django.db.models import Q
from establishments.models import Establishment
from accounts.permissions import has_establishment_permission


def inventory_establishments(user, codename="view_inventory"):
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
            memberships__role__permissions__content_type__app_label="inventory",
        )
    ).distinct()


def can_manage_inventory(user, establishment, codename="manage_inventory"):
    return has_establishment_permission(user, establishment, codename)
