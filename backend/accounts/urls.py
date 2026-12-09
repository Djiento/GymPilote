from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .auth_views import (
    AcceptInvitationView,
    ActiveEstablishmentView,
    ChangePasswordView,
    CsrfTokenView,
    CurrentAccountView,
    InitialSetupStatusView,
    InitialSetupView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RoleListView,
    SessionLoginView,
    SessionLogoutView,
)
from .views import AccountViewSet


router = DefaultRouter()
router.register("accounts", AccountViewSet, basename="account")

urlpatterns = [
    path("auth/csrf/", CsrfTokenView.as_view(), name="auth-csrf"),
    path("auth/initial-setup/status/", InitialSetupStatusView.as_view(), name="auth-initial-setup-status"),
    path("auth/initial-setup/", InitialSetupView.as_view(), name="auth-initial-setup"),
    path("auth/login/", SessionLoginView.as_view(), name="auth-login"),
    path("auth/logout/", SessionLogoutView.as_view(), name="auth-logout"),
    path("auth/me/", CurrentAccountView.as_view(), name="auth-me"),
    path(
        "auth/active-establishment/",
        ActiveEstablishmentView.as_view(),
        name="auth-active-establishment",
    ),
    path(
        "auth/change-password/",
        ChangePasswordView.as_view(),
        name="auth-change-password",
    ),
    path(
        "auth/password-reset/",
        PasswordResetRequestView.as_view(),
        name="auth-password-reset",
    ),
    path(
        "auth/password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
    path(
        "auth/accept-invitation/",
        AcceptInvitationView.as_view(),
        name="auth-accept-invitation",
    ),
    path("accounts/roles/", RoleListView.as_view(), name="account-roles"),
    path("", include(router.urls)),
]
