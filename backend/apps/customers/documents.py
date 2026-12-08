"""Photos and files a customer sent us on WhatsApp (their PAN card, a payment screenshot...), kept so staff
can check them, also inside the chat timeline.

Stored like report PDFs: AES-256-GCM in private storage, never at a public path. Only roles allowed to see
personal details may open one, and every opening is audited. Files are deleted after PAN_CARD_KEEP_DAYS,
and at once when the customer resets the chat.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import service as audit
from apps.audit.models import ActorType
from apps.reports.storage import ReportStorage, StorageError

from .models import CustomerDocument, DocumentKind

logger = logging.getLogger(__name__)

# Only these are kept, recognised by their first bytes (never by what the sender claims). They are also
# the only types the file is ever served as, so a stored file can't turn into a web page.
_SIGNATURES = (
    (b"%PDF", "application/pdf"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
)


def content_type_of(content: bytes) -> str | None:
    head = content[:1024].lstrip() if content[:1024].lstrip().startswith(b"%PDF") else content
    for magic, kind in _SIGNATURES:
        if head.startswith(magic):
            return kind
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def keep_pan_card(customer, report_request, content: bytes, *, details_read: bool, message=None):
    return keep_document(
        customer,
        report_request,
        content,
        kind=DocumentKind.PAN_CARD,
        details_read=details_read,
        message=message,
    )


def keep_document(
    customer, report_request, content: bytes, *, kind: str, details_read: bool = False, message=None
) -> CustomerDocument | None:
    """Store the file the customer sent. Never stops the conversation: a failure is only logged."""
    content_type = content_type_of(content)
    if content_type is None:
        return None
    try:
        stored = ReportStorage().save(content)
    except (StorageError, OSError) as exc:
        logger.error("customer file not kept: %s", type(exc).__name__)
        return None
    doc = CustomerDocument.objects.create(
        customer=customer,
        report_request=report_request,
        kind=kind,
        message=message,
        storage_key=stored.storage_key,
        sha256=stored.sha256,
        size_bytes=stored.size_bytes,
        content_type=content_type,
        encryption_key_id=stored.key_id,
        details_read=details_read,
        purge_after=timezone.now() + timedelta(days=settings.PAN_CARD_KEEP_DAYS),
    )
    audit.record(
        "customer.document_received",
        actor_type=ActorType.SYSTEM,
        obj=customer,
        changes={"document": str(doc.pk), "kind": doc.kind, "details_read": details_read},
    )
    return doc


def purge(queryset, reason: str) -> int:
    """Delete the files; the row stays (date, size, hash) for the audit trail."""
    storage, purged = ReportStorage(), 0
    for pk in queryset.filter(purged_at__isnull=True).values_list("pk", flat=True)[:1000]:
        with transaction.atomic():
            doc = CustomerDocument.objects.select_for_update().get(pk=pk)
            if doc.purged_at:
                continue
            existed = storage.delete(doc.storage_key)
            doc.purged_at = timezone.now()
            doc.save(update_fields=["purged_at", "updated_at"])
            audit.record(
                "customer.document_purged",
                actor_type=ActorType.SYSTEM,
                obj=doc.customer,
                changes={"document": str(doc.pk), "reason": reason, "file_existed": existed},
            )
        purged += 1
    return purged


@shared_task(name="customers.purge_expired_documents")
def purge_expired_documents() -> int:
    return purge(CustomerDocument.objects.filter(purge_after__lte=timezone.now()), "retention")
