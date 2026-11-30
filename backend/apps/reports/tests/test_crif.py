"""CRIF High Mark via IDSPay next to CIBIL: request format, PDF from crif-pdf-engine, errors, retries, the
"CIBIL or CRIF" choice and the whole WhatsApp journey. HTTP is faked; the PDF engine really runs.
Responses have the structure of the sample supplied on 2026-11-30, with made-up values."""

import copy

import pytest
import requests

from apps.core.integrations import PermanentError, TransientError
from apps.messaging.dev import simulate_inbound
from apps.reports.models import ReportRequest, ReportStatus, ReportType
from apps.reports.providers import enabled_report_types, get_provider, idspay_crif, surepass
from apps.reports.providers.base import Applicant, ReportOutcome
from apps.reports.providers.idspay_crif import IdsPayCrifProvider, split_name
from apps.reports.tests.test_prefill_provider import SUREPASS_PREFILL

BASE = "https://api.idspay.example"
CRIF_OK = {
    "data": {
        "result_json": {
            "parsed_data": {
                "B2C-REPORT": {
                    "HEADER-SEGMENT": {
                        "STATUS": "SUCCESS",
                        "REPORT-ID": "CCR-TEST-1",
                        "DATE-OF-ISSUE": "29-11-2026",
                        "DATE-OF-REQUEST": "29-11-2026",
                    },
                    "REPORT-DATA": {
                        "STANDARD-DATA": {
                            "SCORE": [{"NAME": "PERFORM CONSUMER 2.2", "VALUE": "701", "FACTORS": []}],
                            "DEMOGS": {"VARIATIONS": []},
                            "TRADELINES": [],
                            "INQUIRY-HISTORY": [],
                        },
                        "ACCOUNTS-SUMMARY": {},
                    },
                    "REQUEST-DATA": {
                        "APPLICANT-SEGMENT": {
                            "FIRST-NAME": "ANITA",
                            "LAST-NAME": "DESAI",
                            "PHONES": [{"TYPE": "P01", "VALUE": "9800077701"}],
                        }
                    },
                }
            }
        }
    },
    "status": {"code": 200, "type": "success", "message": "success"},
    "message": "success",
}


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSession:
    def __init__(self, post=None):
        self.posts = []
        self._post = post or FakeResponse(200, CRIF_OK)

    def post(self, url, **kw):
        self.posts.append((url, kw))
        if "prefill-by-mobile" in url:
            return FakeResponse(200, SUREPASS_PREFILL)
        if isinstance(self._post, Exception):
            raise self._post
        return self._post


@pytest.fixture(autouse=True)
def configured(settings):
    settings.IDSPAY_BASE_URL = BASE
    settings.IDSPAY_API_ID = "api-id"
    settings.IDSPAY_API_KEY = "api-key-secret"
    settings.IDSPAY_TOKEN_ID = "token-secret"
    settings.CRIF_NAME_LOOKUP = 0


def applicant(**kw):
    data = {"full_name": "ANITA DESAI", "pan": "", "dob": None, "mobile": "919800077701"}
    return Applicant(**{**data, **kw})


# --- adapter ---------------------------------------------------------------------------------------------


def test_request_matches_the_supplied_client_and_the_pdf_is_generated_here():
    session = FakeSession()
    result = IdsPayCrifProvider(session=session).fetch_report_without_otp(applicant(), "consent-1")
    ((url, kw),) = session.posts
    assert url == f"{BASE}/crif/Credit-ScoreV4"
    assert kw["json"] == {
        "api_id": "api-id",
        "api_key": "api-key-secret",
        "token_id": "token-secret",
        "mobile_no": "9800077701",
        "name_lookup": 0,
        "first_name": "ANITA",
        "last_name": "DESAI",
    }
    assert (
        result.outcome == ReportOutcome.SUCCESS
        and result.score == "701"
        and result.report_ref == "CCR-TEST-1"
    )
    assert result.pdf_bytes.startswith(b"%PDF-") and len(result.pdf_bytes) > 2000


def test_needs_only_the_name():
    p = IdsPayCrifProvider(session=FakeSession())
    assert (
        p.required_fields == frozenset({"full_name"}) and p.requires_otp is False and not p.supports_prefill
    )


@pytest.mark.parametrize(
    ("full", "first", "last"),
    [
        ("ANITA DESAI", "ANITA", "DESAI"),
        ("RAVI KUMAR SHARMA", "RAVI", "KUMAR SHARMA"),
        ("VIKRAM", "VIKRAM", ""),
    ],
)
def test_split_name(full, first, last):
    assert split_name(full) == (first, last)


def test_a_retry_renders_again_instead_of_paying_for_a_second_report():
    session = FakeSession()
    provider = IdsPayCrifProvider(session=session)
    provider.fetch_report_without_otp(applicant(), "c-2")
    provider.fetch_report_without_otp(applicant(), "c-2")
    assert len(session.posts) == 1


def no_report():
    body = copy.deepcopy(CRIF_OK)
    body["data"]["result_json"]["parsed_data"]["B2C-REPORT"]["HEADER-SEGMENT"]["STATUS"] = "NO-HIT"
    return body


