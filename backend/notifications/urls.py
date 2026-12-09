from rest_framework.routers import DefaultRouter
from .views import *


router = DefaultRouter()
router.register("notifications", NotificationViewSet, basename="notification")
router.register("preferences", NotificationPreferenceViewSet, basename="notification-preference")
router.register("providers", ExternalProviderViewSet, basename="notification-provider")
router.register("templates", MessageTemplateViewSet, basename="notification-template")
router.register("deliveries", NotificationDeliveryViewSet, basename="notification-delivery")

urlpatterns = router.urls
