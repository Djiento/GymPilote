import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from establishments.models import (
    CURRENCY_CHOICES,
    Establishment,
    EstablishmentSettings,
)


class SubscriptionPlan(models.Model):
    class DurationUnit(models.TextChoices):
        DAYS = "DAYS", _("Jour(s)")
        WEEKS = "WEEKS", _("Semaine(s)")
        MONTHS = "MONTHS", _("Mois calendaire(s)")
        YEARS = "YEARS", _("Année(s) calendaire(s)")

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="subscription_plans",
    )
    name = models.CharField(max_length=160)
    code = models.CharField(max_length=40)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=100, blank=True)
    duration_value = models.PositiveSmallIntegerField()
    duration_unit = models.CharField(
        max_length=8,
        choices=DurationUnit.choices,
    )
    benefits = models.JSONField(default=list, blank=True)
    allow_pause = models.BooleanField(default=True)
    max_pause_days = models.PositiveSmallIntegerField(blank=True, null=True)
    max_pause_count = models.PositiveSmallIntegerField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_subscription_plans",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"],
                name="unique_subscription_plan_code_org",
            ),
            models.CheckConstraint(
                condition=Q(duration_value__gte=1),
                name="subscription_plan_duration_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "is_active"],
                name="subplan_org_active_idx",
            ),
        ]
        permissions = [
            ("view_subscription_plan", "Peut consulter les formules"),
            ("manage_subscription_plans", "Peut gérer les formules"),
            ("manage_subscription_prices", "Peut gérer les tarifs"),
            (
                "manage_subscription_availability",
                "Peut gérer la disponibilité des formules",
            ),
        ]

    def clean(self):
        self.name = self.name.strip()
        self.code = self.code.strip().upper()
        if self.max_pause_days is not None and not self.allow_pause:
            raise ValidationError(
                {"max_pause_days": "Une formule sans pause ne peut pas avoir de limite de pause."}
            )
        if self.max_pause_count is not None and not self.allow_pause:
            raise ValidationError(
                {"max_pause_count": "Une formule sans pause ne peut pas avoir de limite de pause."}
            )

    def save(self, *args, **kwargs):
        self.name = self.name.strip()
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"


class SubscriptionPlanAvailability(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.CASCADE,
        related_name="availability",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="subscription_plan_availability",
    )
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["establishment__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "establishment"],
                name="unique_plan_establishment_availability",
            ),
        ]

    def clean(self):
        if (
            self.plan_id
            and self.establishment_id
            and self.plan.organization_id
            != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement doit appartenir à l'organisation de la formule."}
            )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.plan.code} — {self.establishment.code}"


class SubscriptionPlanPrice(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="prices",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="subscription_plan_prices",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    valid_from = models.DateField()
    valid_until = models.DateField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_subscription_prices",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["establishment__name", "-valid_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "establishment", "valid_from"],
                name="unique_subscription_price_start",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="subscription_price_positive",
            ),
            models.CheckConstraint(
                condition=Q(valid_until__isnull=True)
                | Q(valid_until__gte=F("valid_from")),
                name="subscription_price_period_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["plan", "establishment", "is_active", "valid_from"],
                name="subprice_lookup_idx",
            ),
        ]

    def clean(self):
        if (
            self.plan_id
            and self.establishment_id
            and self.plan.organization_id
            != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement doit appartenir à l'organisation de la formule."}
            )
        if self.valid_until and self.valid_until < self.valid_from:
            raise ValidationError(
                {"valid_until": "La fin de validité doit être postérieure ou égale au début."}
            )
        if self.establishment_id:
            try:
                operational_currency = self.establishment.settings.currency
            except EstablishmentSettings.DoesNotExist as exc:
                raise ValidationError(
                    {"establishment": "La devise de l'établissement doit être configurée."}
                ) from exc
            if self.currency != operational_currency:
                raise ValidationError(
                    {"currency": "Le tarif doit utiliser la devise opérationnelle de l'établissement."}
                )

        if self.plan_id and self.establishment_id and self.valid_from:
            existing = SubscriptionPlanPrice.objects.filter(
                plan_id=self.plan_id,
                establishment_id=self.establishment_id,
                is_active=True,
            ).exclude(pk=self.pk)
            if self.valid_until:
                existing = existing.filter(valid_from__lte=self.valid_until)
            overlapping = existing.filter(
                Q(valid_until__isnull=True)
                | Q(valid_until__gte=self.valid_from)
            )
            if overlapping.exists():
                raise ValidationError(
                    {"valid_from": "La période chevauche un autre tarif actif."}
                )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.plan.code} — {self.amount} {self.currency}"


class Subscription(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "PENDING_PAYMENT", _("En attente de paiement")
        SCHEDULED = "SCHEDULED", _("Programmé")
        ACTIVE = "ACTIVE", _("Actif")
        PAUSED = "PAUSED", _("En pause")
        SUSPENDED = "SUSPENDED", _("Suspendu")
        EXPIRED = "EXPIRED", _("Expiré")
        CANCELLED = "CANCELLED", _("Annulé")

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="sold_subscriptions",
    )
    previous_subscription = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        related_name="successor",
        blank=True,
        null=True,
    )
    price = models.ForeignKey(
        SubscriptionPlanPrice,
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    number = models.CharField(max_length=36, editable=False)
    subscribed_at = models.DateTimeField(default=timezone.now)
    start_date = models.DateField()
    end_date = models.DateField()
    duration_value_snapshot = models.PositiveSmallIntegerField()
    duration_unit_snapshot = models.CharField(
        max_length=8,
        choices=SubscriptionPlan.DurationUnit.choices,
    )
    plan_name_snapshot = models.CharField(max_length=160)
    plan_code_snapshot = models.CharField(max_length=40)
    allow_pause_snapshot = models.BooleanField(default=True)
    max_pause_days_snapshot = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
    )
    max_pause_count_snapshot = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
    )
    original_amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    amount_due = models.DecimalField(max_digits=12, decimal_places=2)
    discount_reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_PAYMENT,
        db_index=True,
    )
    notes = models.TextField(blank=True)
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="registered_subscriptions",
        blank=True,
        null=True,
    )
    authorized_establishments = models.ManyToManyField(
        Establishment,
        through="SubscriptionEstablishment",
        related_name="authorized_subscriptions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-subscribed_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "number"],
                name="unique_subscription_number_org",
            ),
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="subscription_valid_date_range",
            ),
            models.CheckConstraint(
                condition=Q(original_amount__gte=0),
                name="subscription_original_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=0)
                & Q(discount_amount__lte=F("original_amount")),
                name="subscription_discount_in_range",
            ),
            models.CheckConstraint(
                condition=Q(
                    amount_due=F("original_amount") - F("discount_amount")
                ),
                name="subscription_amount_snapshot_consistent",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "status", "end_date"],
                name="sub_org_status_end_idx",
            ),
            models.Index(
                fields=["establishment", "status", "end_date"],
                name="sub_est_status_end_idx",
            ),
            models.Index(
                fields=["client", "-subscribed_at"],
                name="sub_client_recent_idx",
            ),
        ]
        permissions = [
            ("activate_subscription", "Peut activer un abonnement"),
            ("renew_subscription", "Peut renouveler un abonnement"),
            ("pause_subscription", "Peut mettre en pause un abonnement"),
            ("resume_subscription", "Peut reprendre un abonnement"),
            ("suspend_subscription", "Peut suspendre un abonnement"),
            ("reactivate_subscription", "Peut réactiver un abonnement"),
            ("cancel_subscription", "Peut annuler un abonnement"),
            ("change_subscription_plan", "Peut changer la formule d'un abonnement"),
            (
                "manage_subscription_establishments",
                "Peut gérer les établissements autorisés",
            ),
            (
                "view_subscription_history",
                "Peut consulter l'historique des abonnements",
            ),
            (
                "view_subscription_statistics",
                "Peut consulter les statistiques des abonnements",
            ),
            (
                "view_subscription_notes",
                "Peut consulter les notes internes des abonnements",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = f"SUB-{uuid.uuid4().hex.upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.number} — {self.client}"


class SubscriptionEstablishment(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.CASCADE,
        related_name="establishment_access",
    )
    establishment = models.ForeignKey(
        Establishment,
        on_delete=models.PROTECT,
        related_name="subscription_access_links",
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_subscription_access",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["establishment__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["subscription", "establishment"],
                name="unique_subscription_establishment",
            ),
        ]

    def clean(self):
        if (
            self.subscription_id
            and self.establishment_id
            and self.subscription.organization_id
            != self.establishment.organization_id
        ):
            raise ValidationError(
                {"establishment": "L'établissement doit appartenir à l'organisation de l'abonnement."}
            )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.subscription.number} — {self.establishment.code}"


class SubscriptionPause(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.PROTECT,
        related_name="pauses",
    )
    start_date = models.DateField()
    planned_resume_date = models.DateField(blank=True, null=True)
    actual_resume_date = models.DateField(blank=True, null=True)
    closed_at = models.DateTimeField(blank=True, null=True)
    closure_reason = models.CharField(max_length=100, blank=True)
    reason = models.CharField(max_length=500)
    extension_days = models.PositiveSmallIntegerField(default=0)
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="started_subscription_pauses",
        blank=True,
        null=True,
    )
    resumed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="resumed_subscription_pauses",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["subscription"],
                condition=Q(
                    actual_resume_date__isnull=True,
                    closed_at__isnull=True,
                ),
                name="one_open_pause_per_subscription",
            ),
            models.CheckConstraint(
                condition=Q(extension_days__gte=0),
                name="subscription_pause_extension_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(planned_resume_date__isnull=True)
                | Q(planned_resume_date__gte=F("start_date")),
                name="subscription_pause_planned_date_valid",
            ),
            models.CheckConstraint(
                condition=Q(actual_resume_date__isnull=True)
                | Q(actual_resume_date__gte=F("start_date")),
                name="subscription_pause_actual_date_valid",
            ),
            models.CheckConstraint(
                condition=Q(actual_resume_date__isnull=True)
                | Q(closed_at__isnull=True),
                name="subscription_pause_single_closure",
            ),
        ]

    def clean(self):
        if self.planned_resume_date and self.planned_resume_date < self.start_date:
            raise ValidationError(
                {"planned_resume_date": "La reprise prévue doit être le jour de la pause ou après."}
            )
        if self.actual_resume_date and self.actual_resume_date < self.start_date:
            raise ValidationError(
                {"actual_resume_date": "La reprise ne peut pas précéder la pause."}
            )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Pause {self.subscription.number} depuis le {self.start_date}"


class SubscriptionEvent(models.Model):
    class Type(models.TextChoices):
        CREATED = "CREATED", _("Créé")
        ACTIVATED = "ACTIVATED", _("Activé")
        RENEWED = "RENEWED", _("Renouvelé")
        PAUSED = "PAUSED", _("Mis en pause")
        RESUMED = "RESUMED", _("Repris")
        SUSPENDED = "SUSPENDED", _("Suspendu")
        REACTIVATED = "REACTIVATED", _("Réactivé")
        CANCELLED = "CANCELLED", _("Annulé")
        EXPIRED = "EXPIRED", _("Expiré")
        PLAN_CHANGED = "PLAN_CHANGED", _("Formule modifiée")
        ESTABLISHMENT_CHANGED = "ESTABLISHMENT_CHANGED", _("Accès établissement modifié")
        ADMIN_UPDATED = "ADMIN_UPDATED", _("Modification administrative")

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.PROTECT,
        related_name="events",
    )
    event_type = models.CharField(max_length=24, choices=Type.choices)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="subscription_events",
        blank=True,
        null=True,
    )
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["occurred_at", "id"]
        indexes = [
            models.Index(
                fields=["subscription", "occurred_at"],
                name="sub_event_timeline_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and SubscriptionEvent.objects.filter(pk=self.pk).exists():
            raise ValidationError("Un événement d'abonnement est immuable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Un événement d'abonnement ne peut pas être supprimé.")

    def __str__(self):
        return f"{self.subscription.number} — {self.get_event_type_display()}"
