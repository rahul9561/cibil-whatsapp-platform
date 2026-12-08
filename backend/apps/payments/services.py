"""Payment links and payment confirmation (ARCHITECTURE §6.1).

Rules:
- A link is created only for a payable request (waiting for payment, or report GENERATED), reusing the open
  link when it is still valid.
- A payment is accepted only after re-fetching the link from the gateway and checking reference, status,
  currency and amount. A webhook body on its own is never trusted.
- Everything is idempotent: confirming twice, or re-running after a crash, changes nothing.
"""

import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit import service as audit
from apps.audit.models import ActorType
from apps.conversations.i18n import copy_for
from apps.core.integrations import PermanentError
from apps.messaging.services import MessagingService
from apps.reports.models import PAYABLE_STATUSES, ReportRequest, ReportStatus

from .gateway import get_payment_gateway
from .models import (
    MANUAL_PREFIX,
    LinkKind,
    ManualMethod,
    Payment,
    PaymentLink,
    PaymentLinkStatus,
    PaymentStatus,
    Refund,
)

# Don't hand a customer a link that dies before they can reasonably pay.
MIN_REMAINING_VALIDITY = timedelta(hours=1)


class NotPayable(PermanentError):
    def __init__(self, reason: str):
        super().__init__(f"report request is not payable: {reason}", code=f"not_payable_{reason}")


class LinkLookupFailed(PermanentError):
    """The gateway refused to tell us about a link (unknown link, wrong keys). Keeps the original code."""

    def __init__(self, cause: PermanentError):
        super().__init__(f"payment link lookup failed: {cause}", code=cause.code)


class PaymentMismatch(PermanentError):
    def __init__(self, reason: str):
        super().__init__(f"gateway payment does not match our link: {reason}", code="payment_mismatch")


def format_rupees(paise: int) -> str:
    return f"₹{paise // 100}" if paise % 100 == 0 else f"₹{paise / 100:.2f}"


def page_enabled() -> bool:
    """Our own payment page needs its public address; without it, Razorpay Payment Links are used."""
    return bool(settings.PAYMENT_PAGE and settings.PUBLIC_BASE_URL)


def page_url(token: str) -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/pay/{token}"


class PaymentService:
    def __init__(self, gateway=None, messaging: MessagingService | None = None):
        self.gw = gateway or get_payment_gateway()
        self._messaging = messaging

    @property
    def messaging(self) -> MessagingService:
        if self._messaging is None:
            self._messaging = MessagingService()
        return self._messaging

    # -- links -------------------------------------------------------------------------------------

    def get_or_create_link(self, report_request_id, *, created_by=None, method=None) -> PaymentLink:
        """The request's open link, or a new one. `method` (the customer's choice, "" = every method):
        an open link for another method is cancelled and replaced. None reuses whatever link is open."""
        to_cancel = None
        with transaction.atomic():
            req = ReportRequest.objects.select_for_update().get(pk=report_request_id)
            if req.report_status not in PAYABLE_STATUSES:
                raise NotPayable(req.report_status)
            if req.payment_links.filter(status=PaymentLinkStatus.PAID).exists():
                raise NotPayable("already_paid")
            link = req.payment_links.filter(
                status__in=[PaymentLinkStatus.PENDING, PaymentLinkStatus.ACTIVE]
            ).first()
            now = timezone.now()
            if link and method is not None and link.method != method:  # customer chose another method
                link.status = PaymentLinkStatus.CANCELLED
                link.save(update_fields=["status"])
                to_cancel, link = link.razorpay_link_id, None
            if link and link.status == PaymentLinkStatus.ACTIVE:
                if link.expires_at is None or link.expires_at - now > MIN_REMAINING_VALIDITY:
                    return link  # reuse the valid link
                link.status = PaymentLinkStatus.CANCELLED  # about to expire: replace it
                link.save(update_fields=["status"])
                to_cancel, link = link.razorpay_link_id, None
            if link is None:
                attempt = (req.payment_links.aggregate(m=Max("attempt"))["m"] or 0) + 1
                page = page_enabled()
                link = PaymentLink.objects.create(
                    kind=LinkKind.PAGE if page else LinkKind.LINK,
                    page_token=secrets.token_urlsafe(24) if page else None,
                    report_request=req,
                    attempt=attempt,
                    reference_id=f"{req.public_ref}-{attempt}",
                    amount_paise=req.price_paise,
                    currency=req.currency,
                    method=method or "",
                    created_by=created_by,
                    expires_at=now + timedelta(hours=settings.PAYMENT_LINK_EXPIRY_HOURS),
                )
        if to_cancel:
            self.gw.cancel_payment_link(to_cancel)
        return self._create_at_gateway(link)

    def _create_order(self, link: PaymentLink) -> PaymentLink:
        """Our payment page: a Razorpay order, paid through Standard Checkout on /api/pay/<token>."""
        try:
            order_id = self.gw.create_order(
                receipt=link.reference_id, amount_paise=link.amount_paise, currency=link.currency
            )
        except PermanentError as exc:
            link.status = PaymentLinkStatus.FAILED
            link.save(update_fields=["status"])
            audit.record(
                "payment_link.failed", actor_type=ActorType.SYSTEM, obj=link, changes={"code": exc.code}
            )
            raise
        link.razorpay_link_id, link.short_url = order_id, page_url(link.page_token)
        link.status = PaymentLinkStatus.ACTIVE
        link.save(update_fields=["razorpay_link_id", "short_url", "status"])
        audit.record(
            "payment_link.created",
            actor_type=ActorType.SYSTEM,
            obj=link,
            changes={
                "reference_id": link.reference_id,
                "amount_paise": link.amount_paise,
                "method": link.method or "any",
                "kind": link.kind,
                "created_by": str(link.created_by_id or "system"),
            },
        )
        return link

    def gateway_state(self, link: PaymentLink):
        if link.kind == LinkKind.PAGE:
            return self.gw.fetch_order(link.razorpay_link_id)
        return self.gw.fetch_payment_link(link.razorpay_link_id)

    def _create_at_gateway(self, link: PaymentLink) -> PaymentLink:
        """PENDING -> ACTIVE. Safe to retry: the gateway call is idempotent on reference_id."""
        req = link.report_request
        if link.kind == LinkKind.PAGE:
            return self._create_order(link)
        try:
            created = self.gw.create_payment_link(
                reference_id=link.reference_id,
                amount_paise=link.amount_paise,
                currency=link.currency,
                description=f"Credit report {req.public_ref}",
                customer_phone=req.customer.wa_id,
                expires_at=link.expires_at,
                method=link.method,
            )
        except PermanentError as exc:
            link.status = PaymentLinkStatus.FAILED
            link.save(update_fields=["status"])
            audit.record(
                "payment_link.failed", actor_type=ActorType.SYSTEM, obj=link, changes={"code": exc.code}
            )
            raise
        link.razorpay_link_id, link.short_url = created.link_id, created.short_url
        link.status = PaymentLinkStatus.ACTIVE
        link.save(update_fields=["razorpay_link_id", "short_url", "status"])
        audit.record(
            "payment_link.created",
            actor_type=ActorType.SYSTEM,
            obj=link,
            changes={
                "reference_id": link.reference_id,
                "amount_paise": link.amount_paise,
                "method": link.method or "any",
                "created_by": str(link.created_by_id or "system"),
            },
        )
        return link

    def send_link(self, link: PaymentLink, *, sent_by=None, is_reminder=False):
        """Send (or resend) the link on WhatsApp. Each send has its own idempotency key."""
        req = link.report_request
        amount = format_rupees(link.amount_paise)
        t = copy_for(req.customer.language)
        pay_first = req.report_status == ReportStatus.AWAITING_PAYMENT
        text = t.PAY_FIRST_LINK if pay_first else t.PAYMENT_LINK_TEXT
        msg = self.messaging.send(
            req.customer,
            text=text.format(ref=req.public_ref, amount=amount, url=link.short_url),
            # The payment_link template says the report is ready, so it is only used when that is true.
            template_key="payment_reminder" if is_reminder or pay_first else "payment_link",
            template_params=[req.public_ref, amount, link.short_url],
            idempotency_key=f"paylink:{link.pk}:{link.sent_count + 1}",
            related_request=req,
            sent_by=sent_by,
            is_reminder=is_reminder,
        )
        PaymentLink.objects.filter(pk=link.pk).update(
            sent_count=link.sent_count + 1, last_sent_at=timezone.now()
        )
        link.refresh_from_db()
        return msg

    def sync_link(self, razorpay_link_id: str) -> PaymentLink | None:
        """Used by webhooks and reconciliation. Returns None if the link is not ours."""
        link = PaymentLink.objects.filter(razorpay_link_id=razorpay_link_id).first()
        if link is None:
            return None
        if link.status == PaymentLinkStatus.PAID:
            return link
        try:
            state = self.gateway_state(link)
        except PermanentError as exc:
            raise LinkLookupFailed(exc) from exc
        if state.status == "paid":
            return self.confirm_link_payment(razorpay_link_id)
        final = {"expired": PaymentLinkStatus.EXPIRED, "cancelled": PaymentLinkStatus.CANCELLED}.get(
            state.status
        )
        if link.kind == LinkKind.PAGE and link.expires_at and link.expires_at < timezone.now():
            final = final or PaymentLinkStatus.EXPIRED  # orders don't expire; our page stops taking payments
        if final and link.status != final:
            with transaction.atomic():
                link = PaymentLink.objects.select_for_update().get(pk=link.pk)
                if link.status != PaymentLinkStatus.PAID:
                    previous = link.status
                    link.status = final
                    link.save(update_fields=["status"])
                    audit.record(
                        "payment_link.synced",
                        actor_type=ActorType.SYSTEM,
                        obj=link,
                        changes={"from": previous, "to": final},
                    )
        return link

    # -- confirmation ------------------------------------------------------------------------------

    def confirm_link_payment(self, razorpay_link_id: str) -> PaymentLink:
        """Verify with the gateway and record the payment. Returns the link (status PAID if verified)."""
        link = PaymentLink.objects.select_related("report_request").get(razorpay_link_id=razorpay_link_id)
        if link.status == PaymentLinkStatus.PAID:
            return link
        state = self.gateway_state(link)  # authoritative, outside any DB lock
        if state.status != "paid":
            return link  # nothing to do yet (e.g. partially_paid, created)

        captured = [p for p in state.payments if p.status == "captured"]
        problems = []
        if state.reference_id != link.reference_id:
            problems.append("reference_id")
        if state.currency != link.currency or any(p.currency != link.currency for p in captured):
            problems.append("currency")
        # Razorpay's "customer fee bearer" setting adds its fee on top: the customer pays e.g. ₹99.48 for a
        # ₹99 link and Razorpay keeps ₹0.48. The fee comes from Razorpay's own payment record, so the
        # price is checked against the amount either with or without it - never against what was typed.
        gross = sum(p.amount_paise for p in captured)
        net = sum(p.amount_paise - p.fee_paise for p in captured)
        customer_paid_fee = gross != link.amount_paise and net == link.amount_paise
        if state.amount_paise != link.amount_paise or link.amount_paise not in (gross, net):
            problems.append("amount")
        if problems:
            audit.record(
                "payment.mismatch",
                actor_type=ActorType.SYSTEM,
                obj=link,
                changes={
                    "problems": problems,
                    "gateway_status": state.status,
                    "gateway_amount_paid": state.amount_paid_paise,
                },
            )
            raise PaymentMismatch(",".join(problems))

        with transaction.atomic():
            link = PaymentLink.objects.select_for_update().get(pk=link.pk)
            if link.status == PaymentLinkStatus.PAID:
                return link
            for p in captured:
                Payment.objects.get_or_create(
                    razorpay_payment_id=p.payment_id,
                    defaults={
                        "payment_link": link,
                        # What we receive for the report (the price): revenue and refunds use ₹99, not ₹99.48.
                        "amount_paise": p.amount_paise - p.fee_paise if customer_paid_fee else p.amount_paise,
                        "currency": p.currency,
                        "method": p.method,
                        "razorpay_order_id": p.order_id,
                        "status": PaymentStatus.CAPTURED,
                        "captured_at": timezone.now(),
                    },
                )
            duplicate = link.report_request.payment_links.filter(status=PaymentLinkStatus.PAID).exists()
            link.status, link.paid_at = PaymentLinkStatus.PAID, timezone.now()
            link.save(update_fields=["status", "paid_at"])
            audit.record(
                "payment.captured",
                actor_type=ActorType.SYSTEM,
                obj=link,
                changes={
                    "amount_paise": link.amount_paise,
                    "payments": [p.payment_id for p in captured],
                    "customer_paid_gateway_fee_paise": gross - net if customer_paid_fee else 0,
                },
            )
            if duplicate:
                # Customer paid two links for one report: record it and flag for a refund, don't hide it.
                audit.record(
                    "payment.duplicate",
                    actor_type=ActorType.SYSTEM,
                    obj=link,
                    changes={"report_request": link.report_request.public_ref},
                )
        return link

    def record_manual_payment(
        self, report_request_id, *, method: str, reference: str, by_user
    ) -> PaymentLink:
        """An admin confirms money received outside Razorpay (cash, UPI, bank transfer). Recorded like any
        other payment, so revenue, refunds and delivery work the same. Open Razorpay links are closed first so
        the customer can't pay twice; if one is already paid, that payment is returned instead."""
        reference = reference.strip()
        req = ReportRequest.objects.get(pk=report_request_id)
        if req.report_status not in PAYABLE_STATUSES:
            raise NotPayable(req.report_status)
        # Cash has no unique number ("received by ..."); a UTR or transfer number can only be used once.
        if method != ManualMethod.CASH and Payment.objects.filter(reference__iexact=reference).exists():
            raise NotPayable("reference_already_used")
        for open_link in req.payment_links.filter(status=PaymentLinkStatus.ACTIVE):
            try:
                synced = self.sync_link(open_link.razorpay_link_id)
            except LinkLookupFailed as exc:
                if exc.code != "link_not_found":  # unknown to Razorpay: it can't be paid
                    raise
                continue
            if synced.status == PaymentLinkStatus.PAID:
                return synced
            self.gw.cancel_payment_link(open_link.razorpay_link_id)

        now = timezone.now()
        with transaction.atomic():
            req = ReportRequest.objects.select_for_update().get(pk=report_request_id)
            if req.report_status not in PAYABLE_STATUSES:
                raise NotPayable(req.report_status)
            if req.payment_links.filter(status=PaymentLinkStatus.PAID).exists():
                raise NotPayable("already_paid")
            for open_link in req.payment_links.filter(
                status__in=[PaymentLinkStatus.PENDING, PaymentLinkStatus.ACTIVE]
            ):
                open_link.status = PaymentLinkStatus.CANCELLED
                open_link.save(update_fields=["status"])
            attempt = (req.payment_links.aggregate(m=Max("attempt"))["m"] or 0) + 1
            link = PaymentLink.objects.create(
                report_request=req,
                attempt=attempt,
                reference_id=f"{req.public_ref}-{attempt}",
                amount_paise=req.price_paise,
                currency=req.currency,
                status=PaymentLinkStatus.PAID,
                paid_at=now,
                created_by=by_user,
            )
            payment = Payment.objects.create(
                payment_link=link,
                razorpay_payment_id=f"{MANUAL_PREFIX}{uuid.uuid4().hex}",
                amount_paise=req.price_paise,
                currency=req.currency,
                method=method,
                reference=reference,
                recorded_by=by_user,
                status=PaymentStatus.CAPTURED,
                captured_at=now,
            )
            audit.record(
                "payment.recorded_manually",
                actor=by_user,
                obj=link,
                changes={
                    "report_request": req.public_ref,
                    "amount_paise": req.price_paise,
                    "method": method,
                    "payment": payment.razorpay_payment_id,
                },
            )
        return link


