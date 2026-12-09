from django.db.models import Q

from establishments.models import Establishment

from accounts.permissions import has_establishment_permission


def establishments_with_finance_permission(user, codename):
    queryset = Establishment.objects.all()
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return queryset
    return queryset.filter(
        Q(organization__owner=user)
        | Q(
            memberships__user=user,
            memberships__is_active=True,
            memberships__role__permissions__codename=codename,
            memberships__role__permissions__content_type__app_label="finance",
        )
    ).distinct()


def can_access_finance_establishment(user, establishment, codename):
    return has_establishment_permission(user, establishment, codename)
