"""
API keys are high-entropy random tokens (32 bytes / 256 bits from
`secrets.token_hex`), not human-chosen passwords, so a fast, deterministic
cryptographic hash (SHA-256) is the correct tool: brute-forcing a 256-bit
token is infeasible regardless of hash speed, and a slow password hasher
(Argon2/bcrypt) would needlessly cost CPU on every authenticated API
request. This mirrors how GitHub/Stripe hash their API tokens.

The raw key is only ever returned once, at creation time, and is never
persisted — only its hash and a short display prefix are stored.
"""

import hashlib
import hmac
import secrets

from django.conf import settings

KEY_PREFIX = "bk"


def generate_api_key() -> tuple[str, str, str]:
    """Returns (raw_key, display_prefix, key_hash)."""
    secret = secrets.token_hex(32)
    raw_key = f"{KEY_PREFIX}_{secret}"
    display_prefix = raw_key[:12]
    return raw_key, display_prefix, hash_api_key(raw_key)


def hash_api_key(raw_key: str) -> str:
    pepper = getattr(settings, "SECRET_KEY", "")
    return hmac.new(pepper.encode(), raw_key.encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)
