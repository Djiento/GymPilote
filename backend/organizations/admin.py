
from django.contrib import admin
from .models import Organization, OrganizationSettings


class OrganizationSettingsInline(admin.StackedInline):
    model = OrganizationSettings
    extra = 0
    max_num = 1


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "owner",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "created_at")
    search_fields = (
        "name",
        "owner__email",
    )
    readonly_fields = ("created_at", "updated_at")
    inlines = [OrganizationSettingsInline]


@admin.register(OrganizationSettings)
class OrganizationSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "organization",
        "legal_name",
        "email",
        "phone",
        "country",
    )
    search_fields = (
        "organization__name",
        "legal_name",
        "email",
        "phone",
    )