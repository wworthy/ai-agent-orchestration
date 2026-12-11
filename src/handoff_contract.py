"""Signed handoff contract between agents (sanitized reference example).

Every cross-agent handoff or webhook call carries:

* a canonical JSON body (sorted keys, compact separators),
* a Unix timestamp header that bounds replay to a short window,
* a unique nonce / idempotency key, and
* an HMAC-SHA256 signature over ``"{timestamp}.{nonce}.{body}"``.

The shared secret is injected at runtime (environment or secret manager);
it is never hardcoded, committed, or logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Set

SIGNATURE_VERSION = "v1"
DEFAULT_TOLERANCE_SECONDS = 300
REQUIRED_FIELDS = ("task_id", "from_agent", "to_agent", "action", "payload")


class HandoffError(ValueError):
    """Raised when a handoff envelope fails validation or verification."""


def canonical_json(data: Dict[str, Any]) -> str:
    """Deterministic JSON so both sides sign identical bytes."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _mac(secret: bytes, timestamp: int, nonce: str, body: str) -> str:
    message = f"{timestamp}.{nonce}.{body}".encode("utf-8")
    digest = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return f"{SIGNATURE_VERSION}={digest}"


@dataclass(frozen=True)
class SignedHandoff:
    body: str
    timestamp: int
    nonce: str
    signature: str

    def headers(self) -> Dict[str, str]:
        return {
            "X-Handoff-Timestamp": str(self.timestamp),
            "X-Handoff-Nonce": self.nonce,
            "X-Handoff-Signature": self.signature,
            "Content-Type": "application/json",
        }


def sign_handoff(
    envelope: Dict[str, Any],
    secret: bytes,
    *,
    now: Optional[Callable[[], float]] = None,
    nonce: Optional[str] = None,
) -> SignedHandoff:
    """Validate required fields and return a signed handoff."""
    if not secret:
        raise HandoffError("signing secret must be provided at runtime")
    missing = [f for f in REQUIRED_FIELDS if f not in envelope]
    if missing:
        raise HandoffError(f"missing required fields: {', '.join(missing)}")
    ts = int((now or time.time)())
    n = nonce or secrets.token_hex(16)
    body = canonical_json(envelope)
    return SignedHandoff(body=body, timestamp=ts, nonce=n, signature=_mac(secret, ts, n, body))


@dataclass
class HandoffVerifier:
    """Verifies signature, freshness and single use of incoming handoffs.

    ``seen_nonces`` is an in-memory set for the reference; production code
    would use a shared store with a TTL equal to the tolerance window.
    """

    secret: bytes
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS
    now: Callable[[], float] = time.time
    seen_nonces: Set[str] = field(default_factory=set)

    def verify(self, body: str, timestamp: str, nonce: str, signature: str) -> Dict[str, Any]:
        try:
            ts = int(timestamp)
        except (TypeError, ValueError) as exc:
            raise HandoffError("invalid timestamp") from exc
        if abs(self.now() - ts) > self.tolerance_seconds:
            raise HandoffError("timestamp outside tolerance window")
        expected = _mac(self.secret, ts, nonce, body)
        if not hmac.compare_digest(expected, signature or ""):
            raise HandoffError("signature mismatch")
        if nonce in self.seen_nonces:
            raise HandoffError("replayed nonce")
        try:
            envelope = json.loads(body)
        except json.JSONDecodeError as exc:
            raise HandoffError("body is not valid JSON") from exc
        missing = [f for f in REQUIRED_FIELDS if f not in envelope]
        if missing:
            raise HandoffError(f"missing required fields: {', '.join(missing)}")
        self.seen_nonces.add(nonce)
        return envelope
