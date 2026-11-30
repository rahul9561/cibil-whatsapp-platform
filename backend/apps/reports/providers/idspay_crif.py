"""CRIF High Mark credit report via IDSPay ("Credit-ScoreV4"): bureau data in, our own PDF out.

Built strictly from the client code and the response sample supplied by the business (2026-11-30):

    POST {IDSPAY_BASE_URL}/crif/Credit-ScoreV4
    {"api_id": ..., "api_key": ..., "token_id": ..., "mobile_no": "9876543210", "name_lookup": 0,
     "first_name": "...", "last_name": "..."}

    200 {"data": {"result_json": {"parsed_data": {"B2C-REPORT": {
             "HEADER-SEGMENT": {"STATUS": "SUCCESS", "REPORT-ID": "...", ...},
             "REPORT-DATA": {"STANDARD-DATA": {"SCORE": [{"VALUE": "636", ...}], ...}, ...}}}}},
         "status": {"code": 200, "type": "success", "message": "success"}, "message": "success"}

The PDF is generated here from that response by the business's crif-pdf-engine package (`pdf_engine`,
installed from its GitHub repository at a pinned commit). CRIF needs no PAN: name + mobile only. Prefill
(PREFILL_PROVIDER, e.g. Surepass) supplies the name. No OTP, so the misuse guards of the bot apply.
Things the sample does not show are marked CONFIRM below.

Never log the request or response: the request carries the IDSPay credentials and the customer's name and
mobile, the response the whole credit history.
"""

import json
import logging
import re
import tempfile
from pathlib import Path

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

REPORT_PATH = "/crif/Credit-ScoreV4"
API_TIMEOUT = (10, 120)  # connect, read (the supplied client waits 120 s)
MAX_PDF_BYTES = 15 * 1024 * 1024
RESULT_CACHE_SECONDS = 15 * 60  # a retry re-renders instead of paying for a second report


def _code(text) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(text or "unknown").lower())[:40].strip("_") or "unknown"


def _b2c(body: dict) -> dict:
    data = body.get("data") or {}
    parsed = ((data.get("result_json") or {}).get("parsed_data")) or {}
    report = parsed.get("B2C-REPORT")
    return report if isinstance(report, dict) else {}


def split_name(full_name: str) -> tuple[str, str]:
    """'RAVI KUMAR SHARMA' -> ('RAVI', 'KUMAR SHARMA'); a single word goes in first_name only.

    CONFIRM with IDSPay: how single names should be sent (the sample request repeats it in both fields).
    """
    parts = " ".join((full_name or "").split()).split(" ")
    return parts[0], " ".join(parts[1:])


_engine_ok = False


def pdf_engine_ready() -> None:
    """Checked BEFORE the paid call: without crif-pdf-engine the report could not be delivered."""
    global _engine_ok
    if _engine_ok:
        return
    try:
        import pdf_engine  # noqa: F401
    except Exception as exc:
        logger.error("crif: crif-pdf-engine not usable - rebuild the backend image (%s)", type(exc).__name__)
        raise PermanentError("CRIF PDF engine not installed", code="pdf_engine_missing") from exc
    _engine_ok = True


def render_pdf(body: dict) -> bytes:
    from pdf_engine import generate_report

    with tempfile.TemporaryDirectory(prefix="crif-") as tmp:  # private, removed right after
        path = Path(tmp) / "report.pdf"
        try:
            generate_report(body, path)
        except ValueError as exc:  # the engine's "not a usable CRIF report" (e.g. no B2C-REPORT)
            raise PermanentError("CRIF response has no usable report", code="report_missing") from exc
        except Exception as exc:  # a bad report must fail this request, not the worker
            logger.error("crif: PDF generation failed (%s)", type(exc).__name__)
            raise PermanentError("CRIF report PDF could not be generated", code="report_unreadable") from exc
        pdf = path.read_bytes() if path.exists() else b""
    if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_PDF_BYTES:
        raise PermanentError("generated CRIF report is not a valid PDF", code="report_unreadable")
    return pdf


