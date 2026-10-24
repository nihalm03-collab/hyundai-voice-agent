"""
caller_id.py — SIP caller number extraction and normalization.

Receives the raw strings already pulled from pj.CallInfo — zero PJSUA2
imports here. Returns a frozen CallerIdInfo dataclass that becomes part of
CallState.metadata and is never mutated after call-answer time.

Extraction logic:
  1. Parse user-part of the SIP From URI (ci.remoteUri).
  2. Fall back to ci.remoteContact user-part if remoteUri user-part is
     non-numeric / absent.
  3. Classify as AVAILABLE / ANONYMOUS / UNAVAILABLE / INVALID / INTERNATIONAL.

Security note: CallerIdInfo is frozen. Once created at onIncomingCall() time
no application code — and certainly not the LLM — can alter it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from app.voice.validators import validate_phone_number, ValidationStatus


# ── Status ────────────────────────────────────────────────────────────────────

class CallerIdStatus(str, Enum):
    AVAILABLE     = "available"       # valid Indian mobile, ready to offer
    UNAVAILABLE   = "unavailable"     # missing, empty, or own-extension
    ANONYMOUS     = "anonymous"       # explicit anonymous/private/unknown
    INVALID       = "invalid"         # digits present but fail phone validation
    INTERNATIONAL = "international"   # valid number but not an Indian mobile


# ── CallerIdInfo dataclass ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class CallerIdInfo:
    status:              CallerIdStatus
    raw_uri:             str | None = None   # verbatim SIP From URI, for audit/trunk debug
    e164:                str | None = None   # 10-digit Indian number, e.g. "9876543210"
    formatted:           str | None = None   # "98765 43210" for display
    digits_for_readback: str | None = None   # "9 8 7 6 5 4 3 2 1 0" for TTS


# ── Internal helpers ──────────────────────────────────────────────────────────

# SIP URI user-part: sip:USER@host  or  "Display Name" <sip:USER@host>
_SIP_URI_RE = re.compile(
    r"""
    (?:                      # optional display name + angle bracket
      [^<]*                  # anything before <
      <                      #   opening angle bracket
    )?
    sip:                     # sip: scheme
    ([^@;>\s?]+)             # capture the user-part (up to @, ;, >, space, ?)
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Tokens that explicitly signal an anonymous/private caller
_ANONYMOUS_TOKENS = frozenset(
    {"anonymous", "unknown", "restricted", "private", "blocked", "withheld"}
)


def _parse_user_part(uri: str) -> str | None:
    """Extract the SIP URI user-part from a From URI or Contact header value.

    Returns the raw user-part string, or None if the URI cannot be parsed.
    """
    if not uri:
        return None
    m = _SIP_URI_RE.search(uri)
    if not m:
        return None
    return m.group(1).strip()


def _normalize_digits(raw: str) -> str:
    """Strip non-digit characters and normalise common country-code prefixes.

    Handles:
      +91XXXXXXXXXX  → XXXXXXXXXX  (12 digits → 10)
      0XXXXXXXXXX    → XXXXXXXXXX  (11 digits → 10)
      91XXXXXXXXXX   → XXXXXXXXXX  (12 digits → 10)
    """
    digits = re.sub(r"\D", "", raw)

    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    return digits


def _build_readback(e164: str) -> str:
    """Space-separated digits for TTS readback.  "9876543210" → "9 8 7 6 5 4 3 2 1 0"."""
    return " ".join(list(e164))


def _build_formatted(e164: str) -> str:
    """Format 10-digit number as '98765 43210' for display."""
    if len(e164) == 10:
        return f"{e164[:5]} {e164[5:]}"
    return e164


# ── Public API ────────────────────────────────────────────────────────────────

#: UCM extensions that belong to *us*.  When the trunk cannot deliver the real
#: caller ID it sometimes substitutes our own extension — detect and discard.
#: Keep in sync with the EXTENSIONS list in main.py.
OWN_EXTENSIONS: frozenset[str] = frozenset({"600", "601", "522"})


def extract_caller_id(
    remote_uri: str,
    remote_contact: str = "",
    dialed_extension: str = "",
    own_extensions: frozenset[str] = OWN_EXTENSIONS,
) -> CallerIdInfo:
    """Extract and classify the caller's phone number from SIP metadata.

    Args:
        remote_uri:       ci.remoteUri  (SIP From header value).
        remote_contact:   ci.remoteContact (optional fallback).
        dialed_extension: The UCM extension that received this call (e.g. "600").
        own_extensions:   Our own extension numbers; detects trunk-stripped IDs.

    Returns:
        A frozen CallerIdInfo — never mutated after creation.
    """
    audit_uri = remote_uri or remote_contact or None

    # 1. Try remoteUri first
    user = _parse_user_part(remote_uri)

    # 2. Fallback to remoteContact
    if not user and remote_contact:
        user = _parse_user_part(remote_contact)

    # 3. Nothing parsed at all
    if not user:
        return CallerIdInfo(status=CallerIdStatus.UNAVAILABLE, raw_uri=audit_uri)

    # 4. Explicit anonymous / private
    if user.lower() in _ANONYMOUS_TOKENS:
        return CallerIdInfo(status=CallerIdStatus.ANONYMOUS, raw_uri=audit_uri)

    # 5. Normalise digits
    digits = _normalize_digits(user)

    if not digits:
        return CallerIdInfo(status=CallerIdStatus.UNAVAILABLE, raw_uri=audit_uri)

    # 6. Detect own-extension substitution by the SIP trunk
    all_own = own_extensions | ({dialed_extension} if dialed_extension else set())
    if digits in all_own:
        return CallerIdInfo(status=CallerIdStatus.UNAVAILABLE, raw_uri=audit_uri)

    # 7. Validate as Indian mobile number using existing validator
    result = validate_phone_number(digits)

    if result.status == ValidationStatus.VALID and result.value:
        e164 = result.value  # always exactly 10 digits
        return CallerIdInfo(
            status=CallerIdStatus.AVAILABLE,
            raw_uri=audit_uri,
            e164=e164,
            formatted=_build_formatted(e164),
            digits_for_readback=_build_readback(e164),
        )

    # 8. Distinguish international (≥10 raw digits but failed Indian check)
    #    from structurally invalid (fewer than 10 digits).
    if len(digits) >= 10:
        return CallerIdInfo(status=CallerIdStatus.INTERNATIONAL, raw_uri=audit_uri)

    return CallerIdInfo(status=CallerIdStatus.INVALID, raw_uri=audit_uri)
