"""Follow-ups for leads already in progress when FOLLOWUP_ALL_LEADS was introduced.

New leads get theirs when they start a request; this opens one for each request that is still open and has
no follow-up yet, so the Follow-ups list shows everyone mid-way right away. Nothing is sent to customers.
"""

from django.db import migrations


def open_leads(apps, schema_editor):
    FollowUp = apps.get_model("followups", "FollowUp")
    ReportRequest = apps.get_model("reports", "ReportRequest")
    waiting = ReportRequest.objects.filter(active_lock__isnull=False, followup__isnull=True).exclude(
        payment_links__status="paid"
    )
    FollowUp.objects.bulk_create(FollowUp(report_request_id=pk) for pk in waiting.values_list("pk", flat=True))


class Migration(migrations.Migration):
    dependencies = [
        ("followups", "0002_reminder_queued_status"),
        ("reports", "0006_alter_reportrequest_report_status"),
        ("payments", "0003_manual_payment"),
    ]

    operations = [migrations.RunPython(open_leads, migrations.RunPython.noop)]
