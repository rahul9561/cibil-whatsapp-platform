"""TransUnion CIBIL report via IDSPay ("transunion-Score-Hybrid"): bureau data in, our own PDF out.

Built strictly from the client code and the response sample supplied by the business (2026-11-30):

    POST {IDSPAY_BASE_URL}/srv5/transunion-Score-Hybrid
    {"api_id": ..., "api_key": ..., "token_id": ..., "forename": "...", "surname": "...",
     "phone_number": "9876543210", "gender": "Male", "pan_id": "ABCDE1234F", "dob": "1990-01-31",
     "generate_xaler_reports": "Y", "email": "..." (only when known)}

    200 {"data": {"status": "success", "charged": true, "error_code": null,
                  "steps": [..., {"name": "GetCustomerAssets", "response": {"GetCustomerAssetsResponse": {
                      "GetCustomerAssetsSuccess": {"Asset": {"TrueLinkCreditReport": {...}}}}}}, ...],
                  "report_summary": {"credit_score": 800, "control_number": "...", ...}, ...},
         "status": {"code": 200, "type": "success", "message": "..."}, "message": "..."}

    identity verification pending (from the supplied client):
        {"response": {"error": {"error_code": "IV_IN_PROGRESS", "charged": false, ...}}, ...}

The PDF is generated here from that response by the business's cibil-pdf-engine package
(`cibil_pdf_engine`, installed from its GitHub repository at a pinned commit). The `pdf_url` in the response
(a link on the provider's site) is never downloaded.

The endpoint has no OTP (requires_otp = False), so the PAN-misuse guards of the bot apply. It needs name,
PAN, date of birth and gender: prefill (PREFILL_PROVIDER, e.g. Surepass) supplies name/PAN/gender and the
bot asks the date of birth. Things the sample does not show are marked CONFIRM below.

Never log the request or response: the request carries the IDSPay credentials and the customer's identity,
the response the whole credit history.
"""

import json
import logging
import re

import requests
from django.conf import settings
from django.core.cache import cache

from apps.core.crypto import decrypt_str, encrypt_str

from .base import (
    Applicant,
    CreditReportProvider,
    OtpSession,
    PermanentError,
    ReportOutcome,
    ReportResult,
    TransientError,
    VerifyOutcome,
)

logger = logging.getLogger(__name__)

REPORT_PATH = "/srv5/transunion-Score-Hybrid"
API_TIMEOUT = (10, 180)  # connect, read (the supplied client waits 180 s)
MAX_PDF_BYTES = 15 * 1024 * 1024
RESULT_CACHE_SECONDS = 15 * 60  # a retry re-renders instead of paying for a second report
GENDERS = {"M": "Male", "F": "Female"}
IV_PENDING_CODES = {"IV_IN_PROGRESS"}


def _code(text) -> str:
    """Provider codes/messages go into our failure_code field: keep them short and harmless."""
    return re.sub(r"[^a-z0-9_]+", "_", str(text or "unknown").lower())[:40].strip("_") or "unknown"


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def split_name(full_name: str) -> tuple[str, str]:
    """'SANJAY KUMAR PATEL' -> ('SANJAY', 'PATEL'); a single word is sent as both.

    CONFIRM with IDSPay: how middle names and single names should be sent. The response sample's
    `identity_sent` shows forename = first word, surname = last word.
    """
    parts = " ".join((full_name or "").split()).split(" ")
    if not parts[0]:
        return "", ""
    return parts[0], parts[-1]


def provider_error_code(body: dict) -> str:
    """The provider's error code wherever this API puts it (nested `response.error` or `data.error_code`)."""
    for value in (
        _dict(_dict(body.get("response")).get("error")).get("error_code"),
        _dict(body.get("data")).get("error_code"),
        body.get("error_code"),
    ):
        if value:
            return str(value)
    return ""


_engine_ok = False


def pdf_engine_ready() -> None:
    """Checked BEFORE the paid call: without cibil-pdf-engine the report could not be delivered."""
    global _engine_ok
    if _engine_ok:
        return
    try:
        import cibil_pdf_engine  # noqa: F401
    except Exception as exc:
        logger.error(
            "idspay_cibil: cibil-pdf-engine not usable - rebuild the backend image (%s)",
            type(exc).__name__,
        )
        raise PermanentError("CIBIL PDF engine not installed", code="pdf_engine_missing") from exc
    _engine_ok = True


def render_pdf(body: dict) -> bytes:
    from cibil_pdf_engine import (
        InvalidReportJSON,
        MissingRequiredField,
        UnsupportedReportFormat,
        generate_pdf_from_api_response,
    )

    try:
        pdf = generate_pdf_from_api_response(body)
    except (InvalidReportJSON, MissingRequiredField, UnsupportedReportFormat) as exc:
        # status success but no TrueLinkCreditReport. CONFIRM with IDSPay: is this how "no credit history"
        # looks? Then it should become NO_HIT. Either way the customer is told they weren't charged.
        raise PermanentError("CIBIL response has no credit report", code="report_missing") from exc
    except Exception as exc:  # PDFGenerationError or anything else: fail this request, not the worker
        logger.error("idspay_cibil: PDF generation failed (%s)", type(exc).__name__)
        raise PermanentError("CIBIL report PDF could not be generated", code="report_unreadable") from exc
    if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_PDF_BYTES:
        raise PermanentError("generated CIBIL report is not a valid PDF", code="report_unreadable")
    return pdf


