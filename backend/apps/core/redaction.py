"""Shared PII redaction rules, used by the logging filter and the audit log."""

import re
from typing import Any

REDACTED = "[REDACTED]"

# Dict keys whose values are always dropped, wherever they appear.
SENSITIVE_KEYS = frozenset(
    {
        "otp",
        "password",
        "pan",
        "dob",
        "date_of_birth",
        "aadhaar",
        "token",
        "access_token",
        "secret",
        "api_key",
        "authorization",
        "signature",
        "phone",
        "mobile",
        "email",
        "wa_id",
        "body",
        "full_name",
        "address",
        "pincode",
    }
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), "[PAN]"),
    (
        re.compile(r"(?<![\d-])\d{2}-\d{2}-(?:19|20)\d{2}(?![\d-])"),
        "[DATE]",
    ),  # date of birth as the bot shows it
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    # Phone before Aadhaar: "91" + 10-digit mobile is also 12 digits.
    (re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)"), "[AADHAAR]"),
]


# Our own record ids: random digits in them can look like an Aadhaar or phone number.
_UUID = re.compile(r"(?<![\w-])([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?![\w-])")


def scrub(text: str) -> str:
    """Replace PII-looking substrings in free text (record ids are kept)."""
    parts = _UUID.split(text)  # odd positions are the ids
    for i in range(0, len(parts), 2):
        for pattern, replacement in _PATTERNS:
            parts[i] = pattern.sub(replacement, parts[i])
    return "".join(parts)


def is_sensitive_key(key: str) -> bool:
    k = key.lower()
    return k in SENSITIVE_KEYS or k.endswith(("_enc", "_password", "_secret", "_token"))


def redact(value: Any) -> Any:
    """Recursively redact sensitive keys and scrub strings in JSON-like data."""
    if isinstance(value, dict):
        return {k: (REDACTED if is_sensitive_key(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return scrub(value)
    return value
