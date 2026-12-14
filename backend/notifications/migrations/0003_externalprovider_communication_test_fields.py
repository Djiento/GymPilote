from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0002_alter_notification_options"),
    ]

    operations = [
        migrations.AddField(
            model_name="externalprovider",
            name="encrypted_credentials",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="externalprovider",
            name="last_test_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="externalprovider",
            name="last_test_status",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name="externalprovider",
            name="last_test_message",
            field=models.CharField(blank=True, max_length=300),
        ),
        migrations.AddField(
            model_name="externalprovider",
            name="last_test_reference",
            field=models.CharField(blank=True, max_length=120),
        ),
    ]
