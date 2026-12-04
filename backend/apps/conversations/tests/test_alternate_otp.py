"""Alternate number proved by a WhatsApp code: details are fetched first, shown only after the code."""

import pytest

from apps.audit.models import AuditLog
from apps.conversations import alt_otp
from apps.conversations.models import ConversationState as S
from apps.customers.models import Customer
from apps.messaging.gateway.mock import MockWhatsAppGateway
from apps.messaging.models import MessageLog
from apps.reports.models import ReportRequest

from .test_alternate_mobile import ALT, OWN_NO_RECORD, fetched_mobiles, say, start, state, texts  # noqa: F401

pytestmark = pytest.mark.django_db
ALT_E164 = "919876540017"


@pytest.fixture(autouse=True)
def otp_mode(settings):
    settings.CREDIT_PROVIDER = "mock_no_otp"
    settings.PREFILL_BY_MOBILE = True
    settings.PREFILL_MAX_PER_DAY = 10
    settings.ALT_MOBILE_VERIFY = "otp"


@pytest.fixture
def codes(monkeypatch):
    """(number, code) of every code sent."""
    sent = []
    real = MockWhatsAppGateway.send_otp

    def spy(self, to, template, language, code):
        sent.append((to, code))
        return real(self, to, template, language, code)

    monkeypatch.setattr(MockWhatsAppGateway, "send_otp", spy)
    return sent


def send_number():
    start()
    r = say(OWN_NO_RECORD, button="alt_number")
    assert "10-digit mobile number" in texts(r) and "you allow us" in texts(r)
    return say(OWN_NO_RECORD, ALT)


def wrong(code):
    return "000000" if code != "000000" else "111111"


def test_details_are_shown_and_used_only_after_the_code(codes, fetched_mobiles):  # noqa: F811
    r = send_number()
    shown = texts(r)
    assert "sent a 6-digit code" in shown and "+91 98******17" in shown
    assert "RAHUL" not in shown and "PFILL" not in shown
    assert state(OWN_NO_RECORD) == S.VERIFY_ALT_OTP
    [(to, code)] = codes
    assert to == ALT_E164 and code not in shown  # goes to the other number, never to this chat

    r = say(OWN_NO_RECORD, code)
    assert "RAHUL SHARMA" in texts(r) and "Is this you?" in texts(r)
    say(OWN_NO_RECORD, button="confirm")
    assert ReportRequest.objects.get().applicant_mobile == ALT_E164 and fetched_mobiles == [ALT_E164]
    assert AuditLog.objects.get(action="report.alternate_mobile").changes == {"verified_by": "otp"}
    logged = " ".join(MessageLog.objects.values_list("body_redacted", flat=True))
    assert code not in logged and "40017" not in logged


def test_number_typed_before_the_permission_text_is_not_looked_up(codes):
    start()
    assert "you allow us" in texts(say(OWN_NO_RECORD, ALT))
    assert codes == [] and AuditLog.objects.filter(action="report.prefill").count() == 1


def test_three_wrong_codes_discard_the_details(codes):
    send_number()
    bad = wrong(codes[0][1])
    assert "2 attempt(s) left" in texts(say(OWN_NO_RECORD, bad))
    say(OWN_NO_RECORD, bad)
    r = say(OWN_NO_RECORD, bad)
    assert "Too many incorrect codes" in texts(r) and "RAHUL" not in texts(r)
    assert state(OWN_NO_RECORD) == S.ASK_NAME
    assert AuditLog.objects.filter(action="report.alternate_mobile_rejected").count() == 1
    assert Customer.objects.by_wa_id(OWN_NO_RECORD).get().pan == ""


def test_expired_code_then_resend(codes):
    send_number()
    alt_otp.clear(Customer.objects.by_wa_id(OWN_NO_RECORD).get())  # as after 10 minutes
    r = say(OWN_NO_RECORD, codes[0][1])
    assert "expired" in texts(r) and r[-1]["buttons"] == ["resend", "alt_number", "type_details"]
    say(OWN_NO_RECORD, button="resend")
    assert len(codes) == 2
    assert "Is this you?" in texts(say(OWN_NO_RECORD, codes[1][1]))


def test_wrong_guesses_do_not_extend_the_code(codes, monkeypatch):
    send_number()
    now = alt_otp.time.time()
    say(OWN_NO_RECORD, wrong(codes[0][1]))
    monkeypatch.setattr(alt_otp.time, "time", lambda: now + alt_otp.TTL + 1)
    customer = Customer.objects.by_wa_id(OWN_NO_RECORD).get()
    assert alt_otp.verify(customer, ALT_E164, codes[0][1]) == ("expired", 0)


def test_changing_language_does_not_send_another_code(codes, settings):
    send_number()
    settings.WHATSAPP_ASK_LANGUAGE = True
    say(OWN_NO_RECORD, "LANGUAGE")
    r = say(OWN_NO_RECORD, button="lang_en")
    assert "6-digit code" in texts(r) and len(codes) == 1


def test_another_number_can_be_tried_from_the_code_step(codes):
    send_number()
    say(OWN_NO_RECORD, button="alt_number")
    assert state(OWN_NO_RECORD) == S.ASK_ALT_MOBILE
    say(OWN_NO_RECORD, "9876540027")
    assert [to for to, _ in codes] == [ALT_E164, "919876540027"]
    if codes[0][1] != codes[1][1]:
        assert "not correct" in texts(say(OWN_NO_RECORD, codes[0][1]))  # old number's code is useless


def test_code_that_cannot_be_sent_never_skips_the_check(monkeypatch):
    from apps.core.integrations import PermanentError

    def fail(*a, **k):
        raise PermanentError("not on WhatsApp", code="131026")

    monkeypatch.setattr(MockWhatsAppGateway, "send_otp", fail)
    r = send_number()
    assert "couldn't send a verification code" in texts(r) and "RAHUL" not in texts(r)
    assert r[-1]["buttons"] == ["alt_number", "type_details", "reset"]
    assert state(OWN_NO_RECORD) == S.ASK_ALT_MOBILE


def test_sends_are_capped_per_number(codes):
    send_number()
    for _ in range(alt_otp.MAX_SENDS_PER_NUMBER):
        r = say(OWN_NO_RECORD, button="resend")
    assert len(codes) == alt_otp.MAX_SENDS_PER_NUMBER and "couldn't send" in texts(r)


def test_cloud_api_payload(monkeypatch):
    from apps.messaging.gateway.cloud_api import CloudApiWhatsAppGateway

    sent = {}
    monkeypatch.setattr(
        CloudApiWhatsAppGateway, "_send", lambda self, to, payload: sent.update(to=to, **payload)
    )
    gw = CloudApiWhatsAppGateway.__new__(CloudApiWhatsAppGateway)
    gw.send_otp(ALT_E164, "otp_verification_v1", "en", "123456")
    body, button = sent["template"]["components"]
    assert sent["to"] == ALT_E164 and body["parameters"][0]["text"] == "123456"
    assert (button["sub_type"], button["index"], button["parameters"][0]["text"]) == ("url", "0", "123456")


def test_tries_start_afresh_with_the_next_request(codes):
    start()
    say(OWN_NO_RECORD, button="alt_number")
    say(OWN_NO_RECORD, "9876540019")
    say(OWN_NO_RECORD, "9876540029")  # both tries used
    assert state(OWN_NO_RECORD) == S.ASK_NAME
    say(OWN_NO_RECORD, "CANCEL")
    assert start()[-1]["buttons"] == ["alt_number", "type_details", "reset"]
