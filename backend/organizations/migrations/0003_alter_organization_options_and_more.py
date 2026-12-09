
from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings
from django.utils.text import slugify


def populate_organization_slugs(apps, schema_editor):
    Organization = apps.get_model("organizations", "Organization")

    for organization in Organization.objects.all().iterator():
        if not organization.slug:
            organization.slug = (
                slugify(organization.name)
                or f"organization-{organization.pk}"
            )
            organization.save(update_fields=["slug"])


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0002_organizationsettings"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [

        migrations.AlterModelOptions(
            name="organization",
            options={
                "ordering": ["name"],
                "permissions": [
                    (
                        "manage_organization",
                        "Peut administrer l'organisation",
                    ),
                ],
            },
        ),

        migrations.AlterModelOptions(
            name="organizationsettings",
            options={},
        ),

        migrations.AddField(
            model_name="organization",
            name="slug",
            field=models.SlugField(
                blank=True,
                max_length=200,
            ),
        ),

        migrations.RunPython(
            populate_organization_slugs,
            migrations.RunPython.noop,
        ),

        migrations.AlterField(
            model_name="organization",
            name="owner",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="organizations",
                to=settings.AUTH_USER_MODEL,
            ),
        ),

        migrations.AddIndex(
            model_name="organization",
            index=models.Index(
                fields=["owner", "is_active"],
                name="organizatio_owner_i_01d693_idx",
            ),
        ),
    ]
