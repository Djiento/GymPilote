from django.conf import settings
from rest_framework.permissions import BasePermission


class ApiDocumentationPermission(BasePermission):
    """Allow authenticated developers; require staff in production."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        return settings.DEBUG or user.is_staff
