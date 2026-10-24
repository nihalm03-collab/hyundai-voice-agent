"""
Normalize text before sending to Cartesia TTS.
Handles brand names and model names that Cartesia Malayalam voice
doesn't recognize and spells out letter by letter.
"""

from PIL.Image import logger
PHONETIC_REPLACEMENTS = {
    # Hyundai model names → Malayalam phonetic spelling
    "Exter": "എക്സ്റ്റർ",
    "exter": "എക്സ്റ്റർ",
    "EXTER": "എക്സ്റ്റർ",
    "Alcazar": "അൽകസാർ",
    "alcazar": "അൽകസാർ",
    "അയോണിക് 5": "Ioniq 5",
    "ഐയോണിക് 5": "Ioniq 5",
    "അയോണിക് ഫൈവ്": "Ioniq 5",
    "ഐയോണിക് ഫൈവ്": "Ioniq 5",
    "Ioniq": "Ioniq",
    "ioniq": "Ioniq",
    "IONIQ": "Ioniq",
    "Verna": "വേർണ",
    "verna": "വേർണ",
    "Venue": "വേന്യൂ",
    "venue": "വേന്യൂ",
    "Creta": "ക്രെറ്റ",
    "creta": "ക്രെറ്റ",
    "Aura": "ഓറ",
    "aura": "ഓറ",
    "Nios": "നിയോസ്",
    "nios": "നിയോസ്",
    "Hyundai": "ഹ്യുണ്ടായ്",
    "hyundai": "ഹ്യുണ്ടായ്",
    "HYUNDAI": "ഹ്യുണ്ടായ്",
    "CNG": "സിഎൻജി",
    "ADAS": "എഡാസ്",
    "IVT": "ഐവിടി",
    "DCT": "ഡിസിടി",
    "AMT": "എഎംടി",
    "Grand i10 Nios": "ഗ്രാൻഡ് ഐ ടെൻ നിയോസ്",
    "Grand i10": "ഗ്രാൻഡ് ഐ ടെൻ",
    "i20": "ഐ ട്വന്റി",
    "i10": "ഐ ടെൻ",
    "Ioniq 5": "Ioniq 5",
    "N Line": "എൻ ലൈൻ",
    "Venue N Line": "വേന്യൂ എൻ ലൈൻ",
}


def normalize_for_cartesia(text: str) -> str:
    logger.info(f"TTS BEFORE NORMALIZE: {text}")

    for english, malayalam in PHONETIC_REPLACEMENTS.items():
        text = text.replace(english, malayalam)

    logger.info(f"TTS AFTER NORMALIZE: {text}")
    return text


def normalize_for_sarvam(text: str) -> str:
    """
    Bulbul v3 handles code-switching natively.
    Phonetic replacements degrade quality, so this is a no-op.
    """
    return text


def normalize_for_tts(text: str, provider: str = "cartesia") -> str:
    """Route normalization based on the active TTS provider."""
    if provider == "sarvam":
        return normalize_for_sarvam(text)
    return normalize_for_cartesia(text)