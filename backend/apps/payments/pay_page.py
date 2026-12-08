"""The customer's payment page: Razorpay Standard Checkout for one of our orders.

A Payment Link page never fills in the customer's number (Razorpay policy); this page opens checkout with
their WhatsApp number filled in and locked, and only the payment method they chose on WhatsApp.

The address /api/pay/<token> is only ever sent to the customer on WhatsApp. The page is never cached or
indexed and sends no referrer. Checkout's result is trusted only after its signature checks out, and the
payment is then confirmed with Razorpay itself (the same path as webhooks and reconciliation).
"""

import json
import logging

from django.conf import settings
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.audit import service as audit
from apps.audit.models import ActorType
from apps.core.integrations import IntegrationError

from .gateway import get_payment_gateway
from .models import LinkKind, PaymentLink, PaymentLinkStatus, PayMethod
from .services import PaymentService, format_rupees

logger = logging.getLogger(__name__)

# Checkout's methods; everything but the chosen one is hidden.
CHECKOUT_METHODS = ["upi", "card", "netbanking", "wallet", "emi", "paylater", "cardless_emi"]


def _link(token: str) -> PaymentLink:
    link = (
        PaymentLink.objects.select_related("report_request__customer")
        .filter(page_token=token, kind=LinkKind.PAGE)
        .first()
    )
    if link is None:
        raise Http404
    return link


def _private(response):
    response["Cache-Control"] = "no-store, private"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    # Checkout may open the bank's or the UPI app's window and talk to it.
    response["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    return response


@require_GET
def page(request, token):
    link = _link(token)
    req = link.report_request
    context = {
        "ref": req.public_ref,
        "amount": format_rupees(link.amount_paise),
        "name": settings.PAYMENT_PAGE_NAME,
    }
    if req.payment_links.filter(status=PaymentLinkStatus.PAID).exists():
        return _private(render(request, "payments/pay.html", {**context, "state": "paid"}))
    usable = link.status == PaymentLinkStatus.ACTIVE and (
        link.expires_at is None or link.expires_at > timezone.now()
    )
    if not usable:
        newer = req.payment_links.filter(status=PaymentLinkStatus.ACTIVE, kind=LinkKind.PAGE).exclude(
            pk=link.pk
        )
        newer = newer.filter(expires_at__gt=timezone.now()).first()
        if newer is not None:  # e.g. the customer chose another method: the newest link is the one to pay
            return _private(HttpResponseRedirect(f"/api/pay/{newer.page_token}"))
        return _private(render(request, "payments/pay.html", {**context, "state": "expired"}))

    options = {
        "key": get_payment_gateway().checkout_key_id,
        "amount": link.amount_paise,
        "currency": link.currency,
        "name": settings.PAYMENT_PAGE_NAME,
        "description": f"Credit report {req.public_ref}",
        "order_id": link.razorpay_link_id,
        "prefill": {"contact": f"+{req.customer.wa_id}"},
        "readonly": {"contact": True},
        "theme": {"color": "#0f766e"},
    }
    if link.method in PayMethod.values:
        options["config"] = {
            "display": {
                "hide": [{"method": m} for m in CHECKOUT_METHODS if m != link.method],
                "preferences": {"show_default_blocks": True},
            }
        }
    method_label = PayMethod(link.method).label if link.method else ""
    return _private(
        render(
            request,
            "payments/pay.html",
            {**context, "state": "pay", "options": options, "method": method_label, "token": token},
        )
    )


@csrf_exempt  # nothing here acts on a session: the checkout signature is the proof
@require_POST
def done(request, token):
    link = _link(token)
    try:
        data = json.loads(request.body[:4096] or b"{}")
    except ValueError:
        return JsonResponse({"status": "invalid"}, status=400)
    payment_id = str(data.get("razorpay_payment_id") or "")[:64]
    signature = str(data.get("razorpay_signature") or "")[:128]
    # The order id we created is used, never the one the browser sends.
    if not get_payment_gateway().verify_payment_signature(link.razorpay_link_id, payment_id, signature):
        audit.record(
            "payment.checkout_signature_invalid",
            request=request,
            actor_type=ActorType.ANONYMOUS,
            obj=link,
        )
        return JsonResponse({"status": "invalid"}, status=400)
    from .tasks import after_paid, confirm_payment_task

    try:
        synced = PaymentService().sync_link(link.razorpay_link_id)
        after_paid(synced)
    except IntegrationError as exc:  # Razorpay slow or the amount is off: the task retries / staff review
        logger.warning("payment page: confirm deferred: %s", exc.code)
        confirm_payment_task.delay(link.razorpay_link_id)
        return _private(JsonResponse({"status": "processing"}))
    paid = synced is not None and synced.status == PaymentLinkStatus.PAID
    if not paid:  # captured a moment later: reconciliation would catch it too
        confirm_payment_task.apply_async(args=[link.razorpay_link_id], countdown=20)
    return _private(JsonResponse({"status": "paid" if paid else "processing"}))
