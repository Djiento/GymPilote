from django.contrib import admin
from django.core.exceptions import ValidationError

from .models import (
    Subscription,
    SubscriptionEstablishment,
    SubscriptionEvent,
    SubscriptionPause,
    SubscriptionPlan,
    SubscriptionPlanAvailability,
    SubscriptionPlanPrice,
)
from .services import create_plan_price


class SuperuserOnlyAdmin:
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(SuperuserOnlyAdmin, admin.ModelAdmin):
    list_display = (
        "name",
        "code",
        "organization",
        "duration_value",
        "duration_unit",
        "is_active",
        "updated_at",
    )
    list_filter = ("is_active", "duration_unit", "organization")
    search_fields = ("name", "code", "organization__name")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(SubscriptionPlanAvailability)
class SubscriptionPlanAvailabilityAdmin(SuperuserOnlyAdmin, admin.ModelAdmin):
    list_display = ("plan", "establishment", "is_available", "updated_at")
    list_filter = ("is_available", "establishment__organization")
    search_fields = ("plan__name", "plan__code", "establishment__name")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(SubscriptionPlanPrice)
class SubscriptionPlanPriceAdmin(SuperuserOnlyAdmin, admin.ModelAdmin):
    list_display = (
        "plan",
        "establishment",
        "amount",
        "currency",
        "valid_from",
        "valid_until",
        "is_active",
    )
    list_filter = ("currency", "is_active", "establishment__organization")
    search_fields = ("plan__name", "plan__code", "establishment__name")
    readonly_fields = ("id", "currency", "created_by", "created_at", "updated_at")

    def save_model(self, request, obj, form, change):
        if change:
            raise ValidationError(
                "Un tarif enregistré est immuable; créez une nouvelle période tarifaire."
            )
        price = create_plan_price(
            plan=obj.plan,
            establishment=obj.establishment,
            amount=obj.amount,
            valid_from=obj.valid_from,
            valid_until=obj.valid_until,
            actor=request.user,
        )
        obj.pk = price.pk
        obj.currency = price.currency

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and obj is None

    def has_delete_permission(self, request, obj=None):
        return False


class SubscriptionEstablishmentInline(admin.TabularInline):
    model = SubscriptionEstablishment
    extra = 0
    can_delete = False
    readonly_fields = (
        "establishment",
        "is_active",
        "created_by",
        "created_at",
        "updated_at",
    )
    max_num = 0

    def has_add_permission(self, request, obj=None):
        return False


class SubscriptionPauseInline(admin.TabularInline):
    model = SubscriptionPause
    extra = 0
    can_delete = False
    readonly_fields = (
        "start_date",
        "planned_resume_date",
        "actual_resume_date",
        "closed_at",
        "closure_reason",
        "reason",
        "extension_days",
        "started_by",
        "resumed_by",
        "created_at",
        "updated_at",
    )
    max_num = 0

    def has_add_permission(self, request, obj=None):
        return False


class SubscriptionEventInline(admin.TabularInline):
    model = SubscriptionEvent
    extra = 0
    can_delete = False
    readonly_fields = (
        "event_type",
        "occurred_at",
        "actor",
        "old_values",
        "new_values",
        "reason",
    )
    max_num = 0

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Subscription)
class SubscriptionAdmin(SuperuserOnlyAdmin, admin.ModelAdmin):
    list_display = (
        "number",
        "client",
        "plan_name_snapshot",
        "establishment",
        "start_date",
        "end_date",
        "status",
        "amount_due",
        "currency",
    )
    list_filter = ("status", "currency", "establishment__organization", "plan")
    search_fields = (
        "number",
        "client__first_name",
        "client__last_name",
        "client__code",
        "plan_name_snapshot",
    )
    readonly_fields = tuple(
        field.name for field in Subscription._meta.fields
    )
    inlines = (
        SubscriptionEstablishmentInline,
        SubscriptionPauseInline,
        SubscriptionEventInline,
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and obj is None

    def has_delete_permission(self, request, obj=None):
        return False
