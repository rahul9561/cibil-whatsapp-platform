"""Payment first: the bureau is asked for the report only after the payment is verified."""

from datetime import timedelta

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.audit.models import AuditLog
from apps.conversations.models import ConversationState as S
from apps.core.integrations import PermanentError
from apps.core.testing.factories import CustomerFactory, UserFactory
from apps.messaging.gateway.mock import outbox
from apps.messaging.models import MessageLog
from apps.payments.gateway.mock import simulate_payment
from apps.payments.models import PaymentLinkStatus, PaymentStatus, Refund, RefundStatus
from apps.payments.services import RefundService
from apps.payments.tasks import after_paid, confirm_payment_task
from apps.reports.maintenance import expire_stale_requests
from apps.reports.models import DeliveryStatus, ReportRequest, ReportStatus
from apps.reports.services import NotPaid, ReportService

from .test_alternate_mobile import fetched_mobiles, say, state, texts  # noqa: F401
from .test_no_otp_flow import run_to_report

pytestmark = pytest.mark.django_db
WA = "919800033331"


@pytest.fixture(autouse=True)
def pay_first(settings):
    settings.CREDIT_PROVIDER = "mock_no_otp"
    settings.PREFILL_BY_MOBILE = False
    settings.PAYMENT_BEFORE_REPORT = True
    settings.PAYMENT_METHOD_CHOICE = False  # link straight away; the method question: test_pay_method.py


def pay(req=None):
    req = req or ReportRequest.objects.get()
    link = req.payment_links.get(status=PaymentLinkStatus.ACTIVE)
    simulate_payment(link.razorpay_link_id)
    confirm_payment_task(link.razorpay_link_id)
    req.refresh_from_db()
    return req


def sent_text():
    return " || ".join(m.get("body", "") for m in outbox())


def test_payment_comes_before_the_report(fetched_mobiles):  # noqa: F811
    r = run_to_report(WA)
    shown = texts(r)
    assert "The report fee is ₹99" in shown and "https://rzp.example/" in shown
    assert "is ready" not in shown and "fetching" not in shown
    req = ReportRequest.objects.get()
    assert req.report_status == ReportStatus.AWAITING_PAYMENT and state(WA) == S.AWAITING_PAYMENT
    assert fetched_mobiles == [] and not hasattr(req, "document")  # nothing pulled from the bureau yet
    assert req.consent.consent_text_version.endswith("-direct-prepaid")

    assert "Pay ₹99 here" in texts(say(WA, "link?"))  # asking again repeats the same link
    assert req.payment_links.count() == 1

    req = pay()
    assert fetched_mobiles == [WA]
    assert req.report_status == ReportStatus.GENERATED and req.delivery_status == DeliveryStatus.SENT
    assert state(WA) == S.DELIVERED
    assert "We've received your payment" in sent_text()
    assert sum(m["kind"] == "document" for m in outbox()) == 1


def test_consent_says_payment_comes_first():
    say(WA, "hi")
    say(WA, "Vishal Rathore")
    say(WA, "ABCDE1234F")
    say(WA, button="male")
    consent = texts(say(WA, button="confirm"))
    assert "You pay the report fee of ₹99 first" in consent and "refunded" in consent
    assert "only after your report is ready" not in consent


def test_with_prefill_the_customer_pays_after_confirming(settings, fetched_mobiles):  # noqa: F811
    settings.PREFILL_BY_MOBILE = True
    say(WA, "hi")
    say(WA, button="agree")
    assert "https://rzp.example/" in texts(say(WA, button="confirm"))
    assert fetched_mobiles == []
    assert pay().delivery_status == DeliveryStatus.SENT


def test_same_payment_reported_twice_delivers_once(fetched_mobiles):  # noqa: F811
    run_to_report(WA)
    req = pay()
    after_paid(req.payment_links.get())
    assert fetched_mobiles == [WA] and not Refund.objects.exists()
    assert sum(m["kind"] == "document" for m in outbox()) == 1


def test_unpaid_request_can_never_be_fetched(fetched_mobiles):  # noqa: F811
    run_to_report(WA)
    req = ReportRequest.objects.get()
    with pytest.raises(NotPaid):
        ReportService().fetch_report(req.pk)
    ReportRequest.objects.filter(pk=req.pk).update(report_status=ReportStatus.CONSENTED)
    with pytest.raises(NotPaid):
        ReportService().fetch_report(req.pk)
    assert fetched_mobiles == []


