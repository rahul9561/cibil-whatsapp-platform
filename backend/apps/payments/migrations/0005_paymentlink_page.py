from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0004_paymentlink_method"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymentlink",
            name="kind",
            field=models.CharField(
                choices=[("link", "Razorpay Payment Link"), ("page", "Our payment page (Razorpay Order)")],
                default="link",
                max_length=8,
            ),
        ),
        migrations.AddField(
            model_name="paymentlink",
            name="page_token",
            field=models.CharField(blank=True, max_length=64, null=True, unique=True),
        ),
    ]