class IdsPayCrifProvider(CreditReportProvider):
    name = "idspay_crif"
    requires_otp = False
    required_fields = frozenset({"full_name"})  # mobile always comes from WhatsApp; CRIF needs no PAN
    supports_prefill = False  # details come from PREFILL_PROVIDER

    def __init__(self, session: requests.Session | None = None):
        # No automatic HTTP retries: a repeated POST could pull (and bill) a second report.
        self.session = session or requests.Session()
        self.base_url = settings.IDSPAY_BASE_URL.rstrip("/")

    # -- OTP: not offered by this endpoint -----------------------------------------------------------------

    def initiate_otp(self, applicant: Applicant, consent_ref: str) -> OtpSession:
        raise PermanentError("CRIF endpoint has no OTP step", code="otp_not_supported")

    def resend_otp(self, session_ref: str) -> OtpSession:
        raise PermanentError("CRIF endpoint has no OTP step", code="otp_not_supported")

    def verify_otp(self, session_ref: str, otp: str) -> VerifyOutcome:
        raise PermanentError("CRIF endpoint has no OTP step", code="otp_not_supported")

    def fetch_report(self, session_ref: str) -> ReportResult:
        raise PermanentError("use fetch_report_without_otp", code="otp_not_supported")

    # -- report ---------------------------------------------------------------------------------------------

    def fetch_report_without_otp(self, applicant: Applicant, consent_ref: str) -> ReportResult:
        if not consent_ref:
            raise PermanentError("consent is required before calling CRIF", code="consent_missing")
        if not (
            self.base_url and settings.IDSPAY_API_ID and settings.IDSPAY_API_KEY and settings.IDSPAY_TOKEN_ID
        ):
            raise PermanentError("IDSPAY_* settings are not complete", code="provider_not_configured")
        pdf_engine_ready()
        cache_key = f"crif:result:{consent_ref}"
        cached = cache.get(cache_key)
        if cached:
            body = json.loads(decrypt_str(cached))
        else:
            body = self._call(self._payload(applicant))
            cache.set(cache_key, encrypt_str(json.dumps(body)), timeout=RESULT_CACHE_SECONDS)
        report = _b2c(body)
        header = report.get("HEADER-SEGMENT") or {}
        if str(header.get("STATUS") or "").upper() != "SUCCESS":
            # CONFIRM with IDSPay: how "no record at CRIF" looks; then it should become NO_HIT.
            raise PermanentError("CRIF returned no report", code=f"crif_{_code(header.get('STATUS'))}")
        scores = ((report.get("REPORT-DATA") or {}).get("STANDARD-DATA") or {}).get("SCORE") or []
        score = str((scores[0] or {}).get("VALUE") or "") if scores and isinstance(scores[0], dict) else ""
        return ReportResult(
            ReportOutcome.SUCCESS,
            report_ref=str(header.get("REPORT-ID") or ""),
            pdf_bytes=render_pdf(body),
            score=score,
        )

    def _payload(self, applicant: Applicant) -> dict:
        digits = re.sub(r"\D", "", applicant.mobile or "")
        if len(digits) != 12 or not digits.startswith("91"):
            raise PermanentError("an Indian mobile number is required", code="mobile_not_indian")
        first, last = split_name(applicant.full_name)
        if not first:
            raise PermanentError("the name is required", code="applicant_incomplete")
        return {
            "api_id": settings.IDSPAY_API_ID,
            "api_key": settings.IDSPAY_API_KEY,
            "token_id": settings.IDSPAY_TOKEN_ID,
            "mobile_no": digits[2:],
            "name_lookup": settings.CRIF_NAME_LOOKUP,
            "first_name": first,
            "last_name": last,
        }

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
            raise TransientError("crif: network error", code="provider_timeout") from exc
        if resp.status_code in (401, 403):
            logger.error(
                "crif: authentication failed (status %s) - check IDSPAY_* settings", resp.status_code
            )
            raise PermanentError("crif: authentication failed", code="provider_auth")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientError("crif: temporary error", code=f"provider_http_{resp.status_code}")
        try:
            body = resp.json()
        except ValueError:
            body = None
        if resp.status_code != 200 or not isinstance(body, dict):
            code = f"crif_http_{resp.status_code}"
            raise PermanentError(f"crif: unexpected response ({code})", code=code)
        status = body.get("status") if isinstance(body.get("status"), dict) else {}
        if str(status.get("type") or "").lower() != "success" or str(status.get("code")) != "200":
            code = f"crif_{_code(status.get('message') or body.get('message'))}"
            raise PermanentError(f"crif: request rejected ({code})", code=code)
        return body
