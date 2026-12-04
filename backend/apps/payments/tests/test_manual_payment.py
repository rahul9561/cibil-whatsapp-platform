"""Payment received outside Razorpay, recorded by an admin."""

import pytest

from apps.accounts.models import Role
from apps.audit.models import AuditLog
from apps.core.testing.api import client_for, make_request
from apps.core.testing.factories import UserFactory
from apps.payments.gateway import get_payment_gateway
from apps.payments.gateway.mock import simulate_payment
from apps.payments.models import Payment, PaymentLinkStatus, PaymentStatus, RefundStatus
from apps.payments.services import RefundService
from apps.reports.models import DeliveryStatus, ReportRequest, ReportStatus

pytestmark = pytest.mark.django_db
UTR = "412345678901"


def mark_paid(client, req, method="upi", reference=UTR):
    return client.post(
        f"/api/v1/report-requests/{req.pk}/manual-payment",
        {"method": method, "reference": reference},
        content_type="application/json",
    )


@pytest.mark.parametrize("role", [Role.SUPER_ADMIN, Role.ADMIN])
def test_admins_record_a_payment_and_the_report_is_sent(role):
    req = make_request()
    online = req.payment_links.get()
    client, user = client_for(role)
    assert mark_paid(client, req).status_code == 200
    req.refresh_from_db()
    assert req.delivery_status == DeliveryStatus.SENT
    payment = Payment.objects.get()
    assert (payment.method, payment.reference, payment.recorded_by) == ("upi", UTR, user)
    assert payment.amount_paise == req.price_paise and payment.status == PaymentStatus.CAPTURED
    online.refresh_from_db()
    assert online.status == PaymentLinkStatus.CANCELLED  # can't be paid a second time
    assert get_payment_gateway().fetch_payment_link(online.razorpay_link_id).status == "cancelled"
    entry = AuditLog.objects.get(action="payment.recorded_manually")
    assert entry.actor == user and entry.changes["method"] == "upi"
    assert req.followup.status == "closed_paid"


def test_paid_first_request_is_generated_after_the_manual_payment(settings):
    from apps.conversations.tests.test_no_otp_flow import run_to_report

    settings.CREDIT_PROVIDER, settings.PREFILL_BY_MOBILE = "mock_no_otp", False
    settings.PAYMENT_BEFORE_REPORT = True
    run_to_report("919800044441")
    req = ReportRequest.objects.get()
    assert req.report_status == ReportStatus.AWAITING_PAYMENT
    client, _ = client_for(Role.ADMIN)
    assert mark_paid(client, req, "cash", "Received by Ravi").status_code == 200
    req.refresh_from_db()
    assert req.report_status == ReportStatus.GENERATED and req.delivery_status == DeliveryStatus.SENT


def test_not_twice_and_not_with_a_used_reference():
    client, _ = client_for(Role.ADMIN)
    first, second = make_request(wa_id="919811100011"), make_request(wa_id="919811100012", pan="PQRST6789K")
    assert mark_paid(client, first).status_code == 200
    assert mark_paid(client, first, reference="999").status_code == 409
    r = mark_paid(client, second)
    assert r.status_code == 409 and "already used" in r.json()["detail"]
    assert mark_paid(client, second, reference="  ").status_code == 400
    assert Payment.objects.count() == 1


def test_already_paid_online_is_not_recorded_again():
    req = make_request()
    simulate_payment(req.payment_links.get().razorpay_link_id)  # webhook not here yet
    client, _ = client_for(Role.ADMIN)
    r = mark_paid(client, req)
    assert r.status_code == 409 and "already paid online" in r.json()["detail"]
    req.refresh_from_db()
    assert req.delivery_status == DeliveryStatus.SENT
    assert not Payment.objects.get().is_manual


def test_refund_of_a_manual_payment_never_goes_to_razorpay(monkeypatch):
    from apps.payments.gateway.mock import MockPaymentGateway

    req = make_request()
    client, user = client_for(Role.ADMIN)
    mark_paid(client, req)

    def refuse(*a, **k):
        raise AssertionError("Razorpay must not be asked")

    monkeypatch.setattr(MockPaymentGateway, "create_refund", refuse)
    monkeypatch.setattr(MockPaymentGateway, "find_refund", refuse)
    payment = Payment.objects.get()
    refund = RefundService().request(payment.pk, amount_paise=9900, reason="x", by_user=user)
    RefundService().decide(refund.pk, approve=True, by_user=UserFactory())
    assert RefundService().process(refund.pk).status == RefundStatus.PROCESSED
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.REFUNDED
