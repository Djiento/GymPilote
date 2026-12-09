from django.contrib import admin
from .models import *


admin.site.register([
    ProductCategory,
    Product,
    Supplier,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    PurchaseReceiptLine,
    StockBalance,
    StockMovement,
    StockTransfer,
    StockTransferLine,
    InventorySession,
    InventoryLine,
])
