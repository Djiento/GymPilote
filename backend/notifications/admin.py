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


admin.site.register([
    Notification,
    NotificationPreference,
    MessageTemplate,
    NotificationDelivery,
    EstablishmentNotificationSettings,
    NotificationAutomationRule,
    ClientNotificationPreference,
])
