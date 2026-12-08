"""Before paying, the customer chooses UPI, card or net banking; the link shows only that method."""

import pytest
from django.core.cache import cache

from apps.conversations.models import ConversationState as S
from apps.followups.models import FollowUp
from apps.payments.gateway.mock import _link_key
from apps.payments.models import PaymentLinkStatus
from apps.reports.models import ReportRequest

from .test_alternate_mobile import fetched_mobiles, say, state, texts  # noqa: F401
from .test_no_otp_flow import run_to_report

pytestmark = pytest.mark.django_db
WA = "919800033332"


@pytest.fixture(autouse=True)
def pay_first(settings):
    settings.CREDIT_PROVIDER = "mock_no_otp"
    settings.PREFILL_BY_MOBILE = False
    settings.PAYMENT_BEFORE_REPORT = True
    settings.PAYMENT_METHOD_CHOICE = True


def active_link():
    return ReportRequest.objects.get().payment_links.get(status=PaymentLinkStatus.ACTIVE)


def gateway_method(link):
    return cache.get(_link_key(link.razorpay_link_id))["method"]


def test_asks_how_to_pay_then_sends_a_link_for_that_method():
    r = run_to_report(WA)
    assert "How would you like to pay?" in texts(r) and "https://rzp.example/" not in texts(r)
    assert r[-1]["buttons"] == ["pay_upi", "pay_card", "pay_netbanking"]
    assert state(WA) == S.AWAITING_PAYMENT
    req = ReportRequest.objects.get()
    assert not req.payment_links.exists()
    assert FollowUp.objects.get(report_request=req).reminders.count() == 3  # reminders start anyway

    shown = texts(say(WA, button="pay_upi"))
    assert "Pay ₹99 here" in shown and "https://rzp.example/" in shown
    link = active_link()
    assert link.method == "upi" and gateway_method(link) == "upi"


def test_choosing_another_method_replaces_the_link():
    run_to_report(WA)
    say(WA, button="pay_upi")
    upi = active_link()
    say(WA, "net banking")  # typed works too
    net = active_link()
    assert net.pk != upi.pk and net.method == "netbanking" and gateway_method(net) == "netbanking"
    upi.refresh_from_db()
    assert upi.status == PaymentLinkStatus.CANCELLED
    say(WA, button="pay_netbanking")  # same method again: same link
    assert active_link().pk == net.pk


def test_other_text_repeats_the_link_and_offers_the_other_methods():
    run_to_report(WA)
    assert "How would you like to pay?" in texts(say(WA, "ok"))  # no link yet: asked again
    say(WA, button="pay_card")
    r = say(WA, "link?")
    assert "Pay ₹99 here" in texts(r) and "another way" in texts(r)
    assert r[-1]["buttons"] == ["pay_upi", "pay_card", "pay_netbanking"]
    assert active_link().method == "card"


def test_staff_resend_keeps_the_customers_choice():
    from apps.accounts.models import Role
    from apps.core.testing.api import client_for

    run_to_report(WA)
    say(WA, button="pay_card")
    req = ReportRequest.objects.get()
    client, _ = client_for(Role.ADMIN)
    assert client.post(f"/api/v1/report-requests/{req.pk}/payment-links/resend").status_code == 200
    assert req.payment_links.count() == 1 and active_link().method == "card"


def test_razorpay_gets_only_the_chosen_method():
    from datetime import timedelta
    from unittest import mock

    from django.utils import timezone

    from apps.payments.gateway.razorpay_gateway import RazorpayGateway

    gw = RazorpayGateway.__new__(RazorpayGateway)
    gw.client = mock.Mock()
    gw.client.payment_link.create.return_value = {"id": "plink_x", "short_url": "https://rzp.io/x"}
    args = dict(
        reference_id="CR-X-1",
        amount_paise=9900,
        currency="INR",
        description="d",
        customer_phone="919800000000",
        expires_at=timezone.now() + timedelta(hours=1),
    )
    gw.create_payment_link(**args, method="upi")
    sent = gw.client.payment_link.create.call_args.args[0]
    assert sent["options"] == {
        "checkout": {"method": {"upi": True, "card": False, "netbanking": False, "wallet": False}}
    }
    gw.create_payment_link(**args)
    assert "options" not in gw.client.payment_link.create.call_args.args[0]
