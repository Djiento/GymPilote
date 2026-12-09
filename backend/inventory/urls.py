from rest_framework.routers import DefaultRouter
from .views import *


router = DefaultRouter()
router.register("categories", ProductCategoryViewSet, basename="inventory-category")
router.register("products", ProductViewSet, basename="inventory-product")
router.register("suppliers", SupplierViewSet, basename="inventory-supplier")
router.register("purchase-orders", PurchaseOrderViewSet, basename="inventory-purchase-order")
router.register("stocks", StockBalanceViewSet, basename="inventory-stock")
router.register("movements", StockMovementViewSet, basename="inventory-movement")
router.register("transfers", StockTransferViewSet, basename="inventory-transfer")
router.register("inventories", InventorySessionViewSet, basename="inventory-session")

urlpatterns = router.urls
