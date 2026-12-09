"""PAN card photo or PDF instead of typing. Every card here is made up and drawn by the test itself."""

import io
import shutil
from datetime import date

import pytest
from django.core.cache import cache
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from apps.accounts.models import Role
from apps.audit.models import AuditLog
from apps.conversations import pan_card
from apps.conversations.models import Conversation
from apps.conversations.models import ConversationState as S
from apps.conversations.pan_card import PanCard, PdfLocked, parse
from apps.core.testing.api import client_for
from apps.customers.documents import purge_expired_documents
from apps.customers.models import Customer, CustomerDocument
from apps.messaging.dev import simulate_inbound
from apps.messaging.gateway.mock import INBOUND_MEDIA_KEY
from apps.messaging.models import MessageLog
from apps.reports.providers.mock import MockDirectCreditReportProvider
from apps.reports.storage import ReportStorage

WA = "919800055551"
PHOTO = b"\x89PNG\r\n\x1a\n" + b"made-up picture"
CARD = PanCard("ABCPS1234F", "RAHUL KUMAR SHARMA", date(1990, 1, 15))
NEW_CARD = """INCOME TAX DEPARTMENT   GOVT. OF INDIA
Permanent Account Number Card
ABCPS1234F
नाम / Name
RAHUL KUMAR SHARMA
Father's Name
SURESH SHARMA
Date of Birth
15/01/1990
Signature"""
OLD_CARD = """INCOME TAX DEPARTMENT
GOVT. OF INDIA
RAHUL KUMAR SHARMA
SURESH SHARMA
15/01/1990
Permanent Account Number
ABCPS1234F"""


# --- reading the text ------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [NEW_CARD, OLD_CARD, NEW_CARD.replace("ABCPS1234F", "A8CPSI234F |")])
def test_both_card_designs_are_read(text):
    assert parse(text) == CARD


def test_never_takes_the_fathers_name_or_another_id():
    assert parse(NEW_CARD.replace("RAHUL KUMAR SHARMA\n", "")).full_name == ""
    assert parse(OLD_CARD.replace("RAHUL KUMAR SHARMA\n", "")).full_name == ""
    assert parse("GOVERNMENT OF INDIA\nRAHUL SHARMA\nDOB: 15/01/1990\n1234 5678 9012") is None
    assert parse(NEW_CARD.replace("ABCPS1234F", "ABCCS1234F")) is None  # a company's PAN


# --- reading the file ------------------------------------------------------------------------------------


def draw_card() -> Image.Image:
    image = Image.new("RGB", (1000, 630), (225, 235, 245))
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(OLD_CARD.splitlines()):
        draw.text((50, 40 + i * 75), line, font=ImageFont.load_default(36), fill=(20, 20, 20))
    return image


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract is installed in the Docker image only")
@pytest.mark.parametrize(("fmt", "turn"), [("JPEG", 0), ("PNG", 90), ("PDF", 0)])
def test_photo_and_scanned_pdf_are_read(fmt, turn):
    out = io.BytesIO()
    draw_card().rotate(turn, expand=True).save(out, fmt)
    assert pan_card.read(out.getvalue()) == CARD


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract is installed in the Docker image only")
def test_card_scanned_small_on_an_a4_page():
    page = Image.new("RGB", (2480, 3508), "white")  # A4 at 300 dpi, card in the top corner
    page.paste(draw_card().resize((850, 535)), (180, 220))
    out = io.BytesIO()
    page.save(out, "PDF", resolution=300)
    assert pan_card.read(out.getvalue()) == CARD


def test_files_that_are_not_a_card(monkeypatch):
    assert pan_card.read(b"hello") is None
    assert pan_card.read(b"%PDF-1.4 broken") is None
    monkeypatch.setattr(pan_card, "MAX_PIXELS", 10)
    out = io.BytesIO()
    draw_card().save(out, "PNG")
    assert pan_card.read(out.getvalue()) is None


