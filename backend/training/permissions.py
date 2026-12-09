from django.db.models import Q

from accounts.permissions import has_establishment_permission
from clients.models import Client
from establishments.models import Establishment, EstablishmentMembership

from .models import CoachMemberLink, CoachProfile


def establishments_with_training_permission(user, codename):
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
            memberships__role__permissions__content_type__app_label="training",
        )
    ).distinct()


def has_training_permission(user, establishment, codename):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or establishment.organization.owner_id == user.pk:
        return True
    return has_establishment_permission(user, establishment, codename)


def is_member_account(user, client):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and client.user_id == user.pk
    )


def member_is_assigned_to_coach(client, establishment, user):
    return CoachMemberLink.objects.filter(
        client=client,
        establishment=establishment,
        coach__user=user,
        coach__is_active=True,
        is_active=True,
    ).exists()


def is_coach_at_establishment(user, establishment):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return EstablishmentMembership.objects.filter(
        user=user,
        establishment=establishment,
        is_active=True,
        role__name__iexact="coach",
    ).exists()


def validate_actor_coach(actor, establishment, coach):
    if is_coach_at_establishment(actor, establishment) and coach.user_id != actor.pk:
        return False
    return True


def can_access_member(user, client, establishment, codename, *, allow_self=False):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if client.organization_id != establishment.organization_id:
        return False
    if allow_self and is_member_account(user, client):
        return True
    if not has_training_permission(user, establishment, codename):
        return False
    if user.is_superuser or establishment.organization.owner_id == user.pk:
        return True
    if not client.establishment_links.filter(
        establishment=establishment,
        is_active=True,
    ).exists():
        return False
    if member_is_assigned_to_coach(client, establishment, user):
        return True
    return EstablishmentMembership.objects.filter(
        user=user,
        establishment=establishment,
        is_active=True,
        role__permissions__codename=codename,
        role__permissions__content_type__app_label="training",
    ).exclude(role__name__iexact="coach").exists()


def accessible_clients(user, codename, *, allow_self=True):
    queryset = Client.objects.all()
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return queryset
    permitted = establishments_with_training_permission(user, codename)
    scoped = queryset.filter(
        Q(organization__owner=user)
        | Q(
            establishment_links__establishment__in=permitted,
            establishment_links__is_active=True,
        )
    )
    if allow_self:
        scoped |= queryset.filter(user=user)
    coach_ids = CoachProfile.objects.filter(
        user=user,
        is_active=True,
        member_links__is_active=True,
    ).values_list("member_links__client_id", flat=True)
    return (scoped | queryset.filter(pk__in=coach_ids)).distinct()


def coach_profiles_visible_to(user, codename):
    queryset = CoachProfile.objects.filter(is_active=True)
    if not user or not user.is_authenticated or not user.is_active:
        return queryset.none()
    if user.is_superuser:
        return CoachProfile.objects.all()
    establishment_ids = establishments_with_training_permission(
        user,
        codename,
    ).values_list("pk", flat=True)
    if EstablishmentMembership.objects.filter(
        user=user,
        is_active=True,
        role__name__iexact="coach",
    ).exists():
        return CoachProfile.objects.filter(user=user, is_active=True).distinct()
    return CoachProfile.objects.filter(
        Q(organization__owner=user)
        | Q(establishment_links__establishment_id__in=establishment_ids)
        | Q(user=user)
    ).distinct()