@pytest.mark.parametrize(
    ("response", "error", "code"),
    [
        (
            FakeResponse(200, {"status": {"code": 400, "type": "error", "message": "Invalid Token"}}),
            PermanentError,
            "crif_invalid_token",
        ),
        (FakeResponse(401, {}), PermanentError, "provider_auth"),
        (FakeResponse(502, None), TransientError, "provider_http_502"),
        (FakeResponse(200, None), PermanentError, "crif_http_200"),
        (FakeResponse(200, no_report()), PermanentError, "crif_no_hit"),
        (requests.exceptions.ReadTimeout(), TransientError, "provider_timeout"),
    ],
)
def test_api_errors_map_to_retryable_or_final(response, error, code):
    with pytest.raises(error) as exc:
        IdsPayCrifProvider(session=FakeSession(post=response)).fetch_report_without_otp(applicant(), "c")
    assert exc.value.code == code


def test_no_paid_call_when_the_pdf_engine_is_missing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_engine(name, *a, **kw):
        if name == "pdf_engine":
            raise ImportError("No module named 'pdf_engine'")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(idspay_crif, "_engine_ok", False)
    monkeypatch.setattr(builtins, "__import__", no_engine)
    session = FakeSession()
    with pytest.raises(PermanentError) as exc:
        IdsPayCrifProvider(session=session).fetch_report_without_otp(applicant(), "c-3")
    assert exc.value.code == "pdf_engine_missing" and session.posts == []


def test_incomplete_settings_never_call(settings):
    settings.IDSPAY_TOKEN_ID = ""
    session = FakeSession()
    with pytest.raises(PermanentError) as exc:
        IdsPayCrifProvider(session=session).fetch_report_without_otp(applicant(), "c-4")
    assert exc.value.code == "provider_not_configured" and session.posts == []


# --- choice and journey ----------------------------------------------------------------------------------


def test_crif_is_offered_only_when_configured(settings):
    settings.CRIF_PROVIDER = ""
    assert enabled_report_types() == ["cibil"]
    settings.CRIF_PROVIDER = "idspay"
    assert enabled_report_types() == ["cibil", "crif"] and get_provider("crif").name == "idspay_crif"


@pytest.mark.django_db
def test_customer_chooses_crif_prefill_fills_the_name_and_idspay_makes_the_report(settings, monkeypatch):
    settings.CRIF_PROVIDER = "idspay"
    settings.CREDIT_PROVIDER = "mock_no_otp"
    settings.PREFILL_PROVIDER = "surepass"
    settings.PREFILL_BY_MOBILE = True
    settings.SUREPASS_API_TOKEN = "aaa.bbb.ccc"
    settings.CRIF_REPORT_PRICE_PAISE = 14900
    session = FakeSession()
    monkeypatch.setattr(idspay_crif.requests, "Session", lambda: session)
    monkeypatch.setattr(surepass.requests, "Session", lambda: session)
    wa = "919800077701"

    def say(text=None, button=None):
        replies = simulate_inbound(wa, text=text, reply_id=button)
        return " || ".join(r.get("body", "") for r in replies), replies

    text, replies = say("Hi")
    assert "Which credit report" in text and replies[-1]["buttons"] == ["cibil", "crif"]
    assert not ReportRequest.objects.exists()

    text, _ = say(button="crif")
    req = ReportRequest.objects.get()
    assert req.report_type == ReportType.CRIF and req.price_paise == 14900
    assert "₹149" in text  # the consent states the CRIF price

    text, _ = say(button="agree")
    assert "Is this you?" in text and "ANITA DESAI" in text  # Surepass prefill

    text, _ = say(button="confirm")
    assert "fetching your credit report" in text
    crif_calls = [kw["json"] for url, kw in session.posts if url.endswith("/Credit-ScoreV4")]
    assert len(crif_calls) == 1
    assert (crif_calls[0]["first_name"], crif_calls[0]["last_name"], crif_calls[0]["mobile_no"]) == (
        "ANITA",
        "DESAI",
        "9800077701",
    )
    req.refresh_from_db()
    assert req.report_status == ReportStatus.GENERATED and req.provider_name == "idspay_crif"
    assert req.payment_links.get().amount_paise == 14900


@pytest.mark.django_db
def test_choosing_cibil_keeps_the_cibil_flow(settings):
    settings.CRIF_PROVIDER = "mock"
    settings.CREDIT_PROVIDER = "mock_no_otp"
    settings.PREFILL_BY_MOBILE = True
    wa = "919800077702"
    simulate_inbound(wa, text="Hi")
    replies = simulate_inbound(wa, text="CIBIL")
    req = ReportRequest.objects.get()
    assert req.report_type == ReportType.CIBIL and req.price_paise == 9900
    assert "Do you agree?" in replies[-1]["body"]


@pytest.mark.django_db
def test_anything_else_asks_again(settings):
    settings.CRIF_PROVIDER = "mock"
    wa = "919800077703"
    simulate_inbound(wa, text="Hi")
    replies = simulate_inbound(wa, text="hmm")
    assert "Which credit report" in replies[-1]["body"] and not ReportRequest.objects.exists()
