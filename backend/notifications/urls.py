from rest_framework.routers import DefaultRouter
from django.urls import path

from .views import *


router = DefaultRouter()
router.register("notifications", NotificationViewSet, basename="notification")
router.register("preferences", NotificationPreferenceViewSet, basename="notification-preference")
router.register("providers", ExternalProviderViewSet, basename="notification-provider")
router.register("templates", MessageTemplateViewSet, basename="notification-template")
router.register("automations", NotificationAutomationRuleViewSet, basename="notification-automation")
router.register("deliveries", NotificationDeliveryViewSet, basename="notification-delivery")

urlpatterns = [
    path("communications/", CommunicationSettingsView.as_view(), name="communication-settings"),
    path("communications/test/", CommunicationTestView.as_view(), name="communication-test"),
    path("establishment-settings/", EstablishmentNotificationSettingsView.as_view(), name="notification-establishment-settings"),
    path("client-preferences/", ClientNotificationPreferenceView.as_view(), name="notification-client-preferences"),
    *router.urls,
]
