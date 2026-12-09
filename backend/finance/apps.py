from django.apps import AppConfig
from django.db.models.signals import post_migrate, post_save


DEFAULT_EXPENSE_CATEGORIES = (
    ("RENT", "Loyer"),
    ("ELECTRICITY", "Électricité"),
    ("WATER", "Eau"),
    ("INTERNET", "Internet"),
    ("SALARIES", "Salaires"),
    ("MAINTENANCE", "Entretien"),
    ("REPAIRS", "Réparation"),
    ("SPORT_EQUIPMENT", "Matériel sportif"),
    ("SUPPLIES", "Fournitures"),
    ("MARKETING", "Marketing"),
    ("TRANSPORT", "Transport"),
    ("CLEANING", "Nettoyage"),
    ("OTHER", "Autres"),
)


def create_default_expense_categories(sender, instance, created, using, **kwargs):
    if not created:
        return
    from .models import ExpenseCategory

    manager = ExpenseCategory.objects.using(using)
    for code, name in DEFAULT_EXPENSE_CATEGORIES:
        manager.get_or_create(
            organization_id=instance.pk,
            code=code,
            defaults={"name": name, "is_active": True},
        )


def ensure_default_payment_methods(sender, using, **kwargs):
    """Restore reference methods after test flushes and keep fresh installs complete."""
    from .models import PaymentMethod

    methods = (
        ("CASH", "Espèces", False),
        ("MTN_MOMO", "MTN Mobile Money", True),
        ("MOOV_MONEY", "Moov Money", True),
        ("CARD", "Carte bancaire", True),
        ("CHECK", "Chèque", True),
        ("BANK_TRANSFER", "Virement bancaire", True),
    )
    manager = PaymentMethod.objects.using(using)
    for code, name, requires_reference in methods:
        manager.get_or_create(
            code=code,
            defaults={
                "name": name,
                "is_active": True,
                "requires_reference": requires_reference,
            },
        )


class FinanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "finance"

    def ready(self):
        from organizations.models import Organization

        post_migrate.connect(
            ensure_default_payment_methods,
            sender=self,
            dispatch_uid="finance.ensure_default_payment_methods",
        )

        post_save.connect(
            create_default_expense_categories,
            sender=Organization,
            dispatch_uid="finance.create_default_expense_categories",
        )