@pytest.mark.parametrize(
    ("pan", "status", "message"),
    [
        ("NOHIT0000N", ReportStatus.NO_HIT, "no credit history"),
        ("REJEC0000R", ReportStatus.FAILED, "couldn't get your credit report"),
    ],
)
def test_paid_but_no_report_opens_a_refund_for_staff(pan, status, message):
    run_to_report(WA, pan=pan)
    req = pay()
    assert req.report_status == status
    refund = Refund.objects.get()
    assert (refund.status, refund.amount_paise, refund.requested_by) == (RefundStatus.REQUESTED, 9900, None)
    assert refund.payment.status == PaymentStatus.CAPTURED  # no money moves without approval
    told = sent_text()
    assert message in told and "refund your payment of ₹99" in told and "not been charged" not in told
    after_paid(req.payment_links.get())  # repeated webhook
    assert Refund.objects.count() == 1

    staff = UserFactory()
    RefundService().decide(refund.pk, approve=True, by_user=staff)
    assert RefundService().process(refund.pk).status == RefundStatus.PROCESSED
    assert "HI" in told and "fee" in texts(run_to_report(WA, pan="ABCDE1234F"))  # free to start again


def test_misuse_guard_refuses_before_taking_money():
    run_to_report("919800033332", pan="PQRST6789K")
    pay()
    r = run_to_report(WA, pan="PQRST6789K")
    assert "recently used for another report" in texts(r) and state(WA) == S.REPORT_FAILED
    blocked = ReportRequest.objects.get(failure_code="pan_used_by_other_number")
    assert not blocked.payment_links.exists()


def test_paying_after_cancelling_opens_a_refund():
    run_to_report(WA)
    req = ReportRequest.objects.get()
    link = req.payment_links.get()
    simulate_payment(link.razorpay_link_id)  # paid at Razorpay, webhook not here yet
    say(WA, "CANCEL")
    req.refresh_from_db()
    assert req.report_status == ReportStatus.CANCELLED
    confirm_payment_task(link.razorpay_link_id)
    assert Refund.objects.get().amount_paise == 9900


def test_unpaid_can_be_reset_and_paid_cannot(monkeypatch):
    run_to_report(WA)
    assert "has been reset" in texts(say(WA, "RESET"))
    run_to_report(WA)
    req = ReportRequest.objects.get(active_lock__isnull=False)
    monkeypatch.setattr("apps.reports.tasks.fetch_report_task.delay", lambda *a: None)  # fetch task lost
    pay(req)
    assert req.report_status == ReportStatus.AWAITING_PAYMENT
    assert "can't be cancelled" in texts(say(WA, "RESET"))
    req.customer.refresh_from_db()
    assert req.customer.pan  # details kept: the paid report needs them


def test_lost_fetch_after_payment_is_restarted(monkeypatch):
    run_to_report(WA)
    with monkeypatch.context() as m:
        m.setattr("apps.reports.tasks.fetch_report_task.delay", lambda *a: None)
        req = pay()
    assert expire_stale_requests()["fetch_restarted"] == 0  # just paid: give the task time
    with freeze_time(timezone.now() + timedelta(minutes=15)):
        assert expire_stale_requests()["fetch_restarted"] == 1
    req.refresh_from_db()
    assert req.delivery_status == DeliveryStatus.SENT


def test_never_paid_expires_and_frees_the_customer():
    run_to_report(WA)
    with freeze_time(timezone.now() + timedelta(days=8)):
        assert expire_stale_requests()["unpaid_expired"] == 1
    req = ReportRequest.objects.get()
    assert req.report_status == ReportStatus.EXPIRED and not req.is_open


def test_waiting_for_payment_is_not_treated_as_abandoned():
    run_to_report(WA)
    with freeze_time(timezone.now() + timedelta(hours=5)):
        assert expire_stale_requests()["abandoned"] == 0


def test_reminder_outside_the_window_never_claims_the_report_is_ready(settings):
    from apps.payments.services import PaymentService

    run_to_report(WA)
    link = ReportRequest.objects.get().payment_links.get()
    with freeze_time(timezone.now() + timedelta(hours=30)):
        PaymentService().send_link(link)
    assert (
        MessageLog.objects.order_by("-created_at").first().template_name
        == settings.WHATSAPP_TEMPLATES["payment_reminder"]
    )


def test_provider_with_its_own_otp_keeps_report_first(settings):
    settings.CREDIT_PROVIDER = "mock"
    req, _ = ReportService().start_request(CustomerFactory())
    assert not ReportService().pays_first(req)


def test_gateway_down_then_customer_asks_again(monkeypatch):
    from apps.payments.gateway.mock import MockPaymentGateway

    def down(self, **kw):
        raise PermanentError("gateway refused", code="gateway_error")

    with monkeypatch.context() as m:
        m.setattr(MockPaymentGateway, "create_payment_link", down)
        with pytest.raises(PermanentError):  # the task fails (eager mode re-raises)
            run_to_report(WA)
    assert state(WA) == S.AWAITING_PAYMENT
    assert "https://rzp.example/" in texts(say(WA, "link bhejo"))
    assert AuditLog.objects.filter(action="payment_link.failed").count() == 1
