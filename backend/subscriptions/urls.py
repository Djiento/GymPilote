from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ClientSubscriptionsView,
    SubscriptionPlanViewSet,
    SubscriptionViewSet,
)


router = DefaultRouter()
router.register("subscription-plans", SubscriptionPlanViewSet, basename="subscription-plan")
router.register("subscriptions", SubscriptionViewSet, basename="subscription")

urlpatterns = [path("", include(router.urls))]
urlpatterns.insert(
    0,
    path(
        "clients/<uuid:client_id>/subscriptions/",
        ClientSubscriptionsView.as_view(),
        name="client-subscriptions",
    ),
)
