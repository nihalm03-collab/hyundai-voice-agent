"""
Maps a detected spoken-language code to the Cartesia voice + language code
used for TTS, and to the label handed to the LLM so it replies in that
language.

Design: detected ONCE from the customer's first utterance, then LOCKED for
the rest of the call — the agent doesn't flip reply language turn-to-turn.
This is independent of speech UNDERSTANDING: Soniox natively transcribes
Malayalam/English code-switching within a single utterance regardless of
this lock, so a customer mixing languages mid-sentence is still understood
correctly throughout the whole call. This module only controls which
language the agent SPEAKS in.

Soniox returns a language tag on its transcription output (see Soniox
streaming docs for the exact field name/shape in your SDK version — this
demo assumes a top-level `language` string like "en" or "ml" on the first
finalized transcript event; verify against the actual payload before wiring
this in blind).
"""

from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class LanguageProfile:
    code: str            # Soniox / ISO-ish code we key off of
    label: str           # human label for the LLM system prompt
    cartesia_voice_id: str
    cartesia_language: str  # Cartesia's own language code for the TTS call
    sarvam_voice: str
    sarvam_language: str


_PROFILES: dict[str, LanguageProfile] = {
    "en": LanguageProfile(
        code="en",
        label="English",
        cartesia_voice_id=settings.cartesia_voice_id_en,
        cartesia_language="en",
        sarvam_voice=settings.sarvam_tts_voice_en,
        sarvam_language="en-IN",
    ),
    "ml": LanguageProfile(
        code="ml",
        label="Malayalam",
        cartesia_voice_id=settings.cartesia_voice_id_ml,
        cartesia_language="ml",
        sarvam_voice=settings.sarvam_tts_voice_ml,
        sarvam_language="ml-IN",
    ),
}

DEFAULT_LANGUAGE = "en"


def resolve_language(detected_code: str | None) -> LanguageProfile:
    """
    Falls back to English for anything we don't have a profile for —
    never let an unrecognized code crash the turn.
    """
    if not detected_code:
        return _PROFILES[DEFAULT_LANGUAGE]
    normalized = detected_code.lower().split("-")[0]  # "en-IN" -> "en"
    return _PROFILES.get(normalized, _PROFILES[DEFAULT_LANGUAGE])
