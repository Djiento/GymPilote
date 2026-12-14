from django.contrib import admin
from .models import (
    ClientNotificationPreference,
    EstablishmentNotificationSettings,
    ExternalProvider,
    MessageTemplate,
    Notification,
    NotificationAutomationRule,
    NotificationDelivery,
    NotificationPreference,
)


@admin.register(ExternalProvider)
class ExternalProviderAdmin(admin.ModelAdmin):
    exclude = ("encrypted_credentials",)
    readonly_fields = (
        "last_test_at",
        "last_test_status",
        "last_test_message",
        "last_test_reference",
    )


@admin.register(NotificationDelivery)
class NotificationDeliveryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "organization",
        "establishment",
        "event_type",
        "status",
        "quarantined_at",
        "attempts",
    )
    list_filter = ("status", "channel", "quarantined_at")
    search_fields = ("destination", "quarantine_reason", "deduplication_key")
    readonly_fields = tuple(field.name for field in NotificationDelivery._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register([
    Notification,
    NotificationPreference,
    MessageTemplate,
    EstablishmentNotificationSettings,
    NotificationAutomationRule,
    ClientNotificationPreference,
])
