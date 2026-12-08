"""Every lead is followed up: a follow-up opens when the customer starts, not only once a link is sent."""

from datetime import timedelta

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.accounts.models import Role
from apps.core.testing.api import client_for, make_request
from apps.followups.models import FollowUp, FollowUpStatus, ReminderStatus
from apps.followups.tasks import escalate_overdue_followups
from apps.payments.tasks import create_payment_link_task
from apps.reports.maintenance import expire_stale_requests
from apps.reports.models import ReportStatus
from apps.reports.services import ReportService

pytestmark = pytest.mark.django_db


def test_a_new_lead_gets_a_follow_up_without_reminders():
    req = make_request(generated=False)
    fu = FollowUp.objects.get(report_request=req)
    assert fu.status == FollowUpStatus.OPEN and not fu.reminders.exists() and fu.next_reminder_at is None


def test_switched_off_only_payment_links_open_one(settings):
    settings.FOLLOWUP_ALL_LEADS = False
    req = make_request(generated=False)
    assert not FollowUp.objects.filter(report_request=req).exists()


def test_payment_link_adds_the_reminders_to_the_lead_follow_up():
    req = make_request()  # started (lead), then generated and a link sent
    fu = FollowUp.objects.get(report_request=req)
    assert [r.status for r in fu.reminders.all()] == [ReminderStatus.SCHEDULED] * 3
    assert fu.next_reminder_at is not None
    create_payment_link_task.apply(args=[str(req.pk)])  # again: nothing doubles
    assert fu.reminders.count() == 3


def test_a_lead_closed_by_staff_reopens_when_the_customer_comes_back_to_pay():
    req = make_request(generated=False)
    fu = FollowUp.objects.get(report_request=req)
    fu.status, fu.closed_at, fu.close_reason = FollowUpStatus.CLOSED_LOST, timezone.now(), "No answer"
    fu.save()
    svc = ReportService()
    from apps.core.testing.factories import CONSENT_TEXT

    svc.record_consent(req.pk, text_version="v1", text=CONSENT_TEXT)
    svc.initiate_otp(req.pk)
    svc.verify_otp(req.pk, "123456")
    from apps.reports.tasks import fetch_report_task

    fetch_report_task.apply(args=[str(req.pk)])
    create_payment_link_task.apply(args=[str(req.pk)])
    fu.refresh_from_db()
    assert fu.is_open and fu.closed_at is None and fu.reminders.count() == 3


def test_an_abandoned_lead_stays_open_and_a_new_request_replaces_it():
    with freeze_time("2026-12-01 10:00:00+05:30") as clock:
        req = make_request(generated=False)
        clock.tick(timedelta(hours=3))
        expire_stale_requests()
        req.refresh_from_db()
        assert req.report_status == ReportStatus.EXPIRED
        old = FollowUp.objects.get(report_request=req)
        assert old.is_open  # staff can still call them

        new, created = ReportService().start_request(req.customer)
        assert created
        old.refresh_from_db()
        assert old.status == FollowUpStatus.CLOSED_MANUAL and new.public_ref in old.close_reason
        assert FollowUp.objects.get(report_request=new).is_open


def test_leads_are_not_escalated_but_unpaid_links_are(settings):
    with freeze_time("2026-12-01 10:00:00+05:30") as clock:
        lead = make_request(generated=False, wa_id="919800011111")
        unpaid = make_request(wa_id="919800022222")
        clock.tick(timedelta(hours=settings.FOLLOWUP_ESCALATE_AFTER_HOURS + 1))
        assert escalate_overdue_followups() == 1
        assert FollowUp.objects.get(report_request=unpaid).status == FollowUpStatus.ESCALATED
        assert FollowUp.objects.get(report_request=lead).status == FollowUpStatus.OPEN


def test_list_shows_the_stage_and_filters_by_it():
    lead = make_request(generated=False, wa_id="919800011111")
    unpaid = make_request(wa_id="919800022222")
    client, _ = client_for(Role.ADMIN)
    rows = {r["report_ref"]: r for r in client.get("/api/v1/follow-ups").json()["results"]}
    assert rows[lead.public_ref]["stage"] == "lead"
    assert rows[lead.public_ref]["report_status"] == ReportStatus.DRAFT
    assert rows[unpaid.public_ref]["stage"] == "payment"
    only_leads = client.get("/api/v1/follow-ups?stage=lead").json()["results"]
    assert [r["report_ref"] for r in only_leads] == [lead.public_ref]
    detail = client.get(f"/api/v1/follow-ups/{rows[unpaid.public_ref]['id']}").json()
    assert detail["stage"] == "payment"


def test_resending_a_link_for_a_lead_says_why_not():
    lead = make_request(generated=False)
    client, _ = client_for(Role.ADMIN)
    r = client.post(f"/api/v1/report-requests/{lead.pk}/payment-links/resend")
    assert r.status_code == 409 and "hasn't finished their details" in r.json()["detail"]
    assert not lead.payment_links.exists()


def test_search_by_the_customers_exact_number_finds_open_and_closed():
    mine = make_request(generated=False, wa_id="919800011111")
    other = make_request(generated=False, wa_id="919800022222")
    fu = FollowUp.objects.get(report_request=mine)
    fu.status, fu.closed_at, fu.close_reason = FollowUpStatus.CLOSED_LOST, timezone.now(), "No answer"
    fu.save()
    client, _ = client_for(Role.ADMIN)
    for typed in ("98000 11111", "+91 98000-11111", "919800011111"):
        refs = [r["report_ref"] for r in client.get("/api/v1/follow-ups", {"phone": typed}).json()["results"]]
        assert refs == [mine.public_ref], typed
    assert client.get("/api/v1/follow-ups", {"phone": "9800099999"}).json()["results"] == []
    assert other.public_ref in [r["report_ref"] for r in client.get("/api/v1/follow-ups").json()["results"]]
