"""Customer endpoints: masked by default, audited reveal, timeline, manual WhatsApp messages.

Roles with `customer.reveal_pii` (Super Admin, Admin) get full personal details in the list and detail views;
every such response is written to the audit log. All other roles always get masked values.
"""

import django_filters
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.audit import service as audit
from apps.core.api import CapabilityMixin, Conflict, agent_scope
from apps.core.masking import mask_email
from apps.followups.models import FollowUpNote
from apps.messaging.models import MessageLog
from apps.messaging.services import MessagingService
from apps.payments.services import PaymentService
from apps.reports.models import PAYABLE_STATUSES, ReportRequest
from apps.reports.storage import ReportStorage

from .models import Customer, CustomerDocument, DocumentKind
from .pii import PiiAuditMixin

REVEALABLE = {
    "phone": "wa_id",
    "full_name": "full_name",
    "pan": "pan",
    "dob": "dob",
    "email": "email",
    "pincode": "pincode",
}


class CustomerSerializer(serializers.ModelSerializer):
    """Masked unless the view passes `unmasked=True` in the context (roles allowed to see PII)."""

    phone = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()
    pan = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()
    dob = serializers.SerializerMethodField()
    pincode = serializers.SerializerMethodField()
    pii_unmasked = serializers.SerializerMethodField()
    open_request = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            "id",
            "phone",
            "name",
            "pan",
            "email",
            "dob",
            "pincode",
            "gender",
            "language",
            "created_at",
            "opted_out_at",
            "open_request",
            "pii_unmasked",
        ]

    @property
    def _unmasked(self) -> bool:
        return bool(self.context.get("unmasked"))

    def get_pii_unmasked(self, obj) -> bool:
        return self._unmasked

    def get_phone(self, obj) -> str:
        return obj.wa_id if self._unmasked else obj.masked_phone

    def get_name(self, obj) -> str:
        return obj.full_name if self._unmasked else obj.masked_name

    def get_pan(self, obj) -> str:
        return obj.pan if self._unmasked else obj.masked_pan

    def get_email(self, obj) -> str:
        return obj.email if self._unmasked else mask_email(obj.email)

    def get_dob(self, obj) -> str | None:
        return (obj.dob or None) if self._unmasked else None

    def get_pincode(self, obj) -> str | None:
        return (obj.pincode or None) if self._unmasked else None

    def get_open_request(self, obj) -> str | None:
        req = ReportRequest.objects.filter(active_lock=obj.pk).only("public_ref").first()
        return req.public_ref if req else None


class RevealSerializer(serializers.Serializer):
    fields = serializers.ListField(child=serializers.ChoiceField(choices=sorted(REVEALABLE)), min_length=1)
    reason = serializers.CharField(max_length=255)


class ManualMessageSerializer(serializers.Serializer):
    """Free text (inside the 24 h window) or a payment template.

    Template parameters are never taken from the client: the server builds them from the customer's open
    report (reference, price, payment link), so staff can't send a template with wrong or missing values.
    """

    text = serializers.CharField(max_length=4096, required=False)
    template_key = serializers.ChoiceField(choices=["payment_link", "payment_reminder"], required=False)

    def validate(self, data):
        if not data.get("text") and not data.get("template_key"):
            raise serializers.ValidationError("Provide text (inside the 24 h window) or a template.")
        if data.get("text") and data.get("template_key"):
            raise serializers.ValidationError("Send either text or a template, not both.")
        return data


class CustomerFilter(django_filters.FilterSet):
    phone = django_filters.CharFilter(method="by_phone", label="Exact phone number")
    pan = django_filters.CharFilter(method="by_pan", label="Exact PAN")
    opted_out = django_filters.BooleanFilter(field_name="opted_out_at", lookup_expr="isnull", exclude=True)
    created_after = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")

    class Meta:
        model = Customer
        fields: list[str] = []

    def by_phone(self, qs, name, value):
        return qs & Customer.objects.by_wa_id(value)

    def by_pan(self, qs, name, value):
        return qs & Customer.objects.by_pan(value)