class IdsPayCibilProvider(CreditReportProvider):
    name = "idspay_cibil"
    requires_otp = False
    # mobile always comes from WhatsApp (or a verified alternate number)
    required_fields = frozenset({"full_name", "pan", "dob", "gender"})
    supports_prefill = False  # details come from PREFILL_PROVIDER

    def __init__(self, session: requests.Session | None = None):
        # No automatic HTTP retries: a repeated POST could pull (and bill) a second report.
        self.session = session or requests.Session()
        self.base_url = settings.IDSPAY_BASE_URL.rstrip("/")

    # -- OTP: not offered by this endpoint -----------------------------------------------------------------

    def initiate_otp(self, applicant: Applicant, consent_ref: str) -> OtpSession:
        raise PermanentError("IDSPay CIBIL endpoint has no OTP step", code="otp_not_supported")

    def resend_otp(self, session_ref: str) -> OtpSession:
        raise PermanentError("IDSPay CIBIL endpoint has no OTP step", code="otp_not_supported")

    def verify_otp(self, session_ref: str, otp: str) -> VerifyOutcome:
        raise PermanentError("IDSPay CIBIL endpoint has no OTP step", code="otp_not_supported")

    def fetch_report(self, session_ref: str) -> ReportResult:
        raise PermanentError("use fetch_report_without_otp", code="otp_not_supported")

    # -- report ---------------------------------------------------------------------------------------------

    def fetch_report_without_otp(self, applicant: Applicant, consent_ref: str) -> ReportResult:
        if not consent_ref:
            raise PermanentError("consent is required before calling CIBIL", code="consent_missing")
        if not (
            self.base_url and settings.IDSPAY_API_ID and settings.IDSPAY_API_KEY and settings.IDSPAY_TOKEN_ID
        ):
            raise PermanentError("IDSPAY_* settings are not complete", code="provider_not_configured")
        payload = self._payload(applicant)  # refuse incomplete details before anything is paid for
        pdf_engine_ready()
        cache_key = f"idspay_cibil:result:{consent_ref}"
        cached = cache.get(cache_key)
        if cached:
            body = json.loads(decrypt_str(cached))
        else:
            body = self._call(payload)
            cache.set(cache_key, encrypt_str(json.dumps(body)), timeout=RESULT_CACHE_SECONDS)
        data = _dict(body.get("data"))
        summary = _dict(data.get("report_summary"))
        score = summary.get("credit_score")
        return ReportResult(
            ReportOutcome.SUCCESS,
            report_ref=str(summary.get("control_number") or data.get("client_key") or ""),
            pdf_bytes=render_pdf(body),
            score="" if score in (None, "") else str(score),
        )

    def _payload(self, applicant: Applicant) -> dict:
        digits = re.sub(r"\D", "", applicant.mobile or "")
        if len(digits) != 12 or not digits.startswith("91"):
            raise PermanentError("an Indian mobile number is required", code="mobile_not_indian")
        forename, surname = split_name(applicant.full_name)
        gender = GENDERS.get((applicant.gender or "").upper())
        if not (forename and applicant.pan and applicant.dob and gender):
            raise PermanentError(
                "name, PAN, date of birth and gender are required", code="applicant_incomplete"
            )
        payload = {
            "api_id": settings.IDSPAY_API_ID,
            "api_key": settings.IDSPAY_API_KEY,
            "token_id": settings.IDSPAY_TOKEN_ID,
            "forename": forename,
            "surname": surname,
            "phone_number": digits[2:],
            "gender": gender,
            "pan_id": applicant.pan,
            "dob": applicant.dob.isoformat(),
            "generate_xaler_reports": "Y",
        }
        if applicant.email:
            payload["email"] = applicant.email
        return payload

    def _call(self, payload: dict) -> dict:
        try:
            resp = self.session.post(
                self.base_url + REPORT_PATH,
                json=payload,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                timeout=API_TIMEOUT,
            )
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            # CONFIRM with IDSPay: whether a timed-out call is billed and how to look it up.
            raise TransientError("idspay_cibil: network error", code="provider_timeout") from exc
        if resp.status_code in (401, 403):
            logger.error(
                "idspay_cibil: authentication failed (status %s) - check IDSPAY_* settings", resp.status_code
            )
            raise PermanentError("idspay_cibil: authentication failed", code="provider_auth")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientError("idspay_cibil: temporary error", code=f"provider_http_{resp.status_code}")
        try:
            body = resp.json()
        except ValueError:
            body = None  # e.g. an HTML error page from a proxy
        if not isinstance(body, dict):
            code = f"cibil_http_{resp.status_code}"
            raise PermanentError(f"idspay_cibil: unexpected response ({code})", code=code)

        data = _dict(body.get("data"))
        error_code = provider_error_code(body)
        if error_code.upper() in IV_PENDING_CODES or str(data.get("status") or "").lower() == "pending":
            # The bureau wants extra identity verification (e.g. the customer's other registered mobile).
            # CONFIRM with IDSPay: how to continue this request; until then it fails and the customer is told
            # they weren't charged. The provider's `charged` flag is not personal data and is logged.
            logger.warning(
                "idspay_cibil: identity verification pending (charged=%s)",
                bool(_dict(_dict(body.get("response")).get("error")).get("charged") or data.get("charged")),
            )
            raise PermanentError("idspay_cibil: identity verification pending", code="cibil_iv_pending")

        status = _dict(body.get("status"))
        ok = (
            resp.status_code == 200
            and str(status.get("type") or "").lower() == "success"
            and str(status.get("code")) == "200"
            and str(data.get("status") or "").lower() == "success"
        )
        if not ok:
            # CONFIRM with IDSPay: the code for "no credit history" (no hit), so it can map to NO_HIT.
            code = f"cibil_{_code(error_code or status.get('message') or body.get('message'))}"
            raise PermanentError(f"idspay_cibil: request rejected ({code})", code=code)
        return body
