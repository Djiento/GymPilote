import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from establishments.models import Establishment

from .validators import (
    client_profile_photo_path,
    validate_birth_date,
    validate_phone_number,
    validate_profile_photo,
)


class Client(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Actif"
        INACTIVE = "INACTIVE", "Inactif"
        BLOCKED = "BLOCKED", "Bloqué"
        ARCHIVED = "ARCHIVED", "Archivé"

    class Sex(models.TextChoices):
        FEMALE = "FEMALE", "Femme"
        MALE = "MALE", "Homme"
        OTHER = "OTHER", "Autre"
        UNSPECIFIED = "UNSPECIFIED", "Non précisé"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="clients",
    )
    code = models.CharField(max_length=36, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="client_profile",
        blank=True,
        null=True,
    )
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    birth_date = models.DateField(
        blank=True,
        null=True,
        validators=[validate_birth_date],
    )
    sex = models.CharField(
        max_length=12,
        choices=Sex.choices,
        blank=True,
    )
    phone = models.CharField(
        max_length=30,
        validators=[validate_phone_number],
        db_index=True,
    )
    secondary_phone = models.CharField(
        max_length=30,
        blank=True,
        validators=[validate_phone_number],
    )
    email = models.EmailField(blank=True, db_index=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default="Bénin")
    profile_photo = models.ImageField(
        upload_to=client_profile_photo_path,
        blank=True,
        null=True,
        validators=[validate_profile_photo],
    )
    profession = models.CharField(max_length=150, blank=True)
    internal_notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    establishments = models.ManyToManyField(
        Establishment,
        through="ClientEstablishment",
        related_name="clients",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_client_profiles",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name", "id"]
        permissions = [
            ("archive_client", "Peut archiver un client"),
            ("change_client_status", "Peut modifier le statut d'un client"),
            ("change_archived_client", "Peut modifier un client archivé"),
            (
                "manage_emergency_contacts",
                "Peut gérer les contacts d'urgence",
            ),
            (
                "manage_client_establishments",
                "Peut gérer les établissements fréquentés",
            ),
            (
                "view_sensitive_client_data",
                "Peut consulter les informations sensibles des clients",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"],
                name="unique_client_code_per_org",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "status"],
                name="client_org_status_idx",
            ),
            models.Index(
                fields=["organization", "created_at"],
                name="client_org_created_idx",
            ),
            models.Index(
                fields=["organization", "first_name", "last_name"],
                name="client_org_name_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"CLI-{uuid.uuid4().hex.upper()}"
        self.first_name = self.first_name.strip()
        self.last_name = self.last_name.strip()
        self.phone = self.phone.strip()
        self.secondary_phone = self.secondary_phone.strip()
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} — {self.first_name} {self.last_name}"


class ClientEstablishment(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="establishment_links",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="client_links",
    )
    joined_at = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-joined_at", "establishment__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["client", "establishment"],
                name="unique_client_establishment",
            ),
        ]
        indexes = [
            models.Index(
                fields=["establishment", "is_active"],
                name="client_est_active_idx",
            ),
        ]

    def clean(self):
        if (
            self.client_id
            and self.establishment_id
            and self.client.organization_id
            != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement doit appartenir à la même organisation que le client."}
            )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.client.code} — {self.establishment.name}"


class EmergencyContact(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="emergency_contacts",
    )
    full_name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=100)
    phone = models.CharField(
        max_length=30,
        validators=[validate_phone_number],
    )
    secondary_phone = models.CharField(
        max_length=30,
        blank=True,
        validators=[validate_phone_number],
    )
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_primary", "full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["client"],
                condition=Q(is_primary=True),
                name="unique_primary_emergency_contact",
            ),
        ]
        indexes = [
            models.Index(
                fields=["client", "is_primary"],
                name="emergency_client_primary_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        self.full_name = self.full_name.strip()
        self.relationship = self.relationship.strip()
        self.phone = self.phone.strip()
        self.secondary_phone = self.secondary_phone.strip()
        with transaction.atomic():
            if self.is_primary:
                Client.objects.select_for_update().get(pk=self.client_id)
                EmergencyContact.objects.filter(
                    client_id=self.client_id,
                    is_primary=True,
                ).exclude(pk=self.pk).update(
                    is_primary=False,
                    updated_at=timezone.now(),
                )
            return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} — {self.client.code}"
