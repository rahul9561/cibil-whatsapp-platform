"""Follow-up lifecycle (ARCHITECTURE §7).

Every lead gets one: a follow-up opens when the customer starts a request on WhatsApp (FOLLOWUP_ALL_LEADS),
so staff can call people who stopped half-way. Automatic payment reminders are added once a payment link
exists. Reminder dispatch is in tasks.py.
"""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import service as audit
from apps.audit.models import ActorType

from .models import OPEN_FOLLOWUP_STATUSES, FollowUp, FollowUpStatus, Reminder, ReminderKind, ReminderStatus


class FollowUpService:
    def open_lead(self, report_request) -> FollowUp | None:
        """A new lead (request just started): open its follow-up, without reminders (idempotent)."""
        if not settings.FOLLOWUP_ALL_LEADS:
            return None
        with transaction.atomic():
            followup, created = FollowUp.objects.get_or_create(report_request=report_request)
            if created:
                self._close_older(report_request)
                audit.record(
                    "followup.opened",
                    actor_type=ActorType.SYSTEM,
                    obj=followup,
                    changes={"reminders": 0, "stage": "lead"},
                )
        return followup

    def _close_older(self, report_request) -> None:
        """The customer's newest request is the one to follow up: close their older open follow-ups."""
        now = timezone.now()
        older = FollowUp.objects.select_for_update().filter(
            report_request__customer_id=report_request.customer_id,
            status__in=[s.value for s in OPEN_FOLLOWUP_STATUSES],
        )
        for followup in older.exclude(report_request=report_request):
            previous = followup.status
            followup.status = FollowUpStatus.CLOSED_MANUAL
            followup.closed_at = now
            followup.close_reason = f"Customer started a new request ({report_request.public_ref})"
            followup.next_reminder_at = None
            followup.save()
            followup.reminders.filter(status=ReminderStatus.SCHEDULED).update(
                status=ReminderStatus.CANCELLED, skip_reason="new_request", updated_at=now
            )
            audit.record(
                "followup.closed",
                actor_type=ActorType.SYSTEM,
                obj=followup,
                changes={"from": previous, "to": followup.status, "reason": "new_request"},
            )

    def open_for(self, report_request) -> FollowUp:
        """Payment link created: make sure the follow-up is open and has its automatic reminders
        (idempotent)."""
        with transaction.atomic():
            followup, created = FollowUp.objects.select_for_update().get_or_create(
                report_request=report_request
            )
            if not created and followup.reminders.filter(kind=ReminderKind.AUTO).exists():
                return followup
            if created:
                self._close_older(report_request)
            elif not followup.is_open:  # a lead closed by staff came back and asked to pay
                followup.status, followup.closed_at, followup.close_reason = FollowUpStatus.OPEN, None, ""
            now = timezone.now()
            times = [now + timedelta(hours=h) for h in settings.FOLLOWUP_REMINDER_OFFSETS_HOURS]
            Reminder.objects.bulk_create(
                Reminder(
                    follow_up=followup,
                    scheduled_for=t,
                    kind=ReminderKind.AUTO,
                    template_name=settings.WHATSAPP_TEMPLATES["payment_reminder"],
                )
                for t in times
            )
            followup.next_reminder_at = min(times) if times else None
            followup.save()
            audit.record(
                "followup.opened" if created else "followup.payment_reminders_added",
                actor_type=ActorType.SYSTEM,
                obj=followup,
                changes={"reminders": len(times)},
            )
        return followup

    def close_unsellable(self, report_request, reason: str) -> FollowUp | None:
        """Nothing to sell (e.g. no credit history): close an open, unpaid follow-up as lost."""
        with transaction.atomic():
            followup = FollowUp.objects.select_for_update().filter(report_request=report_request).first()
            if followup is None or not followup.is_open:
                return followup
            previous = followup.status
            followup.status = FollowUpStatus.CLOSED_LOST
            followup.closed_at = timezone.now()
            followup.close_reason, followup.next_reminder_at = reason[:255], None
            followup.save()
            followup.reminders.filter(status=ReminderStatus.SCHEDULED).update(
                status=ReminderStatus.CANCELLED, skip_reason="not_sellable", updated_at=timezone.now()
            )
            audit.record(
                "followup.closed",
                actor_type=ActorType.SYSTEM,
                obj=followup,
                changes={"from": previous, "to": followup.status, "reason": reason},
            )
        return followup

    def close_paid(self, report_request) -> FollowUp | None:
        """Close automatically after a verified payment and cancel pending reminders."""
        with transaction.atomic():
            followup = FollowUp.objects.select_for_update().filter(report_request=report_request).first()
            if followup is None or not followup.is_open:
                return followup
            previous = followup.status
            followup.status = FollowUpStatus.CLOSED_PAID
            followup.closed_at = timezone.now()
            followup.close_reason = "Payment verified"
            followup.next_reminder_at = None
            followup.save()
            cancelled = followup.reminders.filter(status=ReminderStatus.SCHEDULED).update(
                status=ReminderStatus.CANCELLED, skip_reason="paid", updated_at=timezone.now()
            )
            audit.record(
                "followup.closed",
                actor_type=ActorType.SYSTEM,
                obj=followup,
                changes={"from": previous, "to": followup.status, "reminders_cancelled": cancelled},
            )
        return followup
