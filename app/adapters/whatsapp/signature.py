"""Check that a webhook call really comes from Meta.

Meta signs every notification: header `X-Hub-Signature-256: sha256=<hex>`,
where <hex> is HMAC-SHA256 of the raw request body with the App Secret.
"""

import hashlib
import hmac

SIGNATURE_HEADER = "X-Hub-Signature-256"
_PREFIX = "sha256="


def sign(body: bytes, app_secret: str) -> str:
    """Compute the header value Meta would send (also handy in tests and docs)."""
    digest = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return _PREFIX + digest


def is_valid_signature(body: bytes, header_value: str | None, app_secret: str) -> bool:
    if not header_value or not header_value.startswith(_PREFIX):
        return False
    # compare_digest takes the same time for any input: no hints for an attacker.
    return hmac.compare_digest(sign(body, app_secret), header_value.strip())
