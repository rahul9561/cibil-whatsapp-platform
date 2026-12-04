"""One-time code that proves an alternate mobile number belongs to the customer.

The code goes to the OTHER number on WhatsApp; the customer types it in their own chat. Only a keyed hash is
kept (in Redis, a few minutes). Sends are capped per target number and per customer per day, so the bot can't
be used to flood a stranger with codes.
"""

import hmac
import secrets
import time

from django.core.cache import cache

from apps.core.crypto import blind_index

TTL = 10 * 60  # the approved template states the same validity (templates.OTP_EXPIRY_MINUTES)
MAX_ATTEMPTS = 3
MAX_SENDS_PER_NUMBER = 3  # per day, whoever asks
MAX_SENDS_PER_CUSTOMER = 6  # per day, whatever the number
DAY = 24 * 60 * 60
PURPOSE = "conversation.alt_otp"


class OtpSendLimit(Exception):
    pass


def _key(customer) -> str:
    return f"alt-otp:{customer.pk}"


def _hash(mobile: str, code: str) -> str:
    return blind_index(f"{mobile}:{code}", PURPOSE)


def _count(key: str, limit: int) -> None:
    cache.add(key, 0, timeout=DAY)
    try:
        used = cache.incr(key)
    except ValueError:  # expired in between
        cache.set(key, 1, timeout=DAY)
        used = 1
    if used > limit:
        raise OtpSendLimit


def issue(customer, mobile: str) -> str:
    """A new code for `mobile` (replaces any earlier one). Raises OtpSendLimit past the daily caps."""
    _count(f"alt-otp-cust:{customer.pk}", MAX_SENDS_PER_CUSTOMER)
    _count(f"alt-otp-num:{blind_index(mobile, PURPOSE)}", MAX_SENDS_PER_NUMBER)
    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(
        _key(customer), {"hash": _hash(mobile, code), "attempts": 0, "until": time.time() + TTL}, timeout=TTL
    )
    return code


def verify(customer, mobile: str, code: str) -> tuple[str, int]:
    """("ok" | "wrong" | "expired" | "locked", attempts left). A correct or locked code is used up."""
    entry = cache.get(_key(customer))
    if not entry or entry["until"] <= time.time():
        return "expired", 0
    if hmac.compare_digest(entry["hash"], _hash(mobile, code)):
        clear(customer)
        return "ok", 0
    entry["attempts"] += 1
    left = MAX_ATTEMPTS - entry["attempts"]
    if left <= 0:
        clear(customer)
        return "locked", 0
    cache.set(_key(customer), entry, timeout=TTL)  # `until` still ends it on time
    return "wrong", left


def is_active(customer) -> bool:
    entry = cache.get(_key(customer))
    return bool(entry) and entry["until"] > time.time()


def clear(customer) -> None:
    cache.delete(_key(customer))
