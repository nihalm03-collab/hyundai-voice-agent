"""
Pre-warm pipeline components at FastAPI startup to eliminate per-call
AIC model download/reload latency.

Design notes:
- AICFilter internally shares its loaded model via AICModelManager, a
  singleton that reference-counts the model by (model_id, download_dir).
  AICFilter.start() calls acquire() (increment refcount, load if needed);
  AICFilter.stop() calls release() (decrement refcount, evict at zero).

- Simply constructing AICFilter(...) does NOT load or download anything —
  only .start() does, via the model manager. A "throwaway" instance that's
  never started (the previous version of this file) does nothing useful.

- Because this app only ever has one active call at a time, if every
  per-call AICFilter starts at refcount 0 and stops back down to 0, the
  model gets evicted at the end of every single call — so the *next* call
  pays the full ~5s download+load cost again. This exactly matches the
  observed behaviour: identical ~5s delay on call 1 AND call 2.

- Fix: keep one permanent AICFilter alive for the process lifetime and
  call .start() on it here, but NEVER call .stop() on it. This pins the
  shared model's refcount at >=1 forever, so every real per-call AICFilter
  attaches to the already-loaded model (fast, ~tens of ms) instead of
  reloading it from scratch each time.

- SileroVADAnalyzer CANNOT be safely shared across calls either.
  VADAnalyzer._vad_frames_num_bytes is set inside set_params(), which is
  called by set_sample_rate(), which is triggered by the pipeline transport
  at pipeline startup — not at object construction time. Sharing the
  instance means the second call races against this init and crashes with
  AttributeError: 'SileroVADAnalyzer' object has no attribute
  '_vad_frames_num_bytes'. After the first call the PyTorch model is
  already resident in Python memory, so per-call construction of a new
  SileroVADAnalyzer is fast (~1-2 ms) — there is no per-call model load.
"""

from dataclasses import dataclass

import structlog

from pipecat.audio.filters.aic_filter import AICFilter

from app.config import settings

logger = structlog.get_logger(__name__)

# Must match the sample rate every real per-call AICFilter will run at
# (this app runs 8kHz throughout — see build_call_pipeline's
# audio_in_sample_rate=8000). If this doesn't match, the pinned filter
# and per-call filters won't share the same cached model instance.
_PINNED_FILTER_SAMPLE_RATE = 8000


@dataclass
class WarmComponents:
    """Holds components that are safe to share across calls.
    Currently only carries the AIC model cache marker — the AIC model is
    pre-loaded once so per-call AICFilter construction attaches to the
    already-loaded shared model instead of reloading it.
    """
    pass  # Extend here if future components can be safely shared


_warm: WarmComponents | None = None

# Kept alive for the entire process lifetime, and NEVER stopped. This is
# what pins the shared AICModelManager refcount above zero. If this is
# garbage collected or .stop() is ever called on it, the model gets
# evicted and the next real call pays the full reload cost again.
_pinned_aic_filter: AICFilter | None = None


async def prewarm() -> None:
    """Load and cache heavy pipeline components before the first call."""
    global _warm, _pinned_aic_filter

    logger.info("Pre-warming AIC filter (model download + persistent load)...")

    _pinned_aic_filter = AICFilter(
        license_key=settings.aic_sdk_license,
        model_id="quail-l-8khz",
    )
    # This is the call that actually downloads/loads the model and
    # increments the shared refcount to 1. Do NOT call .stop() on this
    # instance afterward — it must stay "started" for the app's lifetime.
    await _pinned_aic_filter.start(_PINNED_FILTER_SAMPLE_RATE)

    logger.info(
        "AIC model loaded and pinned — per-call AICFilter instances will "
        "share this already-loaded model instead of reloading it"
    )

    _warm = WarmComponents()
    logger.info("Pipeline pre-warm complete")


def get_warm_components() -> WarmComponents:
    if _warm is None:
        raise RuntimeError(
            "Pipeline not pre-warmed. Ensure prewarm() is called during "
            "application startup before any call is accepted."
        )
    return _warm