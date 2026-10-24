"""
Vehicle knowledge and location helper for Popular Hyundai Kerala voice agent.
"""
from typing import Optional


# ── Valid model allowlist ─────────────────────────────────────────────────────

VALID_VEHICLE_MODELS: list[str] = [
    "AURA",
    "Alcazar",
    "i20 N Line",
    "IONIQ 5",
    "EXTER",
    "New Creta",
    "Creta N Line",
    "New Grand i10 NIOS",
    "All New i20",
    "All New Verna",
    "Creta Electric",
    "New Venue",
    "Venue N Line",
    "Prime HB",
    "Prime SD",
]

# Pre-built lookup table: lower-stripped canonical → canonical (exact match).
_MODEL_LOOKUP: dict[str, str] = {
    m.strip().lower(): m for m in VALID_VEHICLE_MODELS
}

# Alias table: common partial / spoken names → canonical model name.
# Used ONLY when the exact lookup above fails.
# Rules:
#   • A partial base name (e.g. "creta") defaults to the most common variant.
#   • A qualified name (e.g. "creta n line") is already in _MODEL_LOOKUP and
#     never reaches this alias table.
#   • No aggressive fuzzy matching — each alias maps to exactly one canonical.
_MODEL_ALIASES_USER: dict[str, str] = {
    # Creta family
    "creta":              "New Creta",
    "new creta":          "New Creta",      # also in _MODEL_LOOKUP — safe duplicate
    "creta electric":     "Creta Electric",
    "electric creta":     "Creta Electric",
    "creta ev":           "Creta Electric",
    "creta n line":       "Creta N Line",
    # i20 family
    "i20":                "All New i20",
    "all new i20":        "All New i20",
    "i 20":               "All New i20",
    "i20 n line":         "i20 N Line",
    "i20 nline":          "i20 N Line",
    # Grand i10 / NIOS
    "grand i10":          "New Grand i10 NIOS",
    "grand i10 nios":     "New Grand i10 NIOS",
    "i10":                "New Grand i10 NIOS",
    "nios":               "New Grand i10 NIOS",
    "new grand i10 nios": "New Grand i10 NIOS",
    # Venue family
    "venue":              "New Venue",
    "new venue":          "New Venue",
    "venue n line":       "Venue N Line",
    "venue nline":        "Venue N Line",
    # Verna
    "verna":              "All New Verna",
    "all new verna":      "All New Verna",
    # IONIQ
    "ioniq":              "IONIQ 5",
    "ioniq 5":            "IONIQ 5",
    "ioniq5":             "IONIQ 5",
    # Others (unambiguous; duplicated here for alias-path coverage)
    "aura":               "AURA",
    "alcazar":            "Alcazar",
    "exter":              "EXTER",
    "prime hb":           "Prime HB",
    "prime sd":           "Prime SD",
}


def validate_vehicle_model(raw_name: str) -> Optional[str]:
    """
    Resolves a raw (LLM / customer-supplied) vehicle name to a canonical
    model from VALID_VEHICLE_MODELS.

    Matching order:
      1. Exact case-insensitive + whitespace-stripped lookup against
         VALID_VEHICLE_MODELS  (e.g. "CRETA N LINE" → "Creta N Line").
      2. Alias table lookup (_MODEL_ALIASES_USER) for common partial or
         spoken variants  (e.g. "Creta" → "New Creta",
         "i10" → "New Grand i10 NIOS").
      3. Returns None if neither lookup succeeds.

    NO aggressive fuzzy matching — an unrecognised string like "Cretta" returns
    None and the agent re-asks the customer.

    Examples:
      "creta n line"      → "Creta N Line"       (exact path)
      " CRETA N LINE "    → "Creta N Line"       (exact path, stripped + lowered)
      "Creta"             → "New Creta"          (alias path)
      "creta"             → "New Creta"          (alias path)
      "i20"               → "All New i20"        (alias path)
      "ioniq"             → "IONIQ 5"            (alias path)
      "grand i10"         → "New Grand i10 NIOS" (alias path)
      "Sonet"             → None                 (not a Hyundai model here)
      "Cretta"            → None                 (typo — not in alias table)
    """
    if not raw_name:
        return None
    key = raw_name.strip().lower()
    return _MODEL_LOOKUP.get(key) or _MODEL_ALIASES_USER.get(key)



# ── Location data ─────────────────────────────────────────────────────────────

LOCATIONS: dict[str, list[str]] = {
    "Alappuzha": ["Alappuzha"],
    "Calicut": ["Areekkad"],
    "Ernakulam": [
        "Irumpanam", "Kollencherry", "Paravoor", "Piravom",
        "Seaport-Airport Road", "Thoppumpady", "Vyttila", "Vaikom",
    ],
    "Kollam": ["Kollam", "Punalur"],
    "Muvattupuzha": ["Koothattukulam", "Kothamangalam", "Muvattupuzha", "Perumbavoor"],
    "Kottayam": ["Kanjirappally", "Karukachal", "Pala", "Thellakom", "Thengana"],
    "Kumily": ["Munnar Road"],
    "Malappuram": ["Manjeri", "Perinthalmanna", "Tirur", "Valancherry"],
    "Pathanamthitta": ["Pathanamthitta"],
    "Thrissur": ["Chalakudy", "Kunnamkulam", "Kuttanellur"],
    "Trivandrum": ["Kahzakoottam", "Karakkamandapam", "Kattakada", "Varkala"],
}

# District aliases — handles how customers naturally say district names
DISTRICT_ALIASES: dict[str, str] = {
    "alappuzha": "Alappuzha",
    "alleppey": "Alappuzha",
    "alapuzha": "Alappuzha",
    "calicut": "Calicut",
    "kozhikode": "Calicut",
    "kozhikkode": "Calicut",
    "ernakulam": "Ernakulam",
    "kochi": "Ernakulam",
    "cochin": "Ernakulam",
    "ekm": "Ernakulam",
    "kollam": "Kollam",
    "quilon": "Kollam",
    "muvattupuzha": "Muvattupuzha",
    "muvattupula": "Muvattupuzha",
    "kottayam": "Kottayam",
    "ktm": "Kottayam",
    "kumily": "Kumily",
    "munnar": "Kumily",
    "malappuram": "Malappuram",
    "manjeri": "Malappuram",
    "pathanamthitta": "Pathanamthitta",
    "pathanm": "Pathanamthitta",
    "thiruvalla": "Pathanamthitta",
    "thrissur": "Thrissur",
    "trichur": "Thrissur",
    "trivandrum": "Trivandrum",
    "thiruvananthapuram": "Trivandrum",
    "tvm": "Trivandrum",
}


def get_centers_for_district(district_name: str) -> Optional[tuple[str, list[str]]]:
    """
    Returns (normalized_district, list_of_centers) for a given district name.
    Returns None if district not found.
    """
    if not district_name:
        return None

    normalized = DISTRICT_ALIASES.get(district_name.lower().strip())
    if not normalized:
        # Try partial match
        lower = district_name.lower().strip()
        for alias, district in DISTRICT_ALIASES.items():
            if alias in lower or lower in alias:
                normalized = district
                break

    if not normalized:
        return None

    centers = LOCATIONS.get(normalized, [])
    if not centers:
        return None

    return normalized, centers
