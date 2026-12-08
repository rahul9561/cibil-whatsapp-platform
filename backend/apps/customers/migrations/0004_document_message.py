import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("customers", "0003_customer_document"),
        ("messaging", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="customerdocument",
            name="kind",
            field=models.CharField(
                choices=[("pan_card", "PAN card"), ("other", "Photo or file")], max_length=20
            ),
        ),
        migrations.AddField(
            model_name="customerdocument",
            name="message",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="attachment",
                to="messaging.messagelog",
            ),
        ),
    ]
