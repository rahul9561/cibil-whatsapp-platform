from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0003_manual_payment"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymentlink",
            name="method",
            field=models.CharField(
                blank=True,
                choices=[("upi", "UPI"), ("card", "Credit/Debit card"), ("netbanking", "Net banking")],
                max_length=12,
            ),
        ),
    ]
