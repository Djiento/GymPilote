
from django.contrib import admin
from django.utils import timezone

from .models import (
    Establishment,
    EstablishmentMembership,
    EstablishmentSettings,
    StaffInvitation,
)


class EstablishmentSettingsInline(admin.StackedInline):
    model = EstablishmentSettings
    extra = 0
    max_num = 1


@admin.register(Establishment)
class EstablishmentAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "code",
        "organization",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "organization")
    search_fields = (
        "name",
        "code",
        "organization__name",
    )
    readonly_fields = ("created_at", "updated_at")
    inlines = [EstablishmentSettingsInline]


@admin.register(EstablishmentSettings)
class EstablishmentSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "establishment",
        "currency",
        "city",
        "country",
        "is_active",
    )
    list_filter = ("currency", "country", "is_active")
    search_fields = (
        "establishment__name",
        "city",
        "phone",
        "email",
    )


@admin.register(EstablishmentMembership)
class EstablishmentMembershipAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "establishment",
        "role",
        "is_active",
        "joined_at",
    )
    list_filter = ("is_active", "role", "establishment__organization")
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
        "establishment__name",
    )
    readonly_fields = ("joined_at",)


@admin.register(StaffInvitation)
class StaffInvitationAdmin(admin.ModelAdmin):
    list_display = (
        "email",
        "establishment",
        "role",
        "invited_by",
        "created_at",
        "expires_at",
        "accepted_at",
        "revoked_at",
    )
    list_filter = (
        "role",
        "accepted_at",
        "revoked_at",
        "establishment__organization",
    )
    search_fields = (
        "email",
        "establishment__name",
        "invited_by__email",
    )
    readonly_fields = (
        "establishment",
        "invited_by",
        "email",
        "first_name",
        "last_name",
        "role",
        "created_at",
        "expires_at",
        "accepted_at",
        "revoked_at",
    )
    exclude = ("token_digest",)
    actions = ("revoke_invitations",)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Révoquer les invitations sélectionnées")
    def revoke_invitations(self, request, queryset):
        revoked_count = queryset.filter(
            accepted_at__isnull=True,
            revoked_at__isnull=True,
        ).update(revoked_at=timezone.now())
        self.message_user(
            request,
            f"{revoked_count} invitation(s) révoquée(s).",
        )