# -- refunds (request -> four-eyes approval -> gateway) ------------------------------------------------


class RefundNotAllowed(PermanentError):
    def __init__(self, reason: str):
        super().__init__(f"refund not allowed: {reason}", code=f"refund_{reason}")


IN_FLIGHT_REFUNDS = ("requested", "approved", "processing")


class RefundService:
    def __init__(self, gateway=None):
        self.gw = gateway or get_payment_gateway()

    def request(self, payment_id, *, amount_paise: int, reason: str, by_user):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment_id)
            if payment.status not in {PaymentStatus.CAPTURED, PaymentStatus.PARTIALLY_REFUNDED}:
                raise RefundNotAllowed("payment_not_captured")
            pending = sum(
                payment.refunds.filter(status__in=IN_FLIGHT_REFUNDS).values_list("amount_paise", flat=True)
            )
            if amount_paise <= 0 or amount_paise > payment.refundable_paise - pending:
                raise RefundNotAllowed("amount_exceeds_refundable")
            refund = Refund.objects.create(
                payment=payment, amount_paise=amount_paise, reason=reason, requested_by=by_user
            )
            audit.record(
                "refund.requested",
                actor=by_user,
                obj=refund,
                changes={"amount_paise": amount_paise, "payment": payment.razorpay_payment_id},
            )
        return refund

    def request_for_missing_report(self, report_request_id) -> int:
        """Paid, but there is no report to send: open a refund request for each payment. Staff approve it as
        usual, so no money moves on its own. Idempotent: a payment that already has a refund is left alone."""
        created = 0
        with transaction.atomic():
            req = ReportRequest.objects.get(pk=report_request_id)
            payments = Payment.objects.select_for_update().filter(
                payment_link__report_request=req,
                status__in=[PaymentStatus.CAPTURED, PaymentStatus.PARTIALLY_REFUNDED],
            )
            for payment in payments:
                if payment.refunds.exists() or payment.refundable_paise <= 0:
                    continue
                refund = Refund.objects.create(
                    payment=payment,
                    amount_paise=payment.refundable_paise,
                    reason=f"Paid but no report ({req.failure_code or req.report_status}): {req.public_ref}",
                )
                audit.record(
                    "refund.requested",
                    actor_type=ActorType.SYSTEM,
                    obj=refund,
                    changes={"amount_paise": refund.amount_paise, "payment": payment.razorpay_payment_id},
                )
                created += 1
        return created

    def decide(self, refund_id, *, approve: bool, by_user, note: str = ""):
        from .models import RefundStatus

        with transaction.atomic():
            refund = Refund.objects.select_for_update().get(pk=refund_id)
            if refund.status != RefundStatus.REQUESTED:
                raise RefundNotAllowed("already_decided")
            if refund.requested_by_id == by_user.pk:
                raise RefundNotAllowed("self_approval")  # also enforced by a DB constraint
            refund.status = RefundStatus.APPROVED if approve else RefundStatus.REJECTED
            refund.approved_by, refund.decided_at = by_user, timezone.now()
            if not approve:
                refund.failure_reason = note[:255]
            refund.save()
            audit.record(
                "refund.approved" if approve else "refund.rejected",
                actor=by_user,
                obj=refund,
                changes={"note": note},
            )
        return refund

    def process(self, refund_id):
        """APPROVED -> PROCESSING -> (PROCESSED now, or later via webhook). Safe to retry.

        A retry after an ambiguous failure (timeout) first asks the gateway whether our refund already
        exists, so a customer is never refunded twice.
        """
        from .models import RefundStatus

        with transaction.atomic():
            refund = Refund.objects.select_for_update().select_related("payment").get(pk=refund_id)
            if refund.status == RefundStatus.APPROVED:
                refund.status = RefundStatus.PROCESSING
                refund.save(update_fields=["status", "updated_at"])
            elif refund.status != RefundStatus.PROCESSING or refund.razorpay_refund_id:
                return refund  # done, failed, or already submitted (webhook will finish it)
        if refund.payment.is_manual:  # Razorpay never had this money: staff hand it back, we only record it
            return self.apply_gateway_status(refund.pk, f"{MANUAL_PREFIX}{refund.pk.hex}", "processed")
        payment_id, reference = refund.payment.razorpay_payment_id, str(refund.pk)
        try:
            result = self.gw.find_refund(payment_id, reference) or self.gw.create_refund(
                payment_id, refund.amount_paise, reference=reference
            )
        except PermanentError as exc:
            Refund.objects.filter(pk=refund.pk).update(status=RefundStatus.FAILED, failure_reason=exc.code)
            audit.record("refund.failed", actor_type=ActorType.SYSTEM, obj=refund, changes={"code": exc.code})
            raise
        return self.apply_gateway_status(refund.pk, result.refund_id, result.status)

    def apply_gateway_status(self, refund_pk, razorpay_refund_id: str, gateway_status: str):
        """Record the gateway's view of a refund (from the API response or a refund.* webhook). Idempotent."""
        from .models import RefundStatus

        with transaction.atomic():
            refund = Refund.objects.select_for_update().get(pk=refund_pk)
            if refund.status in {RefundStatus.PROCESSED, RefundStatus.FAILED}:
                return refund
            refund.razorpay_refund_id = refund.razorpay_refund_id or razorpay_refund_id
            if gateway_status == "processed":
                payment = Payment.objects.select_for_update().get(pk=refund.payment_id)
                refund.status, refund.processed_at = RefundStatus.PROCESSED, timezone.now()
                payment.amount_refunded_paise += refund.amount_paise
                payment.status = (
                    PaymentStatus.REFUNDED
                    if payment.amount_refunded_paise >= payment.amount_paise
                    else PaymentStatus.PARTIALLY_REFUNDED
                )
                payment.save(update_fields=["amount_refunded_paise", "status", "updated_at"])
            elif gateway_status == "failed":
                refund.status, refund.failure_reason = RefundStatus.FAILED, "gateway_failed"
            refund.save()
            audit.record(
                f"refund.{refund.status}",
                actor_type=ActorType.SYSTEM,
                obj=refund,
                changes={"gateway_status": gateway_status},
            )
        return refund
