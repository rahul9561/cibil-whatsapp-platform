"""Who sees customers' personal details unmasked, and the audit trail for it.

Roles with `customer.reveal_pii` (Super Admin, Admin) get full values in API responses; every list
page or detail response that carries them writes a `customer.pii_viewed` audit entry naming the
customers shown. Every other role gets masked values and nothing is logged.
"""

from rest_framework import serializers

from apps.accounts.capabilities import role_has
from apps.audit import service as audit


def can_see_pii(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and role_has(user.role, "customer.reveal_pii")


class CustomerPhoneField(serializers.Field):
    """A customer's WhatsApp number: full when the view says so (`unmasked` in the context), else masked."""

    def __init__(self, **kwargs):
        kwargs["read_only"] = True
        super().__init__(**kwargs)

    def to_representation(self, customer):
        return customer.wa_id if self.context.get("unmasked") else customer.masked_phone


class PiiAuditMixin:
    """For list/retrieve viewsets whose rows show customer PII. Set `pii_view` and `pii_customer_key`."""

    pii_view = ""  # e.g. "report_requests" — recorded with each audit entry
    pii_customer_key = "customer"  # field of a serialized row that holds the customer id

    def pii_unmasked(self) -> bool:
        return can_see_pii(self.request.user)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "unmasked": self.pii_unmasked()}

    def _audit_pii(self, rows, view):
        ids = sorted({str(row[self.pii_customer_key]) for row in rows if row.get(self.pii_customer_key)})
        if not ids:
            return
        if len(rows) == 1 and view.endswith("detail"):
            audit.record(
                "customer.pii_viewed",
                request=self.request,
                object_type="customers.customer",
                object_id=ids[0],
                changes={"view": view},
            )
        else:
            audit.record(
                "customer.pii_viewed",
                request=self.request,
                object_type="customers.customer",
                changes={"view": view, "customer_ids": ids},
            )

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        if self.pii_unmasked():
            data = response.data
            self._audit_pii(
                data.get("results", []) if isinstance(data, dict) else data, f"{self.pii_view}_list"
            )
        return response

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        if self.pii_unmasked():
            self._audit_pii([response.data], f"{self.pii_view}_detail")
        return response
