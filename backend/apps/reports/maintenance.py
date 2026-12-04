"""Scheduled housekeeping for report requests and documents (ARCHITECTURE §6.3, §11)."""

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import service as audit
from apps.audit.models import ActorType
from apps.core.integrations import IntegrationError
from apps.payments.models import PaymentLink, PaymentLinkStatus

from .models import PAYABLE_STATUSES, InvalidTransition, ReportDocument, ReportRequest, ReportStatus
from .services import ReportService
from .storage import ReportStorage

logger = logging.getLogger(__name__)

ABANDONABLE = [ReportStatus.DRAFT, ReportStatus.CONSENTED, ReportStatus.OTP_SENT]
FETCH_STUCK_AFTER = timedelta(minutes=10)


def _reset_conversation(
    req: ReportRequest, message: str, key: str, *, template_key: str | None = None, template_params=()
) -> None:
    """End the conversation and tell the customer. With a template the notice also reaches them outside
    the 24 h window; without one it is only sent inside it (they see a fresh start when they next write)."""
    from apps.conversations.models import Conversation
    from apps.conversations.models import ConversationState as S
    from apps.messaging.services import MessagingService

    Conversation.objects.filter(customer_id=req.customer_id, active_report_request=req).update(
        state=S.ENDED, state_entered_at=timezone.now(), active_report_request=None
    )
    try:
        MessagingService().send(
            req.customer,
            text=message,
            template_key=template_key,
            template_params=template_params,
            idempotency_key=f"notify:{req.pk}:{key}",
            related_request=req,
        )
    except IntegrationError as exc:
        logger.info("expiry notice not sent: %s", exc.code)


@shared_task(name="reports.expire_stale_requests")
def expire_stale_requests() -> dict:
    from apps.conversations.i18n import copy_for
    from apps.conversations.models import Conversation

    from .tasks import fetch_report_task

    now = timezone.now()
    stale_before = now - timedelta(minutes=settings.STALE_REQUEST_MINUTES)
    service = ReportService()
    result = {"abandoned": 0, "unpaid_expired": 0, "fetch_restarted": 0}

    # 1. Abandoned while collecting details / consent / OTP. The report status doesn't move while the
    #    customer types their details, so the conversation's last message counts as activity too.
    #    For no-OTP providers, a CONSENTED request whose conversation is already "fetching" waits for
    #    the fetch (restarted in step 3); otherwise it is waiting for the customer to confirm details.
    from apps.conversations.models import ConversationState

    from .providers import enabled_report_types, get_provider

    # Each report type has its own provider (CIBIL: CREDIT_PROVIDER, CRIF: CRIF_PROVIDER).
    direct_by_type = {t: not get_provider(t).requires_otp for t in enabled_report_types()}
    if settings.PAYMENT_BEFORE_REPORT:  # consent alone never starts a fetch: payment comes first
        direct_by_type = {}
    any_direct = any(direct_by_type.values())
    fetching = ConversationState.FETCHING_REPORT
    for req in ReportRequest.objects.filter(
        report_status__in=ABANDONABLE, status_changed_at__lt=stale_before
    ):
        if (
            direct_by_type.get(req.report_type, False)
            and req.report_status == ReportStatus.CONSENTED
            and Conversation.objects.filter(customer_id=req.customer_id, state=fetching).exists()
        ):
            continue
        last_seen = (
            Conversation.objects.filter(customer_id=req.customer_id)
            .values_list("last_inbound_at", flat=True)
            .first()
        )
        if last_seen and last_seen >= stale_before:
            continue
        try:
            service.expire(req.pk, reason="abandoned")
        except InvalidTransition:
            continue  # moved on meanwhile
        _reset_conversation(req, copy_for(req.customer.language).REQUEST_TIMED_OUT, "timed_out")
        result["abandoned"] += 1

    # 2. Never paid within the validity window (report generated, or waiting for payment first).
    unpaid = ReportRequest.objects.filter(report_status__in=PAYABLE_STATUSES, expires_at__lt=now).exclude(
        payment_links__status=PaymentLinkStatus.PAID
    )
    for req in unpaid:
        try:
            service.expire(req.pk, reason="unpaid")
        except InvalidTransition:
            continue
        _reset_conversation(
            req,
            copy_for(req.customer.language).REPORT_EXPIRED.format(ref=req.public_ref),
            "expired",
            template_key="report_expired",  # days after the last message: almost always outside the window
            template_params=[req.public_ref],
        )
        result["unpaid_expired"] += 1

    # 3. Self-healing: a fetch whose task was lost (worker crash, broker restart). Fetch is exactly-once,
    #    so restarting it is safe: it resumes from FETCHING instead of pulling a second report.
    waiting = Q(report_status__in=[ReportStatus.OTP_VERIFIED, ReportStatus.FETCHING])
    # Paid, but the task that fetches the report was lost.
    waiting |= Q(
        report_status=ReportStatus.AWAITING_PAYMENT,
        pk__in=PaymentLink.objects.filter(
            status=PaymentLinkStatus.PAID, paid_at__lt=now - FETCH_STUCK_AFTER
        ).values("report_request_id"),
    )
    if any_direct:  # consented and confirmed: the conversation says "fetching" but the task never ran
        waiting |= Q(report_status=ReportStatus.CONSENTED, customer__conversation__state=fetching)
    stuck = ReportRequest.objects.filter(
        waiting,
        status_changed_at__lt=now - FETCH_STUCK_AFTER,
    )
    for pk in stuck.values_list("pk", flat=True)[:100]:
        fetch_report_task.delay(str(pk))
        result["fetch_restarted"] += 1
    return result


@shared_task(name="reports.purge_expired_documents")
def purge_expired_documents() -> int:
    """Delete report files past retention. Metadata (hash, size, dates) stays for the audit trail."""
    storage = ReportStorage()
    purged = 0
    due = ReportDocument.objects.filter(purge_after__lte=timezone.now(), purged_at__isnull=True)
    for doc_pk in due.values_list("pk", flat=True)[:1000]:
        with transaction.atomic():
            doc = ReportDocument.objects.select_for_update().get(pk=doc_pk)
            if doc.purged_at:
                continue
            existed = storage.delete(doc.storage_key)
            doc.purged_at = timezone.now()
            doc.wa_media_id = ""
            doc.save(update_fields=["purged_at", "wa_media_id", "updated_at"])
            audit.record(
                "report.document_purged",
                actor_type=ActorType.SYSTEM,
                obj=doc.report_request,
                changes={"file_existed": existed},
            )
        purged += 1
    return purged
