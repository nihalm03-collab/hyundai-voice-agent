"""
price_tool.py
Loads brochure_prices.json once at import time and exposes
get_price_summary_for_prompt() - a compact, voice-friendly string
that is injected into the Gemini system prompt.

Zero latency impact: all work is done at module import (startup),
not during a live call.
"""
from __future__ import annotations
import json
import pathlib
import structlog
from functools import lru_cache

logger = structlog.get_logger(__name__)

# Resolve path relative to this file so it works from any cwd
_BROCHURE_PATH = pathlib.Path(__file__).parent.parent.parent / "brochure_prices.json"

# -- Canonical name mapping: brochure JSON slug -> display label used in prompt
# brochure_prices.json uses url-slug style names ("grand-i10-nios", "i20", ...).
# We map them to short labels that match how Priya already refers to models in
# the prompt (consistent with COMMON MODEL MAPPINGS in prompts.py).
_BROCHURE_NAME_TO_LABEL: dict[str, str] = {
    "grand-i10-nios":   "Grand i10 NIOS",
    "i20":              "i20",
    "i20-n-line":       "i20 N Line",
    "aura":             "Aura",
    "verna":            "Verna",
    "creta":            "Creta",
    "creta-n-line":     "Creta N Line",
    "venue":            "Venue",
    "venue-n-line":     "Venue N Line",
    "alcazar":          "Alcazar",
    "exter":            "Exter",
    "ioniq-5":          "IONIQ 5",
    "creta-electric":   "Creta Electric",
}


@lru_cache(maxsize=1)
def _load_brochure() -> list[dict]:
    """Load and cache the brochure JSON. Called once at import time."""
    try:
        with open(_BROCHURE_PATH, encoding="utf-8") as f:
            data = json.load(f)
        logger.info(
            "brochure_prices.json loaded",
            models=len(data),
            path=str(_BROCHURE_PATH),
        )
        return data
    except FileNotFoundError:
        logger.warning(
            "brochure_prices.json not found -- price lookup disabled",
            path=str(_BROCHURE_PATH),
        )
        return []
    except Exception as exc:
        logger.error("Failed to load brochure_prices.json", error=str(exc))
        return []


def _format_price(raw: str | int) -> str:
    """Convert raw rupee string '1090700' -> '10.91 lakh'."""
    try:
        amount = int(raw)
        lakh = amount / 100_000
        return f"{lakh:.2f} lakh"
    except (ValueError, TypeError):
        return str(raw)


def _build_model_summary(model_entry: dict) -> str | None:
    """
    Build a compact one-line summary for a single model entry.

    Example:
      * Creta: Petrol: 10.91L (E MT) - 20.06L (King DT DCT) | Diesel: 12.53L (DSL E MT) - 19.29L (DSL King DT AT)
    """
    slug = model_entry.get("name", "")
    label = _BROCHURE_NAME_TO_LABEL.get(slug)
    if not label:
        # Skip models not in our allowlist (e.g. discontinued models in JSON)
        return None

    price_data: list[dict] = model_entry.get("price_data", [])
    if not price_data:
        return None

    # Collect min/max price per fuel type with variant labels
    by_fuel: dict[str, list[tuple[int, str]]] = {}
    for entry in price_data:
        fuel = entry.get("fuelType", "Petrol")
        try:
            price = int(entry.get("price", 0))
        except (ValueError, TypeError):
            continue
        variant_str = (
            f"{entry.get('variant', '').strip()} {entry.get('transmission', '').strip()}"
        ).strip()
        by_fuel.setdefault(fuel, []).append((price, variant_str))

    parts: list[str] = []
    for fuel in sorted(by_fuel):
        entries = by_fuel[fuel]
        lo_price, lo_variant = min(entries, key=lambda x: x[0])
        hi_price, hi_variant = max(entries, key=lambda x: x[0])
        lo_f = _format_price(lo_price)
        hi_f = _format_price(hi_price)
        if lo_price == hi_price:
            parts.append(f"{fuel}: {lo_f} ({lo_variant})")
        else:
            parts.append(f"{fuel}: {lo_f} ({lo_variant}) - {hi_f} ({hi_variant})")

    if not parts:
        return None

    return f"  * {label}: " + " | ".join(parts)


@lru_cache(maxsize=1)
def get_price_summary_for_prompt() -> str:
    """
    Return a compact, voice-ready price reference block for injection into the
    Gemini system prompt.

    Computed once and cached -- zero overhead on subsequent calls.
    Returns an empty string if brochure_prices.json is unavailable, so the
    prompt degrades gracefully to its pre-integration state.
    """
    data = _load_brochure()
    if not data:
        return ""

    lines: list[str] = [
        "EX-SHOWROOM PRICE REFERENCE (Kerala, as per brochure -- prices in lakh Rs):"
    ]
    for model_entry in data:
        summary = _build_model_summary(model_entry)
        if summary:
            lines.append(summary)

    lines.append(
        "\n(All prices are ex-showroom. On-road price is higher -- "
        "includes registration, insurance, etc.)"
    )
    return "\n".join(lines)


# -- Eager load at import so the first call inside a live call is free --------
_load_brochure()
