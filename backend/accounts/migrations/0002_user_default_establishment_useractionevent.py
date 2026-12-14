# Generated manually for phase 1 user administration.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
        ("establishments", "0005_alter_establishment_options_establishmentmembership_and_more"),
        ("organizations", "0005_remove_organization_organizatio_slug_048085_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="default_establishment",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="default_for_users",
                to="establishments.establishment",
            ),
        ),
        migrations.CreateModel(
            name="UserActionEvent",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[
                    ("ACCOUNT_CREATED", "Compte créé"),
                    ("ACCOUNT_UPDATED", "Informations modifiées"),
                    ("ACCOUNT_ACTIVATED", "Compte activé"),
                    ("ACCOUNT_DEACTIVATED", "Compte désactivé"),
                    ("INVITATION_SENT", "Invitation envoyée"),
                    ("INVITATION_RESENT", "Invitation renvoyée"),
                    ("INVITATION_ACCEPTED", "Invitation acceptée"),
                    ("INVITATION_REVOKED", "Invitation révoquée"),
                    ("MEMBERSHIP_ADDED", "Affectation ajoutée"),
                    ("MEMBERSHIP_UPDATED", "Affectation modifiée"),
                    ("MEMBERSHIP_REMOVED", "Affectation retirée"),
                    ("DEFAULT_ESTABLISHMENT_UPDATED", "Établissement par défaut modifié"),
                ], db_index=True, max_length=40)),
                ("context", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="performed_user_action_events", to=settings.AUTH_USER_MODEL)),
                ("establishment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="user_action_events", to="establishments.establishment")),
                ("organization", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="user_action_events", to="organizations.organization")),
                ("target_user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="user_action_events", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-created_at", "-id"],
                "indexes": [
                    models.Index(fields=["organization", "-created_at"], name="accounts_us_organiz_9d7d0d_idx"),
                    models.Index(fields=["target_user", "-created_at"], name="accounts_us_target__a8df2c_idx"),
                ],
            },
        ),
    ]
