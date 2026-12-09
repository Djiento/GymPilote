from django.contrib.auth.models import Group, Permission


ROLE_GROUPS = {
    "OWNER": ("owner", "__ALL__"),
    "ADMIN": ("admin", "__ALL__"),
    "MANAGER": (
        "manager",
        (
            "view_establishment",
            "manage_members",
            "view_client",
            "add_client",
            "change_client",
            "archive_client",
            "change_client_status",
            "manage_emergency_contacts",
            "manage_client_establishments",
            "view_sensitive_client_data",
            "manage_subscriptions",
            "manage_attendance",
            "manage_coaching",
            "manage_inventory",
            "manage_staff",
            "manage_users",
            "manage_establishments",
            "manage_settings",
            "view_reports",
            "view_subscription_plan",
            "manage_subscription_plans",
            "manage_subscription_prices",
            "manage_subscription_availability",
            "view_subscription",
            "add_subscription",
            "activate_subscription",
            "renew_subscription",
            "pause_subscription",
            "resume_subscription",
            "suspend_subscription",
            "reactivate_subscription",
            "cancel_subscription",
            "change_subscription_plan",
            "manage_subscription_establishments",
            "view_subscription_history",
            "view_subscription_statistics",
            "view_subscription_notes",
            "view_payment",
            "add_payment",
            "confirm_payment",
            "fail_payment",
            "cancel_pending_payment",
            "manage_payment_methods",
            "manage_financial_settings",
            "view_refund",
            "create_refund",
            "confirm_refund",
            "fail_refund",
            "cancel_pending_refund",
            "view_receipt",
            "view_sales",
            "manage_sales",
            "process_returns",
            "view_inventory",
            "view_notifications",
            "manage_cash_registers",
            "open_cash_session",
            "close_cash_session",
            "reopen_cash_session",
            "view_cash",
            "manage_cash_movements",
            "view_expense",
            "add_expense",
            "approve_expense",
            "pay_expense",
            "cancel_expense",
            "manage_expense_categories",
            "view_attendance",
            "register_attendance_entry",
            "register_attendance_exit",
            "check_attendance_access",
            "allow_exceptional_entry",
            "correct_attendance",
            "cancel_attendance",
            "view_access_attempt",
            "view_attendance_reports",
            "export_attendance_reports",
            "manage_access_policy",
            "view_coachprofile",
            "manage_coachprofile",
            "manage_coach_availability",
            "override_training_availability",
            "manage_training_program",
            "manage_exercise_catalog",
            "assign_training_program",
            "manage_training_session",
            "register_training_session",
            "record_workout",
            "view_training_progress",
            "manage_training_progress",
            "view_nutrition_program",
            "manage_nutrition_program",
            "assign_nutrition_program",
            "manage_food_catalog",
            "manage_food_diary",
            "view_nutrition_progress",
            "manage_nutrition_review",
            "view_training_reports",
            "manage_inventory",
            "view_inventory",
            "manage_suppliers",
            "manage_purchase_orders",
            "manage_stock_transfers",
            "manage_inventory_counts",
            "manage_sales",
            "view_sales",
            "process_returns",
            "manage_notifications",
            "view_notifications",
        ),
    ),
    "RECEPTIONIST": (
        "reception",
        (
            "view_establishment",
            "manage_members",
            "view_client",
            "add_client",
            "change_client",
            "change_client_status",
            "manage_emergency_contacts",
            "manage_client_establishments",
            "manage_subscriptions",
            "manage_attendance",
            "view_subscription_plan",
            "view_subscription",
            "add_subscription",
            "renew_subscription",
            "pause_subscription",
            "resume_subscription",
            "view_subscription_history",
            "view_subscription_statistics",
            "view_attendance",
            "register_attendance_entry",
            "register_attendance_exit",
            "check_attendance_access",
            "view_access_attempt",
            "view_coachprofile",
            "register_training_session",
            "view_trainingsession",
        ),
    ),
    "CASHIER": (
        "cashier",
        (
            "view_establishment",
            "manage_payments",
            "view_client",
            "view_payment",
            "add_payment",
            "confirm_payment",
            "fail_payment",
            "cancel_pending_payment",
            "view_refund",
            "create_refund",
            "view_receipt",
            "view_sales",
            "manage_sales",
            "process_returns",
            "view_inventory",
            "view_notifications",
            "open_cash_session",
            "close_cash_session",
            "view_cash",
            "manage_cash_movements",
        ),
    ),
    "ACCOUNTANT": (
        "accountant",
        (
            "view_establishment",
            "manage_payments",
            "view_financial_reports",
            "view_payment",
            "view_refund",
            "view_receipt",
            "view_cash",
            "view_expense",
            "add_expense",
            "approve_expense",
            "pay_expense",
            "cancel_expense",
            "manage_expense_categories",
            "export_financial_reports",
            "view_financial_audit",
            "view_reports",
        ),
    ),
    "COACH": (
        "coach",
        (
            "view_establishment",
            "view_client",
            "manage_coaching",
            "manage_attendance",
            "view_attendance",
            "view_coachprofile",
            "manage_training_program",
            "manage_exercise_catalog",
            "assign_training_program",
            "manage_training_session",
            "register_training_session",
            "record_workout",
            "view_training_progress",
            "manage_training_progress",
            "view_nutrition_program",
            "manage_nutrition_program",
            "assign_nutrition_program",
            "manage_food_diary",
            "view_nutrition_progress",
            "manage_nutrition_review",
        ),
    ),
    "CLIENT": ("client", ()),
}

