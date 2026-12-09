
from rest_framework.permissions import BasePermission

from accounts.permissions import has_establishment_permission


class EstablishmentAccessPermission(BasePermission):
    message = "Vous n'avez pas accès à cet établissement."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        establishment = getattr(obj, "establishment", obj)
        permission = view.get_establishment_permission()
        return has_establishment_permission(
            request.user,
            establishment,
            permission,
        )


class IsEstablishmentOwner(EstablishmentAccessPermission):
    message = "Vous n'avez pas accès à cet établissement."

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False
        establishment = getattr(obj, "establishment", obj)
        return establishment.organization.owner_id == request.user.pk
