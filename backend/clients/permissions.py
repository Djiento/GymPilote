from django.db.models import Q

from establishments.models import Establishment, EstablishmentMembership

from .models import Client


def establishments_with_client_permission(user, codename=None):
    queryset = Establishment.objects.all()
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return queryset

    owned = Q(organization__owner=user)
    if codename is None:
        staff_access = Q(
            memberships__user=user,
            memberships__is_active=True,
        )
    else:
        staff_access = Q(
            memberships__user=user,
            memberships__is_active=True,
            memberships__role__permissions__codename=codename,
            memberships__role__permissions__content_type__app_label="clients",
        )
    return queryset.filter(owned | staff_access).distinct()


def has_establishment_client_permission(user, establishment, codename):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or establishment.organization.owner_id == user.pk:
        return True
    return EstablishmentMembership.objects.filter(
        user=user,
        establishment=establishment,
        is_active=True,
        role__permissions__codename=codename,
        role__permissions__content_type__app_label="clients",
    ).exists()


def accessible_clients(user, codename="view_client"):
    queryset = Client.objects.all()
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return queryset

    permitted_establishments = establishments_with_client_permission(
        user,
        codename,
    )
    return queryset.filter(
        Q(organization__owner=user)
        | Q(
            establishment_links__establishment__in=permitted_establishments,
            establishment_links__is_active=True,
        )
    ).distinct()


def has_client_permission(user, client, codename):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or client.organization.owner_id == user.pk:
        return True
    return client.establishment_links.filter(
        is_active=True,
        establishment__in=establishments_with_client_permission(user, codename),
    ).exists()


def can_view_sensitive_client_data(user, client=None, establishment_ids=None):
    if client is not None:
        return has_client_permission(
            user,
            client,
            "view_sensitive_client_data",
        )
    if user and user.is_authenticated and user.is_active:
        if user.is_superuser:
            return True
        if establishment_ids:
            return any(
                has_establishment_client_permission(
                    user,
                    establishment,
                    "view_sensitive_client_data",
                )
                for establishment in establishment_ids
            )
    return False
