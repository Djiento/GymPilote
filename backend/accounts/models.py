import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.conf import settings


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Une adresse e-mail est obligatoire.")

        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Un superutilisateur doit avoir is_staff=True.")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Un superutilisateur doit avoir is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, db_index=True)

    phone = models.CharField(max_length=30, blank=True)
    email_verified = models.BooleanField(default=False)
    default_establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.SET_NULL,
        related_name="default_for_users",
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        db_table = "users"
        ordering = ["email"]

    def __str__(self):
        return self.email


class UserActionEvent(models.Model):
    class Action(models.TextChoices):
        ACCOUNT_CREATED = "ACCOUNT_CREATED", "Compte créé"
        ACCOUNT_UPDATED = "ACCOUNT_UPDATED", "Informations modifiées"
        ACCOUNT_ACTIVATED = "ACCOUNT_ACTIVATED", "Compte activé"
        ACCOUNT_DEACTIVATED = "ACCOUNT_DEACTIVATED", "Compte désactivé"
        INVITATION_SENT = "INVITATION_SENT", "Invitation envoyée"
        INVITATION_RESENT = "INVITATION_RESENT", "Invitation renvoyée"
        INVITATION_ACCEPTED = "INVITATION_ACCEPTED", "Invitation acceptée"
        INVITATION_REVOKED = "INVITATION_REVOKED", "Invitation révoquée"
        MEMBERSHIP_ADDED = "MEMBERSHIP_ADDED", "Affectation ajoutée"
        MEMBERSHIP_UPDATED = "MEMBERSHIP_UPDATED", "Affectation modifiée"
        MEMBERSHIP_REMOVED = "MEMBERSHIP_REMOVED", "Affectation retirée"
        DEFAULT_ESTABLISHMENT_UPDATED = "DEFAULT_ESTABLISHMENT_UPDATED", "Établissement par défaut modifié"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="user_action_events",
        blank=True,
        null=True,
    )
    establishment = models.ForeignKey(
        "establishments.Establishment",
        on_delete=models.SET_NULL,
        related_name="user_action_events",
        blank=True,
        null=True,
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="performed_user_action_events",
        blank=True,
        null=True,
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="user_action_events",
        blank=True,
        null=True,
    )
    action = models.CharField(max_length=40, choices=Action.choices, db_index=True)
    context = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["organization", "-created_at"]),
            models.Index(fields=["target_user", "-created_at"]),
        ]