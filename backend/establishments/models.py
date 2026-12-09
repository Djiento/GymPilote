
import uuid

from django.db import models
from django.utils.text import slugify


CURRENCY_CHOICES = [
    ("XOF", "Franc CFA BCEAO"),
    ("XAF", "Franc CFA BEAC"),
    ("EUR", "Euro"),
    ("USD", "Dollar américain"),
    ("GHS", "Cedi ghanéen"),
    ("NGN", "Naira nigérian"),
]


class Establishment(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="establishments",
    )
    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200)
    code = models.CharField(max_length=30)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        permissions = [
            ("manage_members", "Peut gérer les clients"),
            ("manage_subscriptions", "Peut gérer les abonnements"),
            ("manage_payments", "Peut gérer les paiements"),
            ("manage_attendance", "Peut gérer les présences"),
            ("manage_coaching", "Peut gérer les entraînements et coachs"),
            ("manage_inventory", "Peut gérer les stocks et ventes"),
            ("manage_staff", "Peut gérer le personnel"),
            ("manage_users", "Peut administrer les utilisateurs"),
            ("manage_establishments", "Peut administrer les établissements"),
            ("view_reports", "Peut consulter les rapports"),
            ("view_financial_reports", "Peut consulter les rapports financiers"),
            ("manage_settings", "Peut gérer les paramètres de l'établissement"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"],
                name="unique_establishment_code_per_org",
            ),
            models.UniqueConstraint(
                fields=["organization", "slug"],
                name="unique_establishment_slug_per_org",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "is_active"]),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        if not self.code:
            self.code = slugify(self.name).replace("-", "").upper()[:30]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.organization.name})"


class EstablishmentMembership(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="establishment_memberships",
    )
    role = models.ForeignKey(
        "auth.Group",
        on_delete=models.PROTECT,
        related_name="establishment_memberships",
    )
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "establishment_memberships"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "establishment"],
                name="unique_user_establishment_membership",
            ),
        ]
        indexes = [
            models.Index(fields=["establishment", "is_active"]),
            models.Index(fields=["user", "is_active"]),
        ]

    def __str__(self):
        return f"{self.user.email} — {self.establishment.name} ({self.role.name})"


class StaffInvitation(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.CASCADE,
        related_name="staff_invitations",
    )
    invited_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="sent_staff_invitations",
    )
    email = models.EmailField()
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    role = models.ForeignKey(
        "auth.Group",
        on_delete=models.PROTECT,
        related_name="staff_invitations",
    )
    token_digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(blank=True, null=True)
    revoked_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["establishment", "email"]),
            models.Index(fields=["expires_at", "accepted_at", "revoked_at"]),
        ]

    def __str__(self):
        return f"Invitation pour {self.email} — {self.establishment.name}"


class EstablishmentSettings(models.Model):
    establishment = models.OneToOneField(
        Establishment,
        on_delete=models.CASCADE,
        related_name="settings",
    )

    display_name = models.CharField(max_length=180, blank=True)
    logo = models.ImageField(
        upload_to="establishments/logos/",
        blank=True,
        null=True,
    )
    primary_color = models.CharField(max_length=7, default="#2563EB")
    secondary_color = models.CharField(max_length=7, default="#111827")

    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default="Bénin")

    currency = models.CharField(
        max_length=3,
        choices=CURRENCY_CHOICES,
        default="XOF",
    )
    timezone = models.CharField(
        max_length=64,
        default="Africa/Porto-Novo",
    )

    receipt_footer = models.TextField(blank=True)
    allow_online_booking = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Paramètres de {self.establishment.name}"
