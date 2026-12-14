from django.contrib import admin
from django.urls import include, path, re_path
from django.conf.urls.static import static

from django.conf import settings
from drf_yasg import openapi
from drf_yasg.views import get_schema_view

from core.permissions import ApiDocumentationPermission

handler500 = "core.views.api_server_error"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("accounts.urls")),
    path("api/", include("organizations.urls")),
    path("api/", include("establishments.urls")),
    path("api/", include("clients.urls")),
    path("api/", include("subscriptions.urls")),
    path("api/", include("finance.urls")),
    path("api/", include("attendance.urls")),
    path("api/training/", include("training.urls")),
    path("api/inventory/", include("inventory.urls")),
    path("api/sales/", include("sales.urls")),
    path("api/notifications/", include("notifications.urls")),
]

api_schema_view = get_schema_view(
    openapi.Info(
        title="GymPilote API",
        default_version="v1",
        description=(
            "API REST GymPilote. Authentification par session Django; "
            "les requêtes d'écriture doivent inclure le jeton CSRF dans "
            "l'en-tête X-CSRFToken."
        ),
    ),
    public=True,
    permission_classes=(ApiDocumentationPermission,),
    validators=["ssv"],
)
urlpatterns += [
    path(
        "api/schema/",
        api_schema_view.without_ui(cache_timeout=0),
        name="api-schema",
    ),
    path(
        "api/docs/swagger/",
        api_schema_view.with_ui("swagger", cache_timeout=0),
        name="api-docs-swagger",
    ),
    path(
        "api/docs/redoc/",
        api_schema_view.with_ui("redoc", cache_timeout=0),
        name="api-docs-redoc",
    ),
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )
