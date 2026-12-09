import binascii

from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import (
    AuthenticationFailed,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from accounts.roles import ROLE_LABELS, role_code_for_group
from establishments.models import Establishment, EstablishmentMembership, StaffInvitation
from establishments.models import EstablishmentSettings
from organizations.models import Organization, OrganizationSettings
from establishments.services import invitation_token_digest
from .serializers import (
    AccountSerializer,
    EstablishmentSelectionSerializer,
    InvitationAcceptSerializer,
    InitialSetupSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
)
from .services import send_password_reset_email


User = get_user_model()


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class InitialSetupStatusView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def get(self, request):
        return Response({"initialized": Organization.objects.exists()})


@method_decorator(csrf_protect, name="dispatch")
class InitialSetupView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def post(self, request):
        try:
            with transaction.atomic():
                # An empty owner table cannot be row-locked. This PostgreSQL
                # transaction lock serializes first-install requests before the
                # existence check, including when no organization exists yet.
                if connection.vendor != "postgresql":
                    raise RuntimeError("La première installation requiert PostgreSQL.")
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(%s, %s)",
                        [0x47594D50, 0x494E4954],
                    )

                if Organization.objects.exists():
                    return Response(
                        {"detail": "Cette installation est déjà configurée."},
                        status=status.HTTP_409_CONFLICT,
                    )

                serializer = InitialSetupSerializer(data=request.data)
                serializer.is_valid(raise_exception=True)
                data = serializer.validated_data
                names = data["full_name"].split(maxsplit=1)
                user = User.objects.create_user(
                    email=data["email"],
                    password=data["password"],
                    first_name=names[0],
                    last_name=names[1] if len(names) > 1 else "",
                    is_active=True,
                    is_staff=False,
                    is_superuser=False,
                )

                organization = Organization.objects.create(
                    owner=user,
                    name=data["organization_name"],
                )
                OrganizationSettings.objects.get_or_create(organization=organization)
                establishment = Establishment.objects.create(
                    organization=organization,
                    name=data["establishment_name"],
                    slug="",
                    code="",
                )
                EstablishmentSettings.objects.get_or_create(
                    establishment=establishment
                )

                login(request, user)
                request.session["active_establishment_id"] = str(establishment.pk)
                response_data = {
                    "account": AccountSerializer(user).data,
                    "active_establishment_id": str(establishment.pk),
                    "csrfToken": get_token(request),
                }
                return Response(response_data, status=status.HTTP_201_CREATED)
        except IntegrityError as exc:
            # The unique email constraint remains the final guard against a
            # simultaneous account creation through another backend flow.
            submitted_email = request.data.get("email")
            if isinstance(submitted_email, str) and User.objects.filter(
                email__iexact=submitted_email.strip()
            ).exists():
                raise ValidationError(
                    {"email": "Cette adresse e-mail est déjà utilisée."}
                ) from exc
            raise


@method_decorator(csrf_protect, name="dispatch")
class SessionLoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        user = authenticate(
            request,
            email=email,
            password=serializer.validated_data["password"],
        )
        if user is None:
            raise AuthenticationFailed(
                "Adresse e-mail ou mot de passe incorrect."
            )

        login(request, user)
        response_data = AccountSerializer(user).data
        response_data["csrfToken"] = get_token(request)
        return Response(response_data)


class SessionLogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({"detail": "Déconnexion réussie."})


class CurrentAccountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = AccountSerializer(user).data
        memberships = list(
            EstablishmentMembership.objects.filter(
                user=user,
                is_active=True,
                establishment__is_active=True,
                establishment__organization__is_active=True,
            )
            .select_related("role", "establishment", "establishment__organization")
            .prefetch_related("role__permissions")
        )
        owned_organizations = list(user.organizations.filter(is_active=True))
        establishments = {
            str(item.establishment_id): {
                "id": str(item.establishment_id),
                "name": item.establishment.name,
                "code": item.establishment.code,
                "organization_id": str(item.establishment.organization_id),
                "organization_name": item.establishment.organization.name,
                "role": role_code_for_group(item.role.name),
                "permissions": sorted(
                    item.role.permissions.values_list("codename", flat=True)
                ),
            }
            for item in memberships
        }
        organizations = {
            str(item.organization_id): {
                "id": str(item.organization_id),
                "name": item.establishment.organization.name,
            }
            for item in memberships
        }
        for organization in owned_organizations:
            organizations[str(organization.pk)] = {
                "id": str(organization.pk),
                "name": organization.name,
            }
            for establishment in Establishment.objects.filter(
                organization=organization, is_active=True
            ):
                establishments[str(establishment.pk)] = {
                    "id": str(establishment.pk),
                    "name": establishment.name,
                    "code": establishment.code,
                    "organization_id": str(organization.pk),
                    "organization_name": organization.name,
                    "role": "OWNER",
                    "permissions": [],
                }
        profile.update(
            {
                "organizations": list(organizations.values()),
                "establishments": list(establishments.values()),
                "roles": sorted(
                    {
                        item["role"]
                        for item in establishments.values()
                        if item["role"]
                    }
                ),
                "permissions": sorted(
                    {
                        permission
                        for item in establishments.values()
                        for permission in item["permissions"]
                    }
                ),
                "active_establishment_id": request.session.get(
                    "active_establishment_id"
                ),
            }
        )
        return Response(profile)

    def patch(self, request):
        serializer = AccountSerializer(
            request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ActiveEstablishmentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = EstablishmentSelectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        establishment = Establishment.objects.filter(
            Q(organization__owner=request.user)
            | Q(
                memberships__user=request.user,
                memberships__is_active=True,
            ),
            is_active=True,
            organization__is_active=True,
            pk=serializer.validated_data["establishment_id"],
        ).first()
        if establishment is None:
            raise NotFound("Établissement non accessible.")
        request.session["active_establishment_id"] = str(establishment.pk)
        return Response({"active_establishment_id": str(establishment.pk)})


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not request.user.check_password(
            serializer.validated_data["current_password"]
        ):
            raise ValidationError(
                {"current_password": "Le mot de passe actuel est incorrect."}
            )

        new_password = serializer.validated_data["new_password"]
        if request.user.check_password(new_password):
            raise ValidationError(
                {"new_password": "Choisissez un nouveau mot de passe différent."}
            )
        validate_password(new_password, user=request.user)

        request.user.set_password(new_password)
        request.user.save(update_fields=["password", "updated_at"])
        update_session_auth_hash(request, request.user)
        return Response(
            {
                "detail": "Mot de passe modifié.",
                "csrfToken": get_token(request),
            }
        )


class PasswordResetRequestView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle, UserRateThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(
            email__iexact=serializer.validated_data["email"],
            is_active=True,
        ).first()
        if user:
            send_password_reset_email(user)

        return Response(
            {
                "detail": (
                    "Si un compte actif correspond à cette adresse, "
                    "un lien de réinitialisation lui a été envoyé."
                )
            }
        )


class PasswordResetConfirmView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle, UserRateThrottle]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user_id = force_str(
                urlsafe_base64_decode(serializer.validated_data["uid"])
            )
        except (binascii.Error, UnicodeDecodeError, ValueError, TypeError):
            user_id = None

        user = User.objects.filter(pk=user_id, is_active=True).first()
        token = serializer.validated_data["token"]
        if user is None or not default_token_generator.check_token(user, token):
            raise ValidationError(
                {"token": "Le lien de réinitialisation est invalide ou expiré."}
            )

        new_password = serializer.validated_data["new_password"]
        validate_password(new_password, user=user)
        user.set_password(new_password)
        user.email_verified = True
        user.save(update_fields=["password", "email_verified", "updated_at"])
        return Response({"detail": "Mot de passe réinitialisé."})


class AcceptInvitationView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle, UserRateThrottle]

    @transaction.atomic
    def post(self, request):
        serializer = InvitationAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]
        invitation = (
            StaffInvitation.objects.select_for_update()
            .select_related("establishment", "role")
            .filter(
                token_digest=invitation_token_digest(token),
                accepted_at__isnull=True,
                revoked_at__isnull=True,
                expires_at__gt=timezone.now(),
            )
            .first()
        )
        if invitation is None:
            raise ValidationError(
                {"token": "Cette invitation est invalide ou expirée."}
            )

        user = User.objects.filter(email__iexact=invitation.email).first()
        created_user = False
        if user:
            if not user.is_active:
                raise ValidationError(
                    {
                        "email": (
                            "Ce compte est désactivé. "
                            "Contactez un administrateur."
                        )
                    }
                )
            if not request.user.is_authenticated or request.user.pk != user.pk:
                raise PermissionDenied(
                    "Connectez-vous avec l'adresse e-mail invitée."
                )
            if not user.email_verified:
                user.email_verified = True
                user.save(update_fields=["email_verified", "updated_at"])
        else:
            if request.user.is_authenticated:
                raise PermissionDenied(
                    "Déconnectez-vous pour créer le compte invité."
                )
            password = serializer.validated_data.get("password")
            if not password:
                raise ValidationError(
                    {"password": "Un mot de passe est obligatoire."}
                )
            validate_password(password)
            user = User.objects.create_user(
                email=invitation.email,
                password=password,
                first_name=invitation.first_name,
                last_name=invitation.last_name,
                email_verified=True,
            )
            created_user = True

        if EstablishmentMembership.objects.filter(
            establishment=invitation.establishment,
            user=user,
            is_active=True,
        ).exists():
            raise ValidationError(
                {"token": "Ce compte est déjà affecté à l'établissement."}
            )
        membership, _ = EstablishmentMembership.objects.update_or_create(
            establishment=invitation.establishment,
            user=user,
            defaults={
                "role": invitation.role,
                "is_active": True,
            },
        )
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["accepted_at"])
        return Response(
            {
                "account": AccountSerializer(user).data,
                "membership_id": membership.pk,
            },
            status=(
                status.HTTP_201_CREATED
                if created_user
                else status.HTTP_200_OK
            ),
        )


class RoleListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            [
                {"code": code, "label": label}
                for code, label in ROLE_LABELS.items()
            ]
        )
