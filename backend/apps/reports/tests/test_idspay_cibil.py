"""TransUnion CIBIL via IDSPay ("transunion-Score-Hybrid"): request format, PDF from cibil-pdf-engine, errors,
retries and the whole WhatsApp journey. HTTP is faked; the PDF engine really runs.
Responses have the structure of the sample supplied on 2026-11-30, with made-up values."""

import copy
from datetime import date

import pytest
import requests

from apps.core.integrations import PermanentError, TransientError
from apps.messaging.dev import simulate_inbound
from apps.reports.models import ReportRequest, ReportStatus
from apps.reports.providers import get_provider, idspay_cibil, surepass
from apps.reports.providers.base import Applicant, ReportOutcome
from apps.reports.providers.idspay_cibil import IdsPayCibilProvider, split_name
from apps.reports.tests.test_prefill_provider import SUREPASS_PREFILL

BASE = "https://api.idspay.example"
_SOURCE = {"Bureau": {"symbol": "CIBIL"}, "InquiryDate": "2026-11-30+05:30"}
TRUELINK = {
    "ReferenceKey": "90000000001",
    "Borrower": {
        "BorrowerName": {"Name": {"Forename": "ANITA DESAI"}, "Source": _SOURCE},
        "Birth": {"date": "1990-01-31+05:30"},
        "Gender": "Female",
        "CreditScore": {
            "riskScore": "765",
            "scoreName": "CIBILTransUnionScore3",
            "CreditScoreFactor": [{"FactorText": ["explain: Pay on time."], "bureauCode": "39"}],
        },
        "IdentifierPartition": {"Identifier": [{"ID": {"Id": "ABCPD1234E", "IdentifierName": "TaxId"}}]},
        "BorrowerTelephone": [{"PhoneType": {"symbol": "01"}, "PhoneNumber": {"Number": "9800077701"}}],
        "EmailAddress": [{"Email": "ANITA@EXAMPLE.COM"}],
        "BorrowerAddress": [
            {
                "CreditAddress": {"StreetAddress": "1 TEST STREET", "PostalCode": "100001", "Region": "27"},
                "dateReported": "2025-01-15+05:30",
            }
        ],
    },
    "TradeLinePartition": [
        {
            "Tradeline": {
                "creditorName": "TEST BANK",
                "accountNumber": "000011112222",
                "dateOpened": "2020-01-01+05:30",
                "dateReported": "2026-11-01+05:30",
                "highBalance": "50000",
                "currentBalance": "12000",
                "AccountDesignator": {"symbol": "1"},
                "GrantedTrade": {
                    "AccountType": {"symbol": "10"},
                    "amountPastDue": "0",
                    "PayStatusHistory": {"MonthlyPayStatus": [{"date": "2026-11-01+05:30", "status": "0"}]},
                },
            },
            "accountTypeSymbol": "10",
        }
    ],
    "InquiryPartition": [
        {
            "Inquiry": {
                "subscriberName": "TEST BANK",
                "inquiryDate": "2026-06-01+05:30",
                "inquiryType": "10",
                "amount": "10000",
            }
        }
    ],
}
CIBIL_OK = {
    "data": {
        "status": "success",
        "charged": True,
        "error_code": None,
        "client_key": "TESTCLIENTKEY",
        "steps": [
            {
                "name": "GetCustomerAssets",
                "step": 3,
                "status": "success",
                "response": {
                    "GetCustomerAssetsResponse": {
                        "GetCustomerAssetsSuccess": {"Asset": {"TrueLinkCreditReport": TRUELINK}}
                    }
                },
            }
        ],
        "report_summary": {"credit_score": 765, "control_number": "90000000001", "report_date": "30/11/2026"},
        "pdf_url": "https://provider.example/never-downloaded.pdf",
    },
    "status": {"code": 200, "type": "success", "message": "CIBIL report ready."},
    "message": "CIBIL report ready.",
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
        self._post = post or FakeResponse(200, CIBIL_OK)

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


def applicant(**kw):
    data = {
        "full_name": "ANITA KUMARI DESAI",
        "pan": "ABCPD1234E",
        "dob": date(1990, 1, 31),
        "mobile": "919800077701",
        "gender": "F",
    }
    return Applicant(**{**data, **kw})


# --- adapter ---------------------------------------------------------------------------------------------


def test_request_matches_the_supplied_client_and_the_pdf_is_generated_here():
    session = FakeSession()
    result = IdsPayCibilProvider(session=session).fetch_report_without_otp(applicant(), "consent-1")
    ((url, kw),) = session.posts
    assert url == f"{BASE}/srv5/transunion-Score-Hybrid"
    assert kw["json"] == {
        "api_id": "api-id",
        "api_key": "api-key-secret",
        "token_id": "token-secret",
        "forename": "ANITA",
        "surname": "DESAI",
        "phone_number": "9800077701",
        "gender": "Female",
        "pan_id": "ABCPD1234E",
        "dob": "1990-01-31",
        "generate_xaler_reports": "Y",
    }
    assert kw["timeout"] == (10, 180)
    assert result.outcome == ReportOutcome.SUCCESS and result.score == "765"
    assert result.report_ref == "90000000001"
    assert result.pdf_bytes.startswith(b"%PDF-") and len(result.pdf_bytes) > 2000


def test_email_is_sent_only_when_known():
    session = FakeSession()
    IdsPayCibilProvider(session=session).fetch_report_without_otp(applicant(email="a@example.com"), "c-e")
    assert session.posts[0][1]["json"]["email"] == "a@example.com"


def test_needs_name_pan_dob_and_gender():
    p = IdsPayCibilProvider(session=FakeSession())
    assert p.required_fields == frozenset({"full_name", "pan", "dob", "gender"})
    assert p.requires_otp is False and not p.supports_prefill


@pytest.mark.parametrize("missing", [{"dob": None}, {"gender": ""}, {"pan": ""}, {"full_name": " "}])
def test_incomplete_details_never_call(missing):
    session = FakeSession()
    with pytest.raises(PermanentError) as exc:
        IdsPayCibilProvider(session=session).fetch_report_without_otp(applicant(**missing), "c-i")
    assert exc.value.code == "applicant_incomplete" and session.posts == []


@pytest.mark.parametrize(
    ("full", "fore", "sur"),
    [
        ("ANITA DESAI", "ANITA", "DESAI"),
        ("RAVI KUMAR SHARMA", "RAVI", "SHARMA"),
        ("VIKRAM", "VIKRAM", "VIKRAM"),
    ],
)
def test_split_name(full, fore, sur):
    assert split_name(full) == (fore, sur)


def test_a_retry_renders_again_instead_of_paying_for_a_second_report():
    session = FakeSession()
    provider = IdsPayCibilProvider(session=session)
    provider.fetch_report_without_otp(applicant(), "c-2")
    provider.fetch_report_without_otp(applicant(), "c-2")
    assert len(session.posts) == 1


def no_report():
    body = copy.deepcopy(CIBIL_OK)
    body["data"]["steps"] = []
    body["data"].pop("report_summary")
    return body


IV_PENDING = {
    "status": "failed",
    "response": {"error": {"error_code": "IV_IN_PROGRESS", "charged": False, "message": "pending"}},
}


@pytest.mark.parametrize(
    ("response", "error", "code"),
    [
        (
            FakeResponse(200, {"status": {"code": 400, "type": "error", "message": "Invalid Token"}}),
            PermanentError,
            "cibil_invalid_token",
        ),
        (
            FakeResponse(200, {"data": {"status": "failed", "error_code": "PAN_MISMATCH"}, "status": {}}),
            PermanentError,
            "cibil_pan_mismatch",
        ),
        (FakeResponse(200, IV_PENDING), PermanentError, "cibil_iv_pending"),
        (FakeResponse(200, {"data": {"status": "pending"}}), PermanentError, "cibil_iv_pending"),
        (FakeResponse(401, {}), PermanentError, "provider_auth"),
        (FakeResponse(502, None), TransientError, "provider_http_502"),
        (FakeResponse(200, None), PermanentError, "cibil_http_200"),
        (FakeResponse(200, no_report()), PermanentError, "report_missing"),
        (requests.exceptions.ReadTimeout(), TransientError, "provider_timeout"),
    ],
)
def test_api_errors_map_to_retryable_or_final(response, error, code):
    with pytest.raises(error) as exc:
        IdsPayCibilProvider(session=FakeSession(post=response)).fetch_report_without_otp(applicant(), "c")
    assert exc.value.code == code


def test_no_paid_call_when_the_pdf_engine_is_missing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_engine(name, *a, **kw):
        if name == "cibil_pdf_engine":
            raise ImportError("No module named 'cibil_pdf_engine'")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(idspay_cibil, "_engine_ok", False)
    monkeypatch.setattr(builtins, "__import__", no_engine)
    session = FakeSession()
    with pytest.raises(PermanentError) as exc:
        IdsPayCibilProvider(session=session).fetch_report_without_otp(applicant(), "c-3")
    assert exc.value.code == "pdf_engine_missing" and session.posts == []


def test_incomplete_settings_never_call(settings):
    settings.IDSPAY_TOKEN_ID = ""
    session = FakeSession()
    with pytest.raises(PermanentError) as exc:
        IdsPayCibilProvider(session=session).fetch_report_without_otp(applicant(), "c-4")
    assert exc.value.code == "provider_not_configured" and session.posts == []


def test_selected_with_credit_provider_idspay(settings):
    settings.CREDIT_PROVIDER = "idspay"
    assert get_provider("cibil").name == "idspay_cibil"


# --- journey ---------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_prefill_fills_name_pan_gender_bot_asks_dob_and_idspay_makes_the_report(settings, monkeypatch):
    settings.CREDIT_PROVIDER = "idspay"
    settings.CRIF_PROVIDER = ""
    settings.PREFILL_PROVIDER = "surepass"
    settings.PREFILL_BY_MOBILE = True
    settings.SUREPASS_API_TOKEN = "aaa.bbb.ccc"
    session = FakeSession()
    monkeypatch.setattr(idspay_cibil.requests, "Session", lambda: session)
    monkeypatch.setattr(surepass.requests, "Session", lambda: session)
    wa = "919800077701"

    def say(text=None, button=None):
        replies = simulate_inbound(wa, text=text, reply_id=button)
        return " || ".join(r.get("body", "") for r in replies)

    say("Hi")
    assert "Is this you?" in say(button="agree")  # Surepass prefill: name, PAN, gender
    assert "date of birth" in say(button="confirm")
    text = say("31-01-1990")
    if "Is this correct?" in text:  # some flows confirm the full details once more
        text = say(button="confirm")
    assert "fetching your credit report" in text
    calls = [kw["json"] for url, kw in session.posts if url.endswith("/transunion-Score-Hybrid")]
    assert len(calls) == 1
    sent = calls[0]
    assert (sent["forename"], sent["surname"], sent["pan_id"], sent["gender"], sent["dob"]) == (
        "ANITA",
        "DESAI",
        "ABCPD1234E",
        "Female",
        "1990-01-31",
    )
    assert sent["phone_number"] == "9800077701"
    req = ReportRequest.objects.get()
    assert req.report_status == ReportStatus.GENERATED and req.provider_name == "idspay_cibil"
