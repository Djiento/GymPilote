from rest_framework.routers import DefaultRouter
from django.urls import path
from .views import SaleViewSet, SaleReturnViewSet, SalesReportView


router = DefaultRouter()
router.register("sales", SaleViewSet, basename="sale")
router.register("returns", SaleReturnViewSet, basename="sale-return")

urlpatterns = router.urls + [
    path("reports/", SalesReportView.as_view(), name="sales-report"),
]
