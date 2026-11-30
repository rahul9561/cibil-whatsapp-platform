from django.conf import settings

from apps.core.integrations import load_adapter

from .base import CreditReportProvider

# CIBIL report (CREDIT_PROVIDER).
PROVIDERS = {
    "mock": "apps.reports.providers.mock.MockCreditReportProvider",  # OTP flow
    "mock_no_otp": "apps.reports.providers.mock.MockDirectCreditReportProvider",  # Surepass-like, no OTP
    "surepass": "apps.reports.providers.surepass.SurepassCreditReportProvider",
    "smartauth": "apps.reports.providers.smartauth.SmartAuthCreditReportProvider",  # PDF: befisc_reportforge
    # TransUnion CIBIL via IDSPay "transunion-Score-Hybrid" (same IDSPAY_* credentials as CRIF).
    "idspay": "apps.reports.providers.idspay_cibil.IdsPayCibilProvider",  # PDF: cibil-pdf-engine
}

# CRIF High Mark report (CRIF_PROVIDER). Empty = CRIF not offered.
CRIF_PROVIDERS = {
    "idspay": "apps.reports.providers.idspay_crif.IdsPayCrifProvider",  # PDF: crif-pdf-engine
    "mock": "apps.reports.providers.mock.MockCrifProvider",
}

# Name/PAN/gender looked up from a mobile number (PREFILL_PROVIDER). A separate provider from the report:
# e.g. Surepass finds the details, SmartAuth or IDSPay then pulls the report with them.
PREFILL_PROVIDERS = {
    "surepass": "apps.reports.providers.surepass.SurepassCreditReportProvider",
    "mock": "apps.reports.providers.mock.MockDirectCreditReportProvider",
}


def enabled_report_types() -> list[str]:
    """Report types the bot offers: CIBIL always, CRIF when CRIF_PROVIDER is set."""
    return ["cibil", "crif"] if settings.CRIF_PROVIDER else ["cibil"]


def get_provider(report_type: str = "cibil") -> CreditReportProvider:
    if report_type == "crif":
        return load_adapter("CRIF_PROVIDER", CRIF_PROVIDERS)
    return load_adapter("CREDIT_PROVIDER", PROVIDERS)


def get_prefill_provider() -> CreditReportProvider | None:
    """The provider that looks up details by mobile number, or None when there is none.

    PREFILL_PROVIDER picks it explicitly. Left empty, the CIBIL provider's own lookup is used if it has one
    (Surepass, the mocks); SmartAuth and IDSPay have none, so they need PREFILL_PROVIDER=surepass.
    """
    if settings.PREFILL_PROVIDER:
        return load_adapter("PREFILL_PROVIDER", PREFILL_PROVIDERS)
    report = get_provider()
    return report if report.supports_prefill else None
