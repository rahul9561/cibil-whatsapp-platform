"""Reads name, PAN and date of birth from a photo or PDF of a PAN card.

Everything happens on our own server (Tesseract for photos, pdfium for PDFs): the card is never sent to
another company and never logged. The bot keeps the file encrypted for staff (customers.documents).
Reading can be wrong, so the customer always confirms the result before it is used.
"""

import io
import logging
import os
import re
import subprocess
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date

from PIL import Image, ImageOps

from .validators import clean_dob, clean_name, clean_pan

logger = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 50_000_000  # a small file can unpack into a huge picture
TIME_BUDGET = 25  # seconds for one card; the customer's lock is held for 120
OCR_WIDTH = 1800  # longest side given to Tesseract


class PdfLocked(Exception):
    """The PDF has a password (official e-PAN files do)."""


@dataclass(frozen=True)
class PanCard:
    pan: str
    full_name: str = ""
    dob: date | None = None


# -- text -> details --------------------------------------------------------------------------------------

_TO_LETTER = str.maketrans("0156824", "OISGBZA")
_TO_DIGIT = str.maketrans("OQDILZSGBTA", "00011256874")
# Words printed on every card: a line containing one is never the holder's name.
_PRINTED = re.compile(
    r"INCOME|TAX|DEPART|GOVT|GOVERN|INDIA|PERMANENT|ACCOUNT|NUMBER|CARD|SIGNATURE|FATHER|BIRTH|DATE|\bNAME\b|"
    r"\bOF\b|\bPAN\b",
    re.IGNORECASE,
)
_DATE = re.compile(r"(?<!\d)(\d{2})\s?[/\-.]\s?(\d{2})\s?[/\-.]\s?(\d{4})(?!\d)")


def _find_pan(text: str) -> str | None:
    """A person's PAN: 3 letters, P, letter, 4 digits, letter. Look-alikes (O/0, I/1...) are put right."""
    for line in text.upper().splitlines():
        words = re.findall(r"[A-Z0-9]+", line)
        # One word, or neighbours joined ("ABCPE 1234F").
        for token in [*words, *(a + b for a, b in zip(words, words[1:], strict=False))]:
            if len(token) != 10 or sum(c.isdigit() for c in token[5:9]) < 2:
                continue
            pan = clean_pan(
                token[:5].translate(_TO_LETTER)
                + token[5:9].translate(_TO_DIGIT)
                + token[9].translate(_TO_LETTER)
            )
            if pan and pan[3] == "P":
                return pan
    return None


def _as_name(line: str) -> str | None:
    """The line's capital-letter words, if they can be a name (OCR adds stray marks around them)."""
    if _PRINTED.search(line):
        return None
    words = re.findall(r"(?<![\w])[A-Z][A-Z.']*(?![\w])", line)
    if not words or max(len(w) for w in words) < 3:
        return None
    return clean_name(" ".join(words))


def _find_name(lines: list[str]) -> str:
    # Newer cards label it: "Name", then the name below.
    for i, line in enumerate(lines):
        if re.search(r"\bName\b", line, re.IGNORECASE) and not re.search(r"fat?her", line, re.IGNORECASE):
            for below in lines[i + 1 : i + 3]:
                if re.search(r"fat?her", below, re.IGNORECASE):
                    break
                if name := _as_name(below):
                    return name
    # Older cards: the holder, then the father, then the date of birth. Both must be there, otherwise the
    # only name we can see may be the father's.
    born = next((i for i, line in enumerate(lines) if _DATE.search(line)), None)
    if born is None or any(re.search(r"fat?her", line, re.IGNORECASE) for line in lines):
        return ""
    names = [name for line in lines[:born] if (name := _as_name(line))]
    return names[-2] if len(names) >= 2 else ""


def parse(text: str) -> PanCard | None:
    pan = _find_pan(text)
    if pan is None:
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    dobs = (clean_dob("-".join(m.groups())) for m in _DATE.finditer(text))
    return PanCard(pan=pan, full_name=_find_name(lines), dob=next((d for d in dobs if d), None))


# -- file -> text -----------------------------------------------------------------------------------------


