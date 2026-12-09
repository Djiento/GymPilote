from django.db.models import Q

from .roles import ROLE_RANKS, role_code_for_group


def has_establishment_permission(user, establishment, codename=None):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or establishment.organization.owner_id == user.pk:
        return True

    from establishments.models import EstablishmentMembership

    memberships = EstablishmentMembership.objects.filter(
        user=user,
        establishment=establishment,
        is_active=True,
    )
    if codename is None:
        return memberships.exists()

    return memberships.filter(
        role__permissions__codename=codename,
        role__permissions__content_type__app_label__in=(
            "organizations",
            "establishments",
            "finance",
            "attendance",
            "training",
            "inventory",
            "sales",
            "notifications",
        ),
    ).exists()


def manageable_establishments(user):
    from establishments.models import Establishment

    if not user or not user.is_authenticated or not user.is_active:
        return Establishment.objects.none()
    if user.is_superuser:
        return Establishment.objects.all()

    return Establishment.objects.filter(
        Q(organization__owner=user)
        | Q(
            memberships__user=user,
            memberships__is_active=True,
            memberships__role__permissions__codename="manage_staff",
            memberships__role__permissions__content_type__app_label=(
                "establishments"
            ),
        )
    ).distinct()


def can_manage_user_account(actor, target):
    if not actor or not actor.is_authenticated or not actor.is_active:
        return False
    if actor.is_superuser:
        return True
    if target.organizations.exists():
        return False

    memberships = list(
        target.establishment_memberships.filter(is_active=True).select_related(
            "role", "establishment", "establishment__organization"
        )
    )
    if not memberships:
        return False
    return all(
        can_manage_membership(actor, membership.establishment, membership)
        for membership in memberships
    )


def can_assign_role(actor, establishment, role_code):
    role_code = role_code.upper()
    if role_code not in ROLE_RANKS or role_code == "OWNER":
        return False
    if establishment.organization.owner_id == actor.pk or actor.is_superuser:
        return True

    from establishments.models import EstablishmentMembership

    current_membership = (
        EstablishmentMembership.objects.filter(
            user=actor,
            establishment=establishment,
            is_active=True,
            role__permissions__codename="manage_staff",
            role__permissions__content_type__app_label="establishments",
        )
        .select_related("role")
        .first()
    )
    if current_membership is None:
        return False

    actor_role = role_code_for_group(current_membership.role.name)
    if actor_role is None:
        return False
    if actor_role == "OWNER":
        return establishment.organization.owner_id == actor.pk
    return ROLE_RANKS[role_code] > ROLE_RANKS[actor_role]


def can_manage_membership(actor, establishment, membership):
    if not actor or not actor.is_authenticated or not actor.is_active:
        return False
    if actor.is_superuser or establishment.organization.owner_id == actor.pk:
        return True

    from establishments.models import EstablishmentMembership

    actor_membership = (
        EstablishmentMembership.objects.filter(
            user=actor,
            establishment=establishment,
            is_active=True,
            role__permissions__codename="manage_staff",
            role__permissions__content_type__app_label="establishments",
        )
        .select_related("role")
        .first()
    )
    if actor_membership is None:
        return False

    actor_role = role_code_for_group(actor_membership.role.name)
    target_role = role_code_for_group(membership.role.name)
    if actor_role is None or target_role is None:
        return False
    if actor_role == "OWNER":
        return establishment.organization.owner_id == actor.pk
    return ROLE_RANKS[target_role] > ROLE_RANKS[actor_role]