def test_pdf_with_text_and_locked_pdf():
    from reportlab.lib.pdfencrypt import StandardEncryption
    from reportlab.pdfgen.canvas import Canvas

    def pdf(**kw):
        out = io.BytesIO()
        canvas = Canvas(out, **kw)
        for i, line in enumerate(OLD_CARD.splitlines()):
            canvas.drawString(50, 700 - i * 20, line)
        canvas.save()
        return out.getvalue()

    assert pan_card.read(pdf()) == CARD
    with pytest.raises(PdfLocked):
        pan_card.read(pdf(encrypt=StandardEncryption("15011990")))


# --- the chat --------------------------------------------------------------------------------------------


@pytest.fixture
def chat(db, settings, monkeypatch):
    settings.CREDIT_PROVIDER = "mock_no_otp"
    settings.PREFILL_BY_MOBILE = False
    monkeypatch.setattr(
        MockDirectCreditReportProvider, "required_fields", frozenset({"full_name", "pan", "dob", "gender"})
    )
    cache.set(INBOUND_MEDIA_KEY + "m1", PHOTO)
    monkeypatch.setattr(pan_card, "read", lambda content: CARD)


def say(text=None, button=None):
    return simulate_inbound(WA, text=text, reply_id=button)


def send_card(media_id="m1", kind="image"):
    return simulate_inbound(WA, text=media_id, msg_type=kind)


def texts(replies):
    return " || ".join(r.get("body", "") for r in replies)


def customer():
    return Customer.objects.by_wa_id(WA).get()


def state():
    return Conversation.objects.get(customer=customer()).state


@pytest.mark.parametrize("kind", ["image", "document"])
def test_card_fills_everything_but_gender(chat, kind):
    asked = texts(say("hi"))
    assert "photo or PDF of your PAN card" in asked and "encrypted for 30 days" in asked
    r = send_card(kind=kind)
    assert "read your PAN card" in texts(r) and "gender" in texts(r) and state() == S.ASK_EXTRA
    shown = texts(say(button="male"))
    # In full: a misread character must be visible to the customer.
    assert "RAHUL KUMAR SHARMA" in shown and "ABCPS1234F" in shown and "15-01-1990" in shown
    logged = " ".join(MessageLog.objects.values_list("body_redacted", flat=True))
    assert "ABCPS1234F" not in logged and "15-01-1990" not in logged and "m1" not in logged
    assert "Do you agree" in texts(say(button="confirm"))
    assert (customer().pan, customer().dob) == ("ABCPS1234F", "1990-01-15")


def test_card_at_the_pan_question_and_edit_asks_everything_again(chat):
    say("hi")
    assert "photo or PDF" in texts(say("Wrong Name"))
    assert state() == S.ASK_PAN
    send_card()
    say(button="male")
    assert customer().full_name == "RAHUL KUMAR SHARMA"
    say(button="edit")
    assert state() == S.ASK_NAME


def test_what_could_not_be_read_is_asked(chat, monkeypatch):
    monkeypatch.setattr(pan_card, "read", lambda content: PanCard("ABCPS1234F", "RAHUL SHARMA"))
    say("hi")
    assert "date of birth" in texts(send_card()) and state() == S.ASK_DOB


def test_another_persons_card_replaces_the_old_details(chat, monkeypatch):
    say("hi")
    send_card()
    say(button="male")
    say(button="edit")
    monkeypatch.setattr(pan_card, "read", lambda content: PanCard("XYZPK9876L"))
    send_card()
    c = customer()
    assert (c.pan, c.full_name, c.dob, c.gender) == ("XYZPK9876L", "", "", "") and state() == S.ASK_NAME


def test_unreadable_locked_or_missing_files_keep_the_question(chat, monkeypatch):
    say("hi")
    assert "couldn't read" in texts(send_card("gone"))
    monkeypatch.setattr(pan_card, "read", lambda content: None)
    assert "couldn't read" in texts(send_card())

    def locked(content):
        raise PdfLocked

    monkeypatch.setattr(pan_card, "read", locked)
    assert "locked" in texts(send_card())
    assert state() == S.ASK_NAME and not customer().pan
    monkeypatch.setattr("apps.conversations.bot.PAN_CARD_MAX_PER_DAY", 3)
    assert "more photos today" in texts(send_card())


