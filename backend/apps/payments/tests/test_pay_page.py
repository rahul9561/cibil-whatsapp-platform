"""Our payment page: Razorpay Standard Checkout for an order, with the customer's number filled in."""

import json
from datetime import timedelta
from unittest import mock

import pytest
from django.test import Client
from freezegun import freeze_time

from apps.audit.models import AuditLog
from apps.core.testing.api import make_request
from apps.followups.models import FollowUpStatus
from apps.payments.gateway.mock import checkout_signature, simulate_payment
from apps.payments.gateway.razorpay_gateway import RazorpayGateway, checkout_signature_ok
from apps.payments.models import LinkKind, Payment, PaymentLinkStatus
from apps.payments.services import PaymentService
from apps.payments.tasks import reconcile_payment_links
from apps.reports.models import DeliveryStatus

from .test_webhooks import SECRET, post, webhook_secret  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def page_on(settings):
    settings.PAYMENT_PAGE = True
    settings.PUBLIC_BASE_URL = "https://reports.test"


def page_of(link):
    return Client().get(f"/api/pay/{link.page_token}")


def options_of(resp):
    html = resp.content.decode()
    start = html.index('id="checkout-options" type="application/json">') + len(
        'id="checkout-options" type="application/json">'
    )
    return json.loads(html[start : html.index("</script>", start)])


def finish(link, payment_id, signature=None):
    return Client(enforce_csrf_checks=True).post(
        f"/api/pay/{link.page_token}/done",
        json.dumps(
            {
                "razorpay_payment_id": payment_id,
                "razorpay_order_id": link.razorpay_link_id,
                "razorpay_signature": signature or checkout_signature(link.razorpay_link_id, payment_id),
            }
        ),
        content_type="application/json",
    )


def test_link_is_our_page_backed_by_an_order():
    link = make_request().payment_links.get()
    assert link.kind == LinkKind.PAGE and link.razorpay_link_id.startswith("order_mock_")
    assert link.short_url == f"https://reports.test/api/pay/{link.page_token}" and len(link.page_token) >= 32


def test_page_fills_in_and_locks_the_whatsapp_number():
    req = make_request(wa_id="919811122233")
    link = req.payment_links.get()
    resp = page_of(link)
    assert resp.status_code == 200 and "₹99" in resp.content.decode()
    opts = options_of(resp)
    assert opts["prefill"] == {"contact": "+919811122233"} and opts["readonly"] == {"contact": True}
    assert opts["order_id"] == link.razorpay_link_id and opts["amount"] == 9900 and "config" not in opts
    assert resp["Cache-Control"] == "no-store, private" and resp["Referrer-Policy"] == "no-referrer"
    assert Client().get("/api/pay/not-a-token").status_code == 404


def test_chosen_method_is_the_only_one_shown_and_old_page_leads_to_the_new_one():
    req = make_request()
    first = req.payment_links.get()
    upi = PaymentService().get_or_create_link(req.pk, method="upi")
    hidden = [h["method"] for h in options_of(page_of(upi))["config"]["display"]["hide"]]
    assert "upi" not in hidden and {"card", "netbanking", "wallet"} <= set(hidden)
    resp = page_of(first)
    assert resp.status_code == 302 and resp["Location"] == f"/api/pay/{upi.page_token}"


def test_paying_on_the_page_confirms_and_delivers():
    req = make_request()
    link = req.payment_links.get()
    payment_id = simulate_payment(link.razorpay_link_id)
    resp = finish(link, payment_id)
    assert resp.status_code == 200 and resp.json() == {"status": "paid"}
    link.refresh_from_db()
    req.refresh_from_db()
    assert link.status == PaymentLinkStatus.PAID and Payment.objects.get().razorpay_payment_id == payment_id
    assert req.delivery_status == DeliveryStatus.SENT and req.followup.status == FollowUpStatus.CLOSED_PAID
    assert "Payment received" in page_of(link).content.decode()
    assert finish(link, payment_id).json() == {"status": "paid"}  # again: nothing doubles
    assert Payment.objects.count() == 1


def test_a_forged_result_is_refused():
    link = make_request().payment_links.get()
    resp = finish(link, "pay_fake", signature="0" * 64)
    assert resp.status_code == 400
    link.refresh_from_db()
    assert link.status == PaymentLinkStatus.ACTIVE
    assert AuditLog.objects.filter(action="payment.checkout_signature_invalid").exists()


def test_signed_but_not_paid_at_razorpay_is_not_trusted():
    link = make_request().payment_links.get()
    assert finish(link, "pay_not_real").json() == {"status": "processing"}  # Razorpay has no such payment
    link.refresh_from_db()
    assert link.status == PaymentLinkStatus.ACTIVE


def test_order_paid_webhook_confirms(django_capture_on_commit_callbacks):
    req = make_request()
    link = req.payment_links.get()
    payment_id = simulate_payment(link.razorpay_link_id)
    body = {
        "event": "order.paid",
        "payload": {
            "order": {"entity": {"id": link.razorpay_link_id, "status": "paid", "amount": 9900}},
            "payment": {
                "entity": {"id": payment_id, "order_id": link.razorpay_link_id, "status": "captured"}
            },
        },
    }
    with django_capture_on_commit_callbacks(execute=True):
        assert post(Client(), body).status_code == 200
    link.refresh_from_db()
    req.refresh_from_db()
    assert link.status == PaymentLinkStatus.PAID and req.delivery_status == DeliveryStatus.SENT


def test_expired_page_stops_taking_payments():
    link = make_request().payment_links.get()
    with freeze_time(link.expires_at + timedelta(minutes=1)):
        assert "has expired" in page_of(link).content.decode()
        reconcile_payment_links()
    link.refresh_from_db()
    assert link.status == PaymentLinkStatus.EXPIRED


def test_without_a_public_address_payment_links_are_used(settings):
    settings.PUBLIC_BASE_URL = ""
    link = make_request().payment_links.get()
    assert link.kind == LinkKind.LINK and link.short_url.startswith("https://rzp.example/")


def test_razorpay_orders_and_checkout_signature(settings):
    settings.RAZORPAY_KEY_SECRET = "key_secret_test"
    client = mock.Mock()
    client.order.create.return_value = {"id": "order_1"}
    client.order.fetch.return_value = {
        "id": "order_1",
        "receipt": "CR-1-1",
        "status": "paid",
        "amount": 9900,
        "amount_paid": 9900,
        "currency": "INR",
    }
    client.order.payments.return_value = {"items": [{"id": "pay_1"}]}
    client.payment.fetch.return_value = {
        "id": "pay_1",
        "amount": 9900,
        "currency": "INR",
        "status": "captured",
        "method": "upi",
        "order_id": "order_1",
    }
    gw = RazorpayGateway(client=client)
    assert gw.create_order(receipt="CR-1-1", amount_paise=9900, currency="INR") == "order_1"
    assert client.order.create.call_args.args[0]["receipt"] == "CR-1-1"
    state = gw.fetch_order("order_1")
    assert state.status == "paid" and state.reference_id == "CR-1-1"
    assert [p.payment_id for p in state.payments] == ["pay_1"]

    import hashlib
    import hmac

    good = hmac.new(b"key_secret_test", b"order_1|pay_1", hashlib.sha256).hexdigest()
    assert gw.verify_payment_signature("order_1", "pay_1", good)
    assert not gw.verify_payment_signature("order_2", "pay_1", good)
    assert not checkout_signature_ok("order_1", "pay_1", good, "")
    gw.cancel_payment_link("order_1")  # orders can't be cancelled: nothing is called
    client.payment_link.cancel.assert_not_called()