class CustomerViewSet(
    PiiAuditMixin,
    CapabilityMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = CustomerSerializer
    pii_view = "customers"
    pii_customer_key = "id"
    filterset_class = CustomerFilter
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]
    capabilities = {
        "list": "customer.view",
        "retrieve": "customer.view",
        "timeline": "customer.view",
        "reveal": "customer.reveal_pii",
        "documents": "customer.reveal_pii",
        "document": "customer.reveal_pii",
        "messages": "message.send",
    }

    def get_queryset(self):
        return agent_scope(
            Customer.objects.all(), self.request.user, "report_requests__followup__assigned_to"
        )

    @extend_schema(responses=dict)
    @action(detail=True, methods=["get"])
    def documents(self, request, pk=None):
        """Files the customer sent (their PAN card). Listing shows no content and is not audited."""
        customer = self.get_object()
        return Response(
            [
                {
                    "id": str(d.pk),
                    "kind": d.kind,
                    "content_type": d.content_type,
                    "size_bytes": d.size_bytes,
                    "details_read": d.details_read,
                    "report_ref": d.report_request.public_ref if d.report_request else None,
                    "created_at": d.created_at,
                    "purge_after": d.purge_after,
                    "purged_at": d.purged_at,
                }
                for d in customer.documents.select_related("report_request")
            ]
        )

    @extend_schema(responses={(200, "application/octet-stream"): dict})
    @action(detail=True, methods=["get"], url_path=r"documents/(?P<doc_id>[0-9a-f-]{36})")
    def document(self, request, pk=None, doc_id=None):
        """Open one file (shown in the browser, not downloaded). Every opening is audited."""
        customer = self.get_object()
        doc = CustomerDocument.objects.filter(pk=doc_id, customer=customer).first()
        if doc is None:
            raise NotFound()
        if doc.is_purged:
            raise Conflict("This document has been deleted (retention period over or chat reset).")
        content = ReportStorage().read(doc.storage_key, expected_sha256=doc.sha256)
        audit.record(
            "customer.document_viewed", request=request, obj=customer, changes={"document": str(doc.pk)}
        )
        response = HttpResponse(content, content_type=doc.content_type)
        extension = doc.content_type.rsplit("/", 1)[-1].replace("jpeg", "jpg")
        name = "pan-card" if doc.kind == DocumentKind.PAN_CARD else "customer-file"
        response["Content-Disposition"] = f'inline; filename="{name}.{extension}"'
        response["Cache-Control"] = "no-store, private"
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @extend_schema(request=RevealSerializer, responses=dict)
    @action(detail=True, methods=["post"])
    def reveal(self, request, pk=None):
        customer = self.get_object()
        ser = RevealSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        fields = sorted(set(ser.validated_data["fields"]))
        audit.record(
            "customer.pii_revealed",
            request=request,
            obj=customer,
            changes={"fields": fields, "reason": ser.validated_data["reason"]},
        )
        return Response({f: getattr(customer, REVEALABLE[f]) for f in fields})

    @extend_schema(responses=dict)
    @action(detail=True, methods=["get"])
    def timeline(self, request, pk=None):
        customer = self.get_object()
        events = []
        # The photo/file a message carried; only for roles that may open customer documents.
        files = request.user.has_capability("customer.reveal_pii")
        messages = MessageLog.objects.filter(customer=customer).select_related("attachment")
        for m in messages.order_by("-created_at")[:100]:
            event = {
                "at": m.created_at,
                "kind": "message",
                "direction": m.direction,
                "type": m.type,
                "status": m.status,
                "text": m.body_redacted,
                "template": m.template_name,
            }
            doc = getattr(m, "attachment", None)
            if files and doc is not None:
                event["attachment"] = {
                    "id": str(doc.pk),
                    "kind": doc.kind,
                    "content_type": doc.content_type,
                    "deleted": doc.is_purged,
                }
            events.append(event)
        for r in customer.report_requests.all():
            events.append(
                {
                    "at": r.created_at,
                    "kind": "report_request",
                    "ref": r.public_ref,
                    "report_status": r.report_status,
                    "delivery_status": r.delivery_status,
                }
            )
        for n in FollowUpNote.objects.filter(follow_up__report_request__customer=customer).select_related(
            "author"
        ):
            events.append(
                {
                    "at": n.created_at,
                    "kind": "note",
                    "author": n.author.email,
                    "channel": n.channel,
                    "outcome": n.outcome,
                    "text": n.body,
                }
            )
        events.sort(key=lambda e: e["at"], reverse=True)
        return Response(events[:200])

    @extend_schema(request=ManualMessageSerializer, responses=dict)
    @action(detail=True, methods=["post"])
    def messages(self, request, pk=None):
        customer = self.get_object()
        ser = ManualMessageSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        open_request = ReportRequest.objects.filter(active_lock=customer.pk).first()
        if data.get("template_key"):
            msg = self._send_payment_template(request, open_request, data["template_key"])
        else:
            msg = MessagingService().send(
                customer, text=data["text"], sent_by=request.user, related_request=open_request
            )
        audit.record(
            "message.sent_manually",
            request=request,
            obj=msg,
            changes={"type": msg.type, "template": msg.template_name},
        )
        return Response(
            {"id": str(msg.pk), "status": msg.status, "type": msg.type}, status=status.HTTP_201_CREATED
        )

    @staticmethod
    def _send_payment_template(request, open_request, template_key):
        """Reuse (or create) the payment link and send it exactly as the automatic flow does."""
        if open_request is None or open_request.report_status not in PAYABLE_STATUSES:
            raise Conflict("This customer has no report awaiting payment.")
        service = PaymentService()
        link = service.get_or_create_link(open_request.pk, created_by=request.user)
        return service.send_link(link, sent_by=request.user, is_reminder=template_key == "payment_reminder")