def test_photos_are_ignored_elsewhere_or_when_switched_off(chat, settings):
    say("hi")
    send_card()
    assert state() == S.ASK_EXTRA and "read your PAN card" in texts(send_card())  # gender step: read again
    say(button="male")
    say(button="confirm")
    assert "can't use a photo or file at this step" in texts(send_card())  # consent step
    settings.PAN_CARD_UPLOAD = False
    say("RESET")
    assert "photo or PDF" not in texts(say("hi"))
    assert "only read text" in texts(send_card()) and not customer().pan


# --- the card kept for staff -----------------------------------------------------------------------------


def test_card_is_kept_encrypted_and_only_admins_open_it_audited(chat, settings):
    say("hi")
    send_card()
    doc = CustomerDocument.objects.get()
    assert doc.details_read and doc.content_type == "image/png"
    assert ReportStorage().read(doc.storage_key, expected_sha256=doc.sha256) == PHOTO
    raw = (settings.PRIVATE_STORAGE_ROOT / doc.storage_key[:2] / doc.storage_key).read_bytes()
    assert PHOTO not in raw  # encrypted on disk
    url = f"/api/v1/customers/{doc.customer_id}/documents"

    admin, _ = client_for(Role.ADMIN)
    listed = admin.get(url).json()
    assert [d["id"] for d in listed] == [str(doc.pk)] and not AuditLog.objects.filter(
        action="customer.document_viewed"
    )
    opened = admin.get(f"{url}/{doc.pk}")
    assert opened.status_code == 200 and opened.content == PHOTO
    assert opened["Content-Type"] == "image/png" and opened["Content-Disposition"].startswith("inline")
    assert opened["X-Content-Type-Options"] == "nosniff" and "no-store" in opened["Cache-Control"]
    assert AuditLog.objects.filter(action="customer.document_viewed").count() == 1

    for role in (Role.FINANCE, Role.AGENT, Role.AUDITOR):
        other, _ = client_for(role)
        assert other.get(url).status_code in (403, 404)
        assert other.get(f"{url}/{doc.pk}").status_code in (403, 404)


def test_unreadable_card_is_kept_but_other_files_are_not(chat, monkeypatch):
    monkeypatch.setattr(pan_card, "read", lambda content: None)
    say("hi")
    send_card()
    assert not CustomerDocument.objects.get().details_read
    cache.set(INBOUND_MEDIA_KEY + "m2", b"<html><script>alert(1)</script>")
    send_card("m2")
    assert CustomerDocument.objects.count() == 1


def test_reset_and_retention_delete_the_file(chat, settings):
    say("hi")
    send_card()
    first = CustomerDocument.objects.get()
    say("RESET")
    first.refresh_from_db()
    assert first.is_purged
    assert not (settings.PRIVATE_STORAGE_ROOT / first.storage_key[:2] / first.storage_key).exists()
    admin, _ = client_for(Role.SUPER_ADMIN)
    assert admin.get(f"/api/v1/customers/{first.customer_id}/documents/{first.pk}").status_code == 409

    say("hi")
    send_card()
    second = CustomerDocument.objects.get(purged_at__isnull=True)
    assert purge_expired_documents() == 0
    CustomerDocument.objects.filter(pk=second.pk).update(purge_after=timezone.now())
    assert purge_expired_documents() == 1
    second.refresh_from_db()
    assert second.is_purged


# --- with prefill (details looked up from the WhatsApp number) ------------------------------------------


@pytest.fixture
def prefill(chat, settings):
    settings.PREFILL_BY_MOBILE = True
    settings.PREFILL_MAX_PER_DAY = 10


def test_card_replaces_details_found_for_the_number(prefill):
    say("hi")
    shown = texts(say(button="agree"))
    assert "linked to your number" in shown and state() == S.CONFIRM_DETAILS
    r = texts(send_card())
    assert "read your PAN card" in r and state() == S.ASK_EXTRA
    confirm = texts(say(button="female"))
    assert (
        "ABCPS1234F" in confirm and "RAHUL KUMAR SHARMA" in confirm
    )  # card's details, not the looked-up ones
    say(button="confirm")
    c = customer()
    assert (c.pan, c.full_name, c.gender) == ("ABCPS1234F", "RAHUL KUMAR SHARMA", "F")


