"""
app/voice/filters.py
Post-STT filler-word filter.

filter_transcript(text) returns:
  None  — the entire utterance was filler; caller should stay silent / re-prompt.
  str   — cleaned text with inline fillers stripped; safe to send to the LLM.

Add new entries to the constants below as new fillers are discovered in real
call recordings — that is the only file you need to touch.
"""

import re
import unicodedata

# ── English fillers ────────────────────────────────────────────────────────────
_EN_FILLERS: frozenset[str] = frozenset({
    "um", "uh", "uhh", "uhhh",
    "hmm", "hm", "mmm", "mm", "mhm", "mmhm",
    "ah", "ahh", "ahhh",
    "oh", "ooh",
    "er", "erm",
    "eh",
    "ugh",
    "yeah", "yep", "yup",
    "ok", "okay",
    "sure",
    "right",
    "like",
    "you know",
    "haa", "ha", "huh",
})

# ── Malayalam fillers (Unicode / Indic script) ────────────────────────────────
_ML_FILLERS: frozenset[str] = frozenset({
    "അതെ",       # athe   — yes / affirmation
    "അതേ",       # athe   — alternate spelling
    "ആ",         # aa     — yeah / mm
    "ഉം",         # um     — mm / uh-huh
    "ഉം ഉം",      # um um
    "ഹാ",         # haa    — oh / ha
    "ഹാ ഹാ",      # haa haa
    "ആഹ",        # aaha   — ah
    "ശരി",       # shari  — okay / alright
    "അല്ലേ",     # alle   — right? / isn't it?
    "ഓ",          # o      — oh
    "എന്ന്",     # enthu  — what / so
    "മ്മ്",       # mm
    "ഹ്മ്മ്",    # hmm
    "ഹ്മ്",      # hm
    "അങ്ങനെ",    # angane — like that / so
    "ഉവ്വ്",     # uvv    — yes (colloquial)
    "ഇതെ",       # ithe   — this one (filler usage)
})

# ── Transliterated Malayalam (Roman script Gladia may output) ─────────────────
_ML_TRANSLIT_FILLERS: frozenset[str] = frozenset({
    "athe",      # അതേ
    "athey",     # അതേ
    "aa",        # ആ
    "ha",        # ഹാ
    "haa",       # ഹാ
    "shari",     # ശരി
    "shary",     # ശരി (variant spelling)
    "alle",      # അല്ലേ
    "alley",     # അല്ലേ
    "enthey",    # എന്ന്
    "entho",     # എന്ത്
    "mhm",       # മ്മ്
    "oo",        # ഓ
    "aha",       # ആഹ
    "angane",    # അങ്ങനെ
    "uvv",       # ഉവ്വ്
    "itha",      # ഇത
})

# ── Master set (exported constant) ────────────────────────────────────────────
FILLER_PATTERNS: frozenset[str] = frozenset(
    _EN_FILLERS | _ML_FILLERS | _ML_TRANSLIT_FILLERS
)

# ── Standalone confirmation/negation words ─────────────────────────────────────
# These overlap with FILLER_PATTERNS above (e.g. "ശരി", "അതെ") because the
# SAME word is filler when buried mid-sentence but is the entire meaningful
# response when it's the whole utterance (e.g. answering "ശരി" or "അതെ" to a
# yes/no confirmation prompt). filter_transcript() checks this set BEFORE
# applying filler-stripping, so a bare confirmation word is never discarded.
_CONFIRMATION_WORDS: frozenset[str] = frozenset({
    "അതെ", "അതേ", "ഉവ്വ്", "ശരി", "ഹാ", "ആ",       # yes / okay variants
    "ഇല്ല", "അല്ല", "വേണ്ട",                          # no variants
    "athe", "athey", "shari", "shary", "uvv", "aa", "ha", "haa",
    "illa", "alla", "venda",
    "yes", "yeah", "yep", "no", "nope", "okay", "ok",
})

# Minimum number of non-trivial words (len > 1) after filtering for the
# cleaned text to be considered meaningful enough to send to the LLM.
_MIN_MEANINGFUL_WORDS: int = 2


# ── Regex — compiled once at import time ───────────────────────────────────────

def _build_filler_regex() -> re.Pattern:
    # Sort longest first to prevent "you know" splitting into "you" + leftover "know"
    sorted_fillers = sorted(FILLER_PATTERNS, key=len, reverse=True)
    escaped = [re.escape(f) for f in sorted_fillers]
    # Use Unicode-aware look-around assertions for whole-word matching
    joined = "|".join(escaped)
    pattern = rf"(?<!\w)(?:{joined})(?!\w)"
    return re.compile(pattern, re.IGNORECASE | re.UNICODE)


_FILLER_RE: re.Pattern = _build_filler_regex()

# Unicode range for Malayalam script (U+0D00–U+0D7F)
_ML_CHAR_CLASS = r"[\u0D00-\u0D7F]"
_PUNCT_STRIP_RE = re.compile(
    rf"^(?:[^\w{_ML_CHAR_CLASS[1:-1]}]+)|(?:[^\w{_ML_CHAR_CLASS[1:-1]}]+)$",
    re.UNICODE,
)


# ── Public API ─────────────────────────────────────────────────────────────────

def filter_transcript(text: str) -> str | None:
    """
    Filter filler words from an STT transcript.

    Args:
        text: Raw transcript string from the STT provider.

    Returns:
        None  — the entire utterance was filler; caller should stay silent.
        str   — the cleaned transcript (fillers removed) ready for the LLM.
    """
    if not text or not text.strip():
        return None

    # NFC normalisation keeps Malayalam codepoints intact
    normalized = unicodedata.normalize("NFC", text).strip()

    # --- Standalone confirmation check: never discard, never mangle ---
    # Must run BEFORE filler-stripping since words like "ശരി"/"അതെ" are also
    # in FILLER_PATTERNS and would otherwise be stripped to nothing below.
    bare = _PUNCT_STRIP_RE.sub("", normalized).strip().lower()
    if bare in _CONFIRMATION_WORDS:
        return normalized

    # --- Meaningfulness check (on lowercased copy) ---
    test_cleaned = _FILLER_RE.sub("", normalized.lower())
    test_cleaned = re.sub(r"\s+", " ", test_cleaned).strip()
    test_cleaned = _PUNCT_STRIP_RE.sub("", test_cleaned).strip()

    meaningful_words = [w for w in test_cleaned.split() if len(w) > 1]
    if len(meaningful_words) < _MIN_MEANINGFUL_WORDS:
        return None

    # --- Apply filter to original-case text (preserves Malayalam Unicode) ---
    cleaned = _FILLER_RE.sub("", normalized)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = _PUNCT_STRIP_RE.sub("", cleaned).strip()

    return cleaned if cleaned else None