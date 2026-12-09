from django.contrib import admin
from .models import Sale, SaleLine, SaleReturn, SaleReturnLine


admin.site.register([Sale, SaleLine, SaleReturn, SaleReturnLine])
