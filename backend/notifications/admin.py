from django.contrib import admin
from .models import Notification, NotificationPreference, ExternalProvider, MessageTemplate, NotificationDelivery


admin.site.register([Notification, NotificationPreference, ExternalProvider, MessageTemplate, NotificationDelivery])
