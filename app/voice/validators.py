from dataclasses import dataclass
from datetime import datetime,timedelta
from enum import Enum
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


class ValidationStatus(str, Enum):
    VALID = "valid"
    INVALID = "invalid"
    AMBIGUOUS = "ambiguous"
    MISSING = "missing"


class ConfirmationResult(str, Enum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"


@dataclass(frozen=True)
class ValidationResult:
    status: ValidationStatus
    value: str | None = None
    reason: str | None = None

    @property
    def is_valid(self) -> bool:
        return self.status == ValidationStatus.VALID


MALAYALAM_DIGITS = str.maketrans(
    {
        "൦": "0",
        "൧": "1",
        "൨": "2",
        "൩": "3",
        "൪": "4",
        "൫": "5",
        "൬": "6",
        "൭": "7",
        "൮": "8",
        "൯": "9",
    }
)

ENGLISH_NUMBER_WORDS = {
    "zero": "0",
    "oh": "0",
    "o": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}

MALAYALAM_NUMBER_WORDS = {
    "പൂജ്യം": "0",
    "സീറോ": "0",
    "ഒന്ന്": "1",
    "രണ്ട്": "2",
    "മൂന്ന്": "3",
    "നാല്": "4",
    "അഞ്ച്": "5",
    "ആറ്": "6",
    "ഏഴ്": "7",
    "എട്ട്": "8",
    "ഒമ്പത്": "9",
}

YES_TERMS = {
    "yes",
    "yeah",
    "yep",
    "correct",
    "right",
    "ok",
    "okay",
    "sure",
    "confirm",
    "confirmed",
    "അതെ",
    "അതേ",
    "ശരി",
    "ശരിയാണ്",
    "ഓക്കെ",
    "ഓക്കേ",       # ← missing vowel-sign variant
    "ഓകെ",
    "കറക്ട്",
    "സരി",
    "യെസ്",        # ← Malayalam-script "yes"
    "യെസ്സ്",
    "യേസ്",
    # Natural affirmatives for "use this same number"
    "മതി",          # "that's enough / that'll do"
    "അതുമതി",       # "that'll do"
    "ആകും",          # "it'll work"
    "ആകട്ടെ",        # "let it be / sure"
    "proceed",
    "go ahead",
    "same",
    "same number",
    "use this",
    "this one",
    "fine",
    "perfect",
    "good",
    "great",
    "that's fine",
    "that's correct",
    "sounds good",
    "absolutely",
    "definitely",
    "of course",
    "നല്ലതാണ്",     # "that's good"
    "ശരി തന്നെ",   # "that's right"
    "അതേ നമ്പർ",  # "that same number"
    "ഇതേ നമ്പർ",  # "this same number"
    "ഉപയോഗിച്ചോളൂ", # "use it"
    "ഉപയോഗിക്കാം", # "use"
    "ഉപയോഗിച്ചോ"
}

NO_TERMS = {
    "no",
    "nope",
    "wrong",
    "incorrect",
    "not correct",
    "cancel",
    "അല്ല",
    "ഇല്ല",
    "തെറ്റ്",
    "വേണ്ട",
    "കാൻസൽ",
    "നോ",          # ← Malayalam-script "no"
}


def normalize_phone_number(raw_text: str) -> str:
    """Extract only digits the customer actually supplied."""
    if not raw_text:
        return ""

    normalized = raw_text.translate(MALAYALAM_DIGITS).lower()
    tokens = [token.strip(" \t\r\n,.;:-+()[]{}") for token in normalized.split()]
    digits: list[str] = []

    for token in tokens:
        if token.isdigit():
            digits.append(token)
            continue

        if token in ENGLISH_NUMBER_WORDS:
            digits.append(ENGLISH_NUMBER_WORDS[token])
            continue

        if token in MALAYALAM_NUMBER_WORDS:
            digits.append(MALAYALAM_NUMBER_WORDS[token])

    return "".join(digits)


def format_phone_number(phone_number: str) -> str:
    digits = normalize_phone_number(phone_number)
    if len(digits) == 10:
        return f"{digits[:5]} {digits[5:]}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+91 {digits[2:7]} {digits[7:]}"
    return digits


def validate_phone_number(raw_text: str) -> ValidationResult:
    digits = normalize_phone_number(raw_text)

    if not digits:
        return ValidationResult(ValidationStatus.MISSING, reason="No phone digits found")

    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    if len(digits) < 10:
        return ValidationResult(ValidationStatus.MISSING, reason="Phone number has fewer than 10 digits")

    if len(digits) > 10:
        return ValidationResult(ValidationStatus.AMBIGUOUS, reason="Phone number has more than 10 digits")

    if not re.fullmatch(r"[6-9]\d{9}", digits):
        return ValidationResult(
            ValidationStatus.INVALID,
            reason="Indian mobile number must be 10 digits and start with 6, 7, 8, or 9",
        )

    return ValidationResult(ValidationStatus.VALID, value=digits)


def validate_name(raw_text: str) -> ValidationResult:
    value = " ".join((raw_text or "").strip().split())
    if not value:
        return ValidationResult(ValidationStatus.MISSING, reason="Name is missing")

    if any(char.isdigit() for char in value):
        return ValidationResult(ValidationStatus.INVALID, reason="Name cannot contain digits")

    letters = [char for char in value if char.isalpha()]
    if len(letters) < 2:
        return ValidationResult(ValidationStatus.INVALID, reason="Name is too short")

    return ValidationResult(ValidationStatus.VALID, value=value)


def validate_reason(raw_text: str) -> ValidationResult:
    value = " ".join((raw_text or "").strip().split())
    if not value:
        return ValidationResult(ValidationStatus.MISSING, reason="Reason is missing")

    if len(value) < 3:
        return ValidationResult(ValidationStatus.INVALID, reason="Reason is too short")

    return ValidationResult(ValidationStatus.VALID, value=value)


def validate_vehicle_interest(raw_text: str) -> ValidationResult:
    """
    Validates that the LLM-supplied vehicle model name resolves to a canonical
    Hyundai model from VALID_VEHICLE_MODELS.

    Uses validate_vehicle_model() which applies:
      1. Exact case-insensitive match against VALID_VEHICLE_MODELS.
      2. Alias lookup for common partial / spoken names
         (e.g. "Creta" → "New Creta", "i20" → "All New i20").

    Returns a ValidationResult with the canonical model name as value on success,
    or INVALID / MISSING on failure.
    """
    # Import here to avoid circular imports at module load time.
    from app.voice.vehicle_data import validate_vehicle_model, VALID_VEHICLE_MODELS

    value = (raw_text or "").strip()
    if not value:
        return ValidationResult(ValidationStatus.MISSING, reason="Vehicle model is missing")

    canonical = validate_vehicle_model(value)
    if canonical is None:
        model_list = ", ".join(VALID_VEHICLE_MODELS)
        return ValidationResult(
            ValidationStatus.INVALID,
            reason=(
                f"'{value}' is not a recognised Hyundai model. "
                f"Supported models: {model_list}."
            ),
        )

    return ValidationResult(ValidationStatus.VALID, value=canonical)


# ---------------------------------------------------------------------------
# Callback time validator
# ---------------------------------------------------------------------------

_CALLBACK_TIME_FMTS = [
    "%d-%m-%Y %I:%M %p",   # 23-08-2026 09:00 AM  (12-hr, uppercase AM/PM)
    "%d-%m-%Y %H:%M",      # 23-08-2026 09:00     (24-hr)
    "%d-%m-%Y %I:%M",      # 23-08-2026 09:00     (12-hr, no AM/PM marker)
]

# Day-name prefixes Qwen sometimes prepends, e.g. "Monday, 02-09-2026 02:00 PM"
_DAY_PREFIX_RE = re.compile(
    r"^(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)[,\s]+",
    re.IGNORECASE,
)
# Trailing timezone / extra tokens Qwen appends, e.g. "02-09-2026 02:00 PM IST"
_TRAILING_JUNK_RE = re.compile(r"\s+(?:IST|UTC|GMT|india|standard|time).*$", re.IGNORECASE)

_BUSINESS_HOUR_START = 9   # 09:00 AM (inclusive)
_BUSINESS_HOUR_END   = 18  # 06:00 PM (exclusive — >= 18:00 is rejected)

_OUT_OF_HOURS_REASON = (
    "Callback time must be between 9 AM and 6 PM, Monday to Saturday. "
    "Sundays are not available. Please choose another time."
)

# ---------------------------------------------------------------------------
# Relative-expression patterns for callback time resolution
# ---------------------------------------------------------------------------

_REL_NOW_RE = re.compile(
    r"\b(now|ഇപ്പോൾ\s*(?:തന്നെ)?|ഇപ്പോൾതന്നെ)\b",
    re.IGNORECASE,
)
_REL_MINUTES_RE = re.compile(
    r"\b(?:in\s+)?(\d+)\s*(?:minute|minutes|min|മിനിറ്റ്?)\b",
    re.IGNORECASE,
)
_REL_HOURS_RE = re.compile(
    r"\b(?:in\s+)?(\d+)\s*(?:hour|hours|hr|മണിക്കൂർ?)\b",
    re.IGNORECASE,
)


def _resolve_relative_callback(raw: str) -> str | None:
    """
    If *raw* is a relative time expression ("now", "in 5 minutes",
    "ഇപ്പോൾ തന്നെ", "5 മിനിറ്റ് കഴിഞ്ഞ്", etc.), resolve it against the
    current IST clock and return the result as an absolute
    "DD-MM-YYYY HH:MM AM/PM" string.

    Returns None when *raw* does not look like a relative expression,
    so the caller can fall through to normal absolute-date parsing.
    """
    import pytz
    IST = pytz.timezone("Asia/Kolkata")
    now = datetime.now(IST)
    text = raw.strip()

    if _REL_NOW_RE.search(text):
        resolved = now
    elif m := _REL_MINUTES_RE.search(text):
        resolved = now + timedelta(minutes=int(m.group(1)))
    elif m := _REL_HOURS_RE.search(text):
        resolved = now + timedelta(hours=int(m.group(1)))
    else:
        return None  # not a relative expression

    # Strip tzinfo so strptime-parsed datetimes (which are naive) compare equally.
    return resolved.strftime("%d-%m-%Y %I:%M %p")


def _normalise_callback_time(raw: str) -> str:
    """
    Best-effort normalisation to handle common Qwen output quirks before
    attempting strptime, without throwing away valid data.

    Transformations applied (in order):
      1. Collapse whitespace.
      2. Strip leading day-name prefix ("Monday, 02-09-2026 ...").
      3. Strip trailing timezone / free-text suffix ("... IST").
      4. Uppercase AM/PM so %p works on Linux (case-sensitive on glibc).
    """
    s = " ".join(raw.strip().split())          # 1. collapse whitespace
    s = _DAY_PREFIX_RE.sub("", s).strip()      # 2. strip day-name prefix
    s = _TRAILING_JUNK_RE.sub("", s).strip()   # 3. strip trailing junk
    # 4. Uppercase AM/PM token wherever it appears at the end
    #    e.g. "02:00 pm" → "02:00 PM", "02:00 am" → "02:00 AM"
    s = re.sub(r"\b(am|pm)\b", lambda m: m.group().upper(), s, flags=re.IGNORECASE)
    return s


def validate_callback_time(raw_text: str) -> ValidationResult:
    """Validate that a callback time string (DD-MM-YYYY HH:MM AM/PM) falls
    within business hours: Monday–Saturday, 8:00 AM – 5:59 PM.
    Returns INVALID for Sundays or outside-hours slots.

    Robust against common Qwen3-4B output quirks:
      - Lowercase am/pm  ("02:00 pm")
      - Trailing timezone ("10:00 AM IST")
      - Leading day-name  ("Monday, 02-09-2026 10:00 AM")
      - 24-hour format    ("14:00")
    """
    if not (raw_text or "").strip():
        return ValidationResult(ValidationStatus.MISSING, reason="Callback time is missing")

    # ── Resolve relative phrases ("now", "in 5 minutes", "ഇപ്പോൾ തന്നെ") ──
    # Must happen before _normalise_callback_time so the resolved absolute
    # string flows through the existing parse + business-hours gate unchanged.
    resolved = _resolve_relative_callback(raw_text)
    if resolved is not None:
        raw_text = resolved
    # ────────────────────────────────────────────────────────────────────────

    value = _normalise_callback_time(raw_text)

    # Try all supported formats
    parsed: datetime | None = None
    for fmt in _CALLBACK_TIME_FMTS:
        try:
            parsed = datetime.strptime(value, fmt)
            break
        except ValueError:
            continue

    if parsed is None:
        return ValidationResult(
            ValidationStatus.INVALID,
            reason=(
                f"Could not parse callback time '{raw_text}'. "
                "Expected format: DD-MM-YYYY HH:MM AM/PM (e.g. 25-08-2026 10:00 AM)."
            ),
        )

    # Sunday check (weekday() == 6)
    if parsed.weekday() == 6:
        return ValidationResult(
            ValidationStatus.INVALID,
            reason=(
                "Sunday is not a working day. "
                "Please choose a time Monday to Saturday, 8 AM to 6 PM."
            ),
        )

    # Business hours check
    hour = parsed.hour
    if hour < _BUSINESS_HOUR_START or hour >= _BUSINESS_HOUR_END:
        return ValidationResult(
            ValidationStatus.INVALID,
            reason=_OUT_OF_HOURS_REASON,
        )

    # Normalise the stored value to the canonical format so downstream code
    # (format_spoken_datetime, DB) always receives a consistent string.
    canonical = parsed.strftime("%d-%m-%Y %I:%M %p")
    return ValidationResult(ValidationStatus.VALID, value=canonical)


def detect_confirmation(raw_text: str) -> ConfirmationResult:
    normalized = " ".join((raw_text or "").strip().lower().split())
    if not normalized:
        return ConfirmationResult.UNCLEAR

    if normalized in YES_TERMS:
        return ConfirmationResult.YES

    if normalized in NO_TERMS:
        return ConfirmationResult.NO

    yes_found = any(re.search(rf"\b{re.escape(term)}\b", normalized) for term in YES_TERMS if term.isascii())
    no_found = any(re.search(rf"\b{re.escape(term)}\b", normalized) for term in NO_TERMS if term.isascii())

    yes_found = yes_found or any(term in normalized for term in YES_TERMS if not term.isascii())
    no_found = no_found or any(term in normalized for term in NO_TERMS if not term.isascii())

    if yes_found and not no_found:
        return ConfirmationResult.YES
    if no_found and not yes_found:
        return ConfirmationResult.NO
    return ConfirmationResult.UNCLEAR
