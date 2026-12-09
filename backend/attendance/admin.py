from django.contrib import admin

from .models import AccessAttempt, AccessPolicy, Attendance, AttendanceEvent


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = (
        "client",
        "establishment",
        "checked_in_at",
        "checked_out_at",
        "status",
        "is_exceptional",
    )
    list_filter = ("status", "entry_method", "is_exceptional", "establishment")
    search_fields = ("client__code", "client__first_name", "client__last_name")
    readonly_fields = tuple(field.name for field in Attendance._meta.fields)
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccessAttempt)
class AccessAttemptAdmin(admin.ModelAdmin):
    list_display = (
        "attempted_at",
        "establishment",
        "client",
        "result",
        "reason",
        "is_exceptional",
    )
    list_filter = ("result", "reason", "attempt_type", "is_exceptional")
    search_fields = ("client__code", "client__first_name", "client__last_name")
    readonly_fields = tuple(field.name for field in AccessAttempt._meta.fields)
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AttendanceEvent)
class AttendanceEventAdmin(admin.ModelAdmin):
    list_display = ("occurred_at", "attendance", "event_type", "actor")
    readonly_fields = tuple(field.name for field in AttendanceEvent._meta.fields)
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccessPolicy)
class AccessPolicyAdmin(admin.ModelAdmin):
    list_display = (
        "establishment",
        "allow_multiple_daily_entries",
        "allow_exceptional_entries",
        "require_exit_recording",
        "max_presence_minutes",
    )