ROLE_LABELS = {
    "OWNER": "Propriétaire",
    "ADMIN": "Administrateur",
    "MANAGER": "Responsable",
    "RECEPTIONIST": "Réceptionniste",
    "CASHIER": "Caissier",
    "ACCOUNTANT": "Comptable",
    "COACH": "Coach",
    "CLIENT": "Client",
}

ROLE_ALIASES = {"RECEPTION": "RECEPTIONIST"}
ROLE_RANKS = {
    "OWNER": 0,
    "ADMIN": 1,
    "MANAGER": 2,
    "RECEPTIONIST": 3,
    "CASHIER": 3,
    "ACCOUNTANT": 3,
    "COACH": 3,
    "CLIENT": 4,
}


def canonical_role_code(value):
    code = str(value).strip().upper()
    code = ROLE_ALIASES.get(code, code)
    if code not in ROLE_GROUPS:
        raise ValueError(f"Rôle inconnu : {value}")
    return code


def role_group_name(role_code):
    return ROLE_GROUPS[canonical_role_code(role_code)][0]


def role_code_for_group(group_name):
    normalized_name = group_name.strip().lower()
    for role_code, (known_name, _) in ROLE_GROUPS.items():
        if known_name == normalized_name:
            return role_code
    return None


def ensure_role_groups(using="default", update_existing=False):
    available_permissions = Permission.objects.using(using).filter(
        content_type__app_label__in=(
            "organizations",
            "establishments",
            "clients",
            "subscriptions",
            "finance",
            "attendance",
            "inventory",
            "sales",
            "notifications",
            "training",
        )
    )
    groups = {}

    for role_code, (group_name, permission_codenames) in ROLE_GROUPS.items():
        group, created = Group.objects.db_manager(using).get_or_create(
            name=group_name
        )
        if created or update_existing:
            if permission_codenames == "__ALL__":
                permissions = available_permissions
            else:
                permissions = available_permissions.filter(
                    codename__in=permission_codenames
                )
            group.permissions.set(permissions)
        elif permission_codenames == "__ALL__":
            group.permissions.add(*available_permissions)
        else:
            group.permissions.add(
                *available_permissions.filter(
                    codename__in=permission_codenames
                )
            )
        if role_code == "MANAGER":
            group.permissions.remove(
                *group.permissions.filter(
                    codename__in=(
                        "view_financial_reports",
                        "export_financial_reports",
                        "view_financial_audit",
                    ),
                    content_type__app_label__in=("establishments", "finance"),
                )
            )
        groups[role_code] = group

    return groups
