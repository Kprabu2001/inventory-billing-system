from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenBlacklistView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from accounts.views import ThrottledTokenObtainPairView, ThrottledTokenRefreshView, me
from billing.views import (CustomerViewSet, InvoiceViewSet, dashboard, report_daily_sales, report_monthly_sales,
                           report_profit_by_product, report_stock_valuation)
from categories.views import CategoryViewSet
from inventory.views import StockMovementViewSet
from products.views import ProductViewSet
from suppliers.views import SupplierViewSet

router = DefaultRouter()
router.register("categories", CategoryViewSet)
router.register("suppliers", SupplierViewSet)
router.register("products", ProductViewSet)
router.register("stock-movements", StockMovementViewSet)
router.register("invoices", InvoiceViewSet)
router.register("customers", CustomerViewSet)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/login/", ThrottledTokenObtainPairView.as_view()),
    path("api/auth/refresh/", ThrottledTokenRefreshView.as_view()),
    path("api/auth/logout/", TokenBlacklistView.as_view()),
    path("api/auth/me/", me),
    path("api/dashboard/", dashboard),
    path("api/reports/daily-sales/", report_daily_sales),
    path("api/reports/monthly-sales/", report_monthly_sales),
    path("api/reports/profit-by-product/", report_profit_by_product),
    path("api/reports/stock-valuation/", report_stock_valuation),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/", include(router.urls)),
    path("", include("web.urls")),
]