def test_number_without_a_record_offers_the_card(prefill):
    wa = "919800055559"  # mock prefill: no record
    simulate_inbound(wa, text="hi")
    offer = texts(simulate_inbound(wa, reply_id="agree"))
    assert "couldn't find any credit details" in offer and "photo or PDF of your PAN card" in offer
    assert "read your PAN card" in texts(simulate_inbound(wa, text="m1", msg_type="image"))


def test_payment_screenshot_gets_its_own_answer(chat, settings):
    settings.PAYMENT_BEFORE_REPORT = True
    say("hi")
    send_card()
    say(button="male")
    say(button="confirm")
    say(button="agree")
    assert state() == S.AWAITING_PAYMENT
    assert "can't check payment screenshots" in texts(send_card())


# --- every photo/file is kept and shown inside the chat timeline ---------------------------------------


def timeline(role):
    client, _ = client_for(role)
    return client.get(f"/api/v1/customers/{customer().pk}/timeline").json()


def test_card_and_other_photos_show_in_the_chat_for_admins(chat, settings):
    settings.PAYMENT_BEFORE_REPORT = True
    say("hi")
    send_card()  # read as the PAN card
    say(button="male")
    say(button="confirm")
    say(button="agree")
    assert Conversation.objects.get().state == S.AWAITING_PAYMENT
    send_card()  # a payment screenshot: not read, but kept
    docs = {d.kind: d for d in CustomerDocument.objects.all()}
    assert set(docs) == {"pan_card", "other"}
    assert docs["other"].message.body_redacted == "[image]"
    assert docs["pan_card"].message.direction == "in"

    shown = [e["attachment"] for e in timeline(Role.ADMIN) if e.get("attachment")]
    assert {a["kind"] for a in shown} == {"pan_card", "other"}
    assert all(a["content_type"] == "image/png" and not a["deleted"] for a in shown)
    assert not [e for e in timeline(Role.AUDITOR) if e.get("attachment")]  # no PII access: no files

    client, _ = client_for(Role.ADMIN)
    resp = client.get(f"/api/v1/customers/{customer().pk}/documents/{docs['other'].pk}")
    assert (
        resp.status_code == 200
        and resp.content == PHOTO
        and "customer-file.png" in resp["Content-Disposition"]
    )


def test_other_photos_are_not_kept_when_switched_off(chat, settings):
    settings.KEEP_CUSTOMER_FILES = False
    say("hi")
    say(button="male")  # not asked: just moves the chat on
    Conversation.objects.filter(customer=customer()).update(state=S.AWAITING_PAYMENT)
    send_card()
    assert not CustomerDocument.objects.filter(kind="other").exists()


# --- date of birth from the number lookup ----------------------------------------------------------------


def test_prefill_date_of_birth_is_confirmed_not_asked(chat, settings):
    settings.PREFILL_BY_MOBILE = True
    settings.PREFILL_MAX_PER_DAY = 10
    say("hi")
    shown = texts(say(button="agree"))
    assert "linked to your number" in shown and "Date of birth: 15-01-****" in shown
    say(button="confirm")
    assert state() not in {S.ASK_DOB, S.ASK_EXTRA}  # nothing asked by hand
    c = customer()
    assert c.dob == "1990-01-15" and c.pan.startswith("PFILL")


def test_prefill_date_of_birth_is_not_kept_when_not_needed(chat, settings, monkeypatch):
    settings.PREFILL_BY_MOBILE = True
    settings.PREFILL_MAX_PER_DAY = 10
    monkeypatch.setattr(
        MockDirectCreditReportProvider, "required_fields", frozenset({"full_name", "pan", "gender"})
    )
    say("hi")
    assert "Date of birth" not in texts(say(button="agree"))
    say(button="confirm")
    assert customer().dob == ""