def _ocr(image: Image.Image, layout: int, timeout: float) -> str:
    buf = io.BytesIO()
    image.save(buf, "PNG", compress_level=1)
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments, the picture goes in as data
            ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", str(layout), "--dpi", "300"],  # noqa: S607
            input=buf.getvalue(),
            capture_output=True,
            timeout=timeout,
            check=True,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except FileNotFoundError:
        logger.error("pan card: tesseract is not installed - rebuild the backend image")
        return ""
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        logger.warning("pan card: OCR failed (%s)", type(exc).__name__)
        return ""
    return done.stdout.decode("utf-8", "replace")


def _read_image(image: Image.Image) -> PanCard | None:
    """Read the picture three ways and keep what most readings agree on."""
    deadline = time.monotonic() + TIME_BUDGET
    gray = _crop_to_content(ImageOps.exif_transpose(image).convert("L"))
    scale = OCR_WIDTH / max(gray.size)
    gray = gray.resize([max(1, round(side * scale)) for side in gray.size], Image.Resampling.LANCZOS)
    gray = ImageOps.autocontrast(gray, cutoff=1)

    for angle in (0, 90, 270, 180):
        turned = gray.rotate(angle, expand=True) if angle else gray
        cards = []
        for layout in (11, 6, 3):  # scattered text, one block, automatic
            left = deadline - time.monotonic()
            if left > 1 and (card := parse(_ocr(turned, layout, left))):
                cards.append(card)
        if cards:  # this way up is right
            return PanCard(
                pan=_most_common(c.pan for c in cards),
                full_name=_most_common(c.full_name for c in cards) or "",
                dob=_most_common(c.dob for c in cards),
            )
    return None


def _crop_to_content(gray: Image.Image) -> Image.Image:
    """A card scanned onto a white A4 page, or photographed on white paper: keep only the card.

    Two reasons: the card's text must not be shrunk away with the page, and Tesseract takes a card with
    white space around it for a picture and reads nothing on it (a real scanned e-PAN, 2026-12-05). So the
    crop leaves only a hair of space around the card (or, on a white card, its text): measured on that scan
    and on drawn cards, 0.5-1% of the card's size reads, none cuts letters off and 2% loses the real card."""
    ink = ImageOps.invert(gray).point(lambda v: 255 if v > 40 else 0)
    grid = ink.resize((max(1, gray.width // 16), max(1, gray.height // 16)), Image.Resampling.BOX)
    box = grid.point(lambda v: 255 if v > 30 else 0).getbbox()  # ignores specks of dust
    if not box:
        return gray
    left, top, right, bottom = (side * 16 for side in box)
    if left < 32 and top < 32 and right > gray.width - 32 and bottom > gray.height - 32:
        return gray  # nothing around it to remove (e.g. a photo filled by the card and the table)
    m = round(max(right - left, bottom - top) * 0.0075)
    return gray.crop(
        (max(0, left - m), max(0, top - m), min(gray.width, right + m), min(gray.height, bottom + m))
    )


def _most_common(values):
    counted = Counter(v for v in values if v)
    return counted.most_common(1)[0][0] if counted else None


def _read_pdf(content: bytes) -> PanCard | None:
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(content)
    except pdfium.PdfiumError as exc:
        if "password" in str(exc).lower():
            raise PdfLocked from exc
        return None
    try:
        if len(pdf) == 0:
            return None
        page = pdf[0]
        card = parse(page.get_textpage().get_text_bounded())
        if card and card.full_name and card.dob:
            return card
        # A scan: draw the page at a fixed size, whatever page size the file claims. Large, because the card
        # is often a small part of an A4 page.
        scale = 4000 / max(*page.get_size(), 1)
        return _read_image(page.render(scale=scale).to_pil()) or card
    except pdfium.PdfiumError:
        return None
    finally:
        pdf.close()


def read(content: bytes) -> PanCard | None:
    """Details on the card, or None when no PAN could be read. Raises PdfLocked."""
    if content[:1024].lstrip().startswith(b"%PDF"):
        return _read_pdf(content)
    try:
        image = Image.open(io.BytesIO(content), formats=("JPEG", "PNG", "WEBP"))
        if image.width * image.height > MAX_PIXELS:
            return None
        image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    return _read_image(image)
