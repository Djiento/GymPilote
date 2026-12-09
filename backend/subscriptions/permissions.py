from django.db.models import Q

from clients.permissions import accessible_clients, has_client_permission
from establishments.models import Establishment, EstablishmentMembership

from .models import Subscription, SubscriptionPlan


def establishments_with_subscription_permission(user, codename=None):
    queryset = Establishment.objects.all()
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return queryset

    owned = Q(organization__owner=user)
    staff_scope = Q(
        memberships__user=user,
        memberships__is_active=True,
    )
    if codename:
        staff_scope &= Q(
            memberships__role__permissions__codename=codename,
            memberships__role__permissions__content_type__app_label="subscriptions",
        )
    return queryset.filter(owned | staff_scope).distinct()


def has_establishment_subscription_permission(user, establishment, codename):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or establishment.organization.owner_id == user.pk:
        return True
    return EstablishmentMembership.objects.filter(
        user=user,
        establishment=establishment,
        is_active=True,
        role__permissions__codename=codename,
        role__permissions__content_type__app_label="subscriptions",
    ).exists()


def has_organization_subscription_permission(user, organization, codename):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or organization.owner_id == user.pk:
        return True
    return establishments_with_subscription_permission(
        user,
        codename,
    ).filter(organization=organization).exists()


def accessible_subscription_plans(user):
    queryset = SubscriptionPlan.objects.all()
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return queryset
    visible_establishments = establishments_with_subscription_permission(
        user,
        "view_subscription_plan",
    )
    managed_establishments = establishments_with_subscription_permission(
        user,
        "manage_subscription_plans",
    )
    return queryset.filter(
        Q(organization__owner=user)
        | Q(availability__establishment__in=visible_establishments)
        | Q(organization__establishments__in=managed_establishments)
    ).distinct()


def has_subscription_plan_permission(user, plan, codename):
    return has_organization_subscription_permission(
        user,
        plan.organization,
        codename,
    )


def accessible_subscriptions(user, codename="view_subscription"):
    queryset = Subscription.objects.all()
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return queryset
    visible_establishments = establishments_with_subscription_permission(
        user,
        codename,
    )
    return queryset.filter(
        Q(organization__owner=user)
        | (
            Q(
                establishment_access__establishment__in=visible_establishments,
                establishment_access__is_active=True,
            )
            & Q(client__in=accessible_clients(user, "view_client"))
        )
    ).distinct()


def has_subscription_permission(user, subscription, codename):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or subscription.organization.owner_id == user.pk:
        return True
    allowed_establishments = establishments_with_subscription_permission(
        user,
        codename,
    )
    return has_client_permission(user, subscription.client, "view_client") and (
        subscription.establishment_access.filter(
            is_active=True,
            establishment__in=allowed_establishments,
        ).exists()
    )
