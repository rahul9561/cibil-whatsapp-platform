"""Tell the customer about background outcomes and move the conversation along.

State updates are conditional (only from the state we expect), so they never clobber a newer state
set by the bot while the customer was typing.
"""

import logging

from django.utils import timezone

from apps.core.integrations import IntegrationError
from apps.messaging.services import MessagingService
from apps.payments.models import PaymentLinkStatus
from apps.payments.services import format_rupees
from apps.reports.models import ReportRequest, ReportStatus

from .i18n import copy_for
from .models import Conversation
from .models import ConversationState as S

logger = logging.getLogger(__name__)


def _move(req: ReportRequest, from_states: set[str], to_state: str) -> None:
    Conversation.objects.filter(customer_id=req.customer_id, state__in=from_states).update(
        state=to_state, state_entered_at=timezone.now()
    )


def _tell(req: ReportRequest, text: str, key: str) -> None:
    try:
        MessagingService().send(
            req.customer, text=text, idempotency_key=f"notify:{req.pk}:{key}", related_request=req
        )
    except IntegrationError as exc:  # e.g. window closed: the customer sees the outcome next time they write
        logger.warning("could not notify customer about %s: %s", key, exc.code)


def payment_received(request_id) -> None:
    """Paid before the report exists: it is being generated now."""
    req = ReportRequest.objects.select_related("customer").get(pk=request_id)
    _move(req, {S.AWAITING_PAYMENT}, S.FETCHING_REPORT)
    _tell(req, copy_for(req.customer.language).PAID_PREPARING, "paid")


def report_outcome(request_id) -> None:
    req = ReportRequest.objects.select_related("customer").get(pk=request_id)
    t = copy_for(req.customer.language)
    waiting = {S.FETCHING_REPORT, S.AWAITING_OTP, S.OTP_FAILED}
    paid = req.payment_links.filter(status=PaymentLinkStatus.PAID).first()
    if req.report_status == ReportStatus.GENERATED:
        if not paid:  # the payment link itself is sent by the payments task
            _move(req, waiting, S.AWAITING_PAYMENT)
    elif paid and req.report_status in {ReportStatus.NO_HIT, ReportStatus.FAILED}:
        no_hit = req.report_status == ReportStatus.NO_HIT
        _move(req, waiting | {S.AWAITING_PAYMENT}, S.NO_HIT if no_hit else S.REPORT_FAILED)
        message = t.PAID_NO_HIT if no_hit else t.PAID_REPORT_FAILED
        _tell(req, message.format(amount=format_rupees(paid.amount_paise)), "refund")
    elif req.report_status == ReportStatus.NO_HIT:
        _move(req, waiting, S.NO_HIT)
        _tell(req, t.NO_HIT, "no_hit")
    elif req.report_status == ReportStatus.FAILED:
        _move(req, waiting, S.REPORT_FAILED)
        if req.failure_code in {"pan_used_by_other_number", "number_used_for_other_pan"}:
            message = t.PAN_BLOCKED
        elif req.failure_code == "applicant_rejected":
            message = t.REJECTED
        else:
            message = t.REPORT_FAILED
        _tell(req, message, "failed")


def report_delivered(request_id) -> None:
    req = ReportRequest.objects.get(pk=request_id)
    _move(req, {S.AWAITING_PAYMENT, S.FETCHING_REPORT}, S.DELIVERED)
