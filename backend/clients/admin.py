from django.contrib import admin
from django.db.models import Q

from organizations.models import Organization

from .models import Client, ClientEstablishment, EmergencyContact
from .permissions import (
    accessible_clients,
    establishments_with_client_permission,
)


class ClientEstablishmentInline(admin.TabularInline):
    model = ClientEstablishment
    extra = 0
    readonly_fields = ("created_at", "updated_at")

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_client_establishments"
        )

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_client_establishments"
        )

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_client_establishments"
        )

    def has_delete_permission(self, request, obj=None):
        return False


class EmergencyContactInline(admin.TabularInline):
    model = EmergencyContact
    extra = 0
    readonly_fields = ("created_at", "updated_at")

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "first_name",
        "last_name",
        "phone",
        "organization",
        "status",
        "created_at",
    )
    list_filter = ("status", "organization", "created_at")
    search_fields = (
        "code",
        "first_name",
        "last_name",
        "phone",
        "email",
    )
    readonly_fields = ("code", "created_by", "created_at", "updated_at")
    inlines = [ClientEstablishmentInline, EmergencyContactInline]
    date_hierarchy = "created_at"

    def get_queryset(self, request):
        return accessible_clients(request.user, "view_client").select_related(
            "organization",
            "created_by",
        )

    def get_fields(self, request, obj=None):
        fields = [
            "organization",
            "code",
            "user",
            "first_name",
            "last_name",
            "birth_date",
            "sex",
            "phone",
            "secondary_phone",
            "email",
            "address",
            "city",
            "country",
            "profile_photo",
            "profession",
            "status",
            "created_by",
            "created_at",
            "updated_at",
        ]
        if request.user.has_perm("clients.view_sensitive_client_data"):
            fields.insert(fields.index("status"), "internal_notes")
        return fields

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj:
            fields.append("organization")
        return fields

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "organization" and not request.user.is_superuser:
            permitted_establishments = establishments_with_client_permission(
                request.user,
                "add_client",
            )
            kwargs["queryset"] = Organization.objects.filter(
                Q(owner=request.user)
                | Q(establishments__in=permitted_establishments)
            ).distinct()
        return super().formfield_for_foreignkey(
            db_field,
            request,
            **kwargs,
        )

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.has_perm(
            "clients.view_client"
        )

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ClientEstablishment)
class ClientEstablishmentAdmin(admin.ModelAdmin):
    list_display = (
        "client",
        "establishment",
        "joined_at",
        "is_active",
        "created_at",
    )
    list_filter = (
        "is_active",
        "establishment__organization",
        "establishment",
    )
    search_fields = (
        "client__code",
        "client__first_name",
        "client__last_name",
        "establishment__name",
    )
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            client__in=accessible_clients(request.user, "view_client")
        ).select_related("client", "establishment")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "client":
            kwargs["queryset"] = accessible_clients(
                request.user,
                "view_client",
            )
        elif db_field.name == "establishment":
            kwargs["queryset"] = establishments_with_client_permission(
                request.user,
                "manage_client_establishments",
            )
        return super().formfield_for_foreignkey(
            db_field,
            request,
            **kwargs,
        )

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_client_establishments"
        )

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_client_establishments"
        )

    def has_add_permission(self, request):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_client_establishments"
        )

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_client_establishments"
        )

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EmergencyContact)
class EmergencyContactAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "client",
        "relationship",
        "phone",
        "is_primary",
        "created_at",
    )
    list_filter = (
        "is_primary",
        "client__organization",
    )
    search_fields = (
        "full_name",
        "phone",
        "client__code",
        "client__first_name",
        "client__last_name",
    )
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            client__in=accessible_clients(request.user, "view_client")
        ).select_related("client")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "client":
            kwargs["queryset"] = accessible_clients(
                request.user,
                "view_client",
            )
        return super().formfield_for_foreignkey(
            db_field,
            request,
            **kwargs,
        )

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )

    def has_add_permission(self, request):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm(
            "clients.manage_emergency_contacts"
        )
