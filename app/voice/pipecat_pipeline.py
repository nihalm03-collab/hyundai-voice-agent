import pytz
from datetime import datetime
from asyncio import transports
import asyncio
import json
import structlog
from collections.abc import Awaitable, Callable
from .pjsua_files.pjsua2_serializer import PJSUA2Serializer

import time
from pipecat.frames.frames import (
    Frame,
    TranscriptionFrame,
    EndFrame,
    LLMMessagesAppendFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    InputAudioRawFrame,
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    LLMRunFrame,
    LLMFullResponseStartFrame,
    LLMFullResponseEndFrame,
    MetricsFrame,
)
from pipecat.metrics.metrics import (
    LLMUsageMetricsData,
    STTUsageMetricsData,
    TTSUsageMetricsData,
)
from pipecat.utils.context.llm_context_summarization import LLMAutoContextSummarizationConfig
from pipecat.processors.idle_frame_processor import IdleFrameProcessor
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.pipeline.runner import PipelineRunner
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADAnalyzer,VADParams,VADState
from pipecat.audio.filters.aic_filter import AICFilter
from app.voice.tts_normalizer import normalize_for_tts
from pipecat.frames.frames import TextFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMUserAggregator,
    LLMAssistantAggregator,
    LLMUserAggregatorParams,
    LLMAssistantAggregatorParams,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.turns.user_start.min_words_user_turn_start_strategy import MinWordsUserTurnStartStrategy
from pipecat.turns.user_stop.speech_timeout_user_turn_stop_strategy import SpeechTimeoutUserTurnStopStrategy
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.transcriptions.language import Language
from pipecat.services.groq.llm import GroqLLMService
from pipecat.services.google.llm import GoogleLLMService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketTransport,
    FastAPIWebsocketParams,

)


from app.config import settings
from app.voice.filters import filter_transcript
from app.voice.prompts import build_system_prompt
from app.voice.state import CallPhase, CallState
from app.voice.termination import TerminationController
from app.voice.warmup import WarmComponents
from app.voice.call_buffer import CallBuffer
from app.voice.post_call import save_caller_to_db
logger = structlog.get_logger(__name__)




class CallTerminationFrame(Frame):
    """Custom frame injected at the end of the final turn to trigger call hangup after audio plays."""
    pass

# ── Filler word filter ────────────────────────────────────────────────────────
class FillerFilterProcessor(FrameProcessor):

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, TranscriptionFrame):
             # Drop empty transcripts from background noise
            if not frame.text or not frame.text.strip():
                return

            if getattr(frame, "is_final", False):
                cleaned = filter_transcript(frame.text)
                if cleaned is None:
                    return
                frame.text = cleaned

        await self.push_frame(frame, direction)

# ── Stt service switcher ────────────────────────────────────────────────────────

def build_stt_service():
    """Returns the configured STT service based on settings.stt_provider
    ('sarvam'). Defaults to sarvam if unset/unrecognized.
    """
    provider = (getattr(settings, "stt_provider", "sarvam") or "sarvam").lower()

    if provider == "sarvam":

        logger.info("Using Sarvam STT")
        return SarvamSTTService(
            api_key=settings.sarvam_api_key,
            mode="transcribe",
            sample_rate=8000,
            settings=SarvamSTTService.Settings(
                model="saaras:v3",          # moved from deprecated top-level param
                language=Language.ML_IN,
                vad_signals=False,
                high_vad_sensitivity=False,
                # Tuning STT segmentation parameters for saaras:v3
                negative_frames_count=25,
                negative_frames_window=30,
                min_speech_frames=4,
            ),
        )

# ── Pipeline builder ──────────────────────────────────────────────────────────

def build_llm_service():
    """Returns the configured LLM service based on settings.llm_provider."""
    provider = (getattr(settings, "llm_provider", "gemini") or "gemini").lower()

    if provider == "groq":
        logger.info("Using Groq LLM")
        return GroqLLMService(
            api_key=settings.groq_api_key,
            settings=GroqLLMService.Settings(
                model=settings.groq_model,
                temperature=0.6,
                max_tokens=256,
            ),
        )

    if provider == "openai":
        logger.info("Using OpenAI LLM")
        return OpenAILLMService(
            api_key=settings.openai_api_key,
            settings=OpenAILLMService.Settings(
                model=settings.openai_model,
                temperature=0.8,
                max_completion_tokens=256,
            ),
        )

    if provider == "qwen":
        logger.info("Using Qwen LLM")
        return OpenAILLMService(
            api_key=settings.qwen_api_key,
            base_url=settings.qwen_base_url,
            model=settings.qwen_model,
        )

    return GoogleLLMService(
        api_key=settings.gemini_api_key,
        settings=GoogleLLMService.Settings(
            model=settings.gemini_model,
            temperature=0.6,
            max_tokens=256,
        ),
    )

def build_tts_service():
    """Returns the configured TTS service based on settings.tts_provider."""
    provider = (getattr(settings, "tts_provider", "cartesia") or "cartesia").lower()

    if provider == "sarvam":
        logger.info("Using Sarvam TTS")
        return SarvamTTSService(
            api_key=settings.sarvam_api_key,
            sample_rate=settings.sarvam_tts_sample_rate,
            settings=SarvamTTSService.Settings(
                model=settings.sarvam_tts_model,
                voice=settings.sarvam_tts_voice_ml,
                language="ml-IN",
                pace=settings.sarvam_tts_pace,
            ),
        )

    logger.info("Using Cartesia TTS")
    return CartesiaTTSService(
        api_key=settings.cartesia_api_key,
        sample_rate=8000,
        encoding="pcm_s16le",
        container="raw",
        settings=CartesiaTTSService.Settings(
            voice=settings.cartesia_voice_id_ml,
            language="ml",
            pronunciation_dict_id=settings.cartesia_pronunciation_dict_id,
        ),
    )


class SileroVADGate(FrameProcessor):
    """
    Passes ALL audio through to Sarvam STT unchanged.
    Simultaneously runs Silero VAD on the same audio and emits
    UserStartedSpeakingFrame / UserStoppedSpeakingFrame signals.
    Sarvam gets continuous audio. Silero owns turn detection.
    """

    def __init__(self, vad_analyzer: SileroVADAnalyzer, sample_rate: int = 8000):
        super().__init__()
        self._vad = vad_analyzer
        self._speaking = False
        # set_sample_rate() calls set_params() which sets _vad_frames_num_bytes.
        # The Pipecat transport only calls set_sample_rate() on FrameProcessors
        # registered directly in the pipeline — SileroVADAnalyzer is held
        # privately here so the transport never reaches it. We must initialize
        # it explicitly with the known sample rate (8000 Hz for Twilio mulaw).
        self._vad.set_sample_rate(sample_rate)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, InputAudioRawFrame):
            # Always pass audio through — Sarvam needs continuous stream
            await self.push_frame(frame, direction)

            # Run Silero on same audio for turn detection
            vad_state = await self._vad.analyze_audio(frame.audio)

            if vad_state in (VADState.STARTING, VADState.SPEAKING) and not self._speaking:
                self._speaking = True
                await self.push_frame(UserStartedSpeakingFrame(), direction)

            elif vad_state in (VADState.STOPPING, VADState.QUIET) and self._speaking:
                self._speaking = False
                await self.push_frame(UserStoppedSpeakingFrame(), direction)

            return

        await self.push_frame(frame, direction)

class TTSNormalizerProcessor(FrameProcessor):
    """Intercepts TextFrame between LLM and TTS and normalizes brand names."""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, TextFrame):
            provider = (getattr(settings, "tts_provider", "cartesia") or "cartesia").lower()
            frame.text = normalize_for_tts(frame.text, provider=provider)

        await self.push_frame(frame, direction)




class UsageMetricsRecorder(FrameProcessor):
    def __init__(self, buffer: CallBuffer):
        super().__init__()
        self.buffer = buffer

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, MetricsFrame):
            for item in frame.data:
                if isinstance(item, LLMUsageMetricsData):
                    self.buffer.record_llm_usage(
                        item.value.prompt_tokens,
                        item.value.completion_tokens,
                    )
                elif isinstance(item, STTUsageMetricsData):
                    self.buffer.record_stt_usage(item.value.audio_seconds)
                elif isinstance(item, TTSUsageMetricsData):
                    self.buffer.record_tts_usage(item.value)
        await self.push_frame(frame, direction)

async def build_call_pipeline(
    call_sid: str,
    websocket,
    state: CallState,
    warm: WarmComponents,
    on_call_termination: Callable[[str], Awaitable[None]] | None = None,
    caller_number: str | None = None,
) -> tuple[PipelineTask, PipelineRunner, asyncio.Task | None, CallBuffer]:

    buffer = CallBuffer(call_sid=call_sid, extension_number=state.extension_number)

    aic_filter = AICFilter(
        license_key=settings.aic_sdk_license,
        model_id="quail-l-8khz",
    )

    logger.info("AIC filter initialized")
    # SileroVADAnalyzer must be constructed per-call.
    # VADAnalyzer._vad_frames_num_bytes is set inside set_params(), which is
    # called by set_sample_rate(), which the pipeline transport calls at
    # startup — not at object construction time. Sharing across calls causes
    # AttributeError on the second call. After the first call, the underlying
    # PyTorch model is already resident in Python memory so this is fast.
    vad_analyzer = SileroVADAnalyzer(
        sample_rate=8000,
        params=VADParams(
            min_volume=0.7,
            start_secs=0.3,
            stop_secs=0.5,
            confidence=0.8,
        ),
    )

    silero_gate = SileroVADGate(vad_analyzer=vad_analyzer)

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,

            audio_in_filter=aic_filter,

            add_wav_header=False,
            serializer=PJSUA2Serializer(),
            allowed_origins=[],
            fixed_audio_packet_size=320,
        ),
    )
    output_transport = transport.output()
    termination = TerminationController(state)

    async def _termination_watchdog():
        """Safety net: if termination is stuck in CLOSING/SPEAKING phase for
        more than 15 seconds (e.g. TTS stalls, frame never arrives), force
        cleanup so the DB record is always saved."""
        await asyncio.sleep(20.0)
        if termination.is_closing_or_later and not termination.ended:
            logger.warning(
                "Termination watchdog fired — forcing cleanup",
                call_sid=call_sid,
                phase=state.phase.name,
            )
            await _terminate_after_final_audio()

    async def _disable_interruptions():
        try:
            output_transport._allow_interruptions = False
        except AttributeError:
            logger.warning("Could not disable interruptions (private API changed)")

    async def _reenable_interruptions():
        try:
            output_transport._allow_interruptions = True
            logger.info("Interruptions re-enabled after greeting", call_sid=call_sid)
        except AttributeError:
            pass

    async def _queue_final_message(reason: str):
        termination.request_close(reason)
        if not termination.mark_final_tts_queued():
            return
        await _disable_interruptions()
        logger.info(
            "Queueing deterministic final message",
            call_sid=call_sid,
            reason=termination.reason,
        )
        # Start the watchdog regardless of path — it covers both the TTS-driven
        # path (in case BotStoppedSpeakingFrame never arrives) and the direct
        # termination path below.
        asyncio.create_task(_termination_watchdog())
        final_msg = termination.final_message or "നന്ദി. നമസ്കാരം."
        if final_msg:  # Non-empty: push TTS frame; BotSpeechLifecycleProcessor
            # will call _terminate_after_final_audio() when speech ends.
            buffer.add_turn("agent", final_msg)
            await tts.push_frame(TTSSpeakFrame(final_msg))
        else:
            # Empty string means the LLM already spoke the farewell this turn.
            # No TTSSpeakFrame will be pushed, so BotStoppedSpeakingFrame will
            # never fire — we must trigger termination directly here.
            logger.info(
                "LLM spoke farewell directly; scheduling immediate termination",
                call_sid=call_sid,
            )
            asyncio.create_task(_terminate_after_final_audio())

    async def _queue_final_message_after_llm_farewell(reason: str):
        """Called when end_call() fires — the LLM already spoke/is speaking
        the farewell. We just need to enter the termination phases and let
        BotSpeechLifecycleProcessor trigger _terminate_after_final_audio()
        when the LLM's TTS finishes."""

        termination.request_close(reason)
        if not termination.mark_final_tts_queued():
            return
        await _disable_interruptions()
        logger.info(
            "end_call fired; waiting for LLM farewell TTS to complete",
            call_sid=call_sid,
            reason=termination.reason,
        )
        # Start the watchdog as a safety net
        asyncio.create_task(_termination_watchdog())
        # Do NOT push a TTSSpeakFrame — the LLM's own farewell is already in the TTS pipeline.
        # Do NOT call _terminate_after_final_audio() — BotSpeechLifecycleProcessor will do it.

    async def _terminate_after_final_audio():
        if not termination.mark_terminating():
            return
        try:
            IST = pytz.timezone("Asia/Kolkata")
            ended_at = datetime.now(IST)
            await save_caller_to_db(call_sid,caller_number,buffer,ended_at)
        except Exception as e:
            logger.error(
                "DB save failed — keeping call data in memory | error=%s",
                str(e),
            )
        if termination.mark_end_frame_queued():
            await task.queue_frame(EndFrame())
            await task.stop_when_done()
        if on_call_termination and termination.mark_hangup_requested():
            await on_call_termination(termination.reason or "unknown")

    class BotSpeechLifecycleProcessor(FrameProcessor):
        _greeting_done = False

        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if isinstance(frame, CallTerminationFrame):
                logger.info("CallTerminationFrame reached end of pipeline (audio drained)", call_sid=call_sid)
                await _terminate_after_final_audio()
            elif isinstance(frame, BotStoppedSpeakingFrame):
                if not self._greeting_done:
                    self._greeting_done = True
                    greeting_state["active"] = False
                    await _reenable_interruptions()
                reset_idle_retry_count()
                idle_in_progress_state["active"] = False
                try:
                    user_idle._idle_event.set()
                except AttributeError:
                    logger.warning("Could not reset idle timer (private API changed)")
            await self.push_frame(frame, direction)

    speech_lifecycle = BotSpeechLifecycleProcessor()

    greeting_state = {"active": True}
    idle_in_progress_state = {"active": False}
    ws_connected = {"active": True}

    class MicGateProcessor(FrameProcessor):
        """Drops incoming audio until the greeting finishes, so STT never
        generates a false VAD trigger that cancels the greeting mid-generation."""
        async def process_frame(self, frame: Frame, direction: FrameDirection):
            # Always call super() first so Pipecat's internal frame accounting
            # runs even for frames we are about to drop.
            await super().process_frame(frame, direction)
            if greeting_state["active"] and isinstance(frame, InputAudioRawFrame):
                return
            await self.push_frame(frame, direction)

    mic_gate = MicGateProcessor()

    class TerminationInputGateProcessor(FrameProcessor):
        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if termination.is_closing_or_later and isinstance(
                frame,
                (
                    InputAudioRawFrame,
                    TranscriptionFrame,
                    UserStartedSpeakingFrame,
                    UserStoppedSpeakingFrame,
                ),
            ):
                logger.info(
                    "Dropping conversational input during termination",
                    call_sid=call_sid,
                    frame_type=type(frame).__name__,
                    phase=state.phase.name,
                )
                return
            await self.push_frame(frame, direction)

    class TerminationLLMGateProcessor(FrameProcessor):
        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if termination.is_closing_or_later and isinstance(
                frame,
                (LLMRunFrame, LLMMessagesAppendFrame),
            ):
                logger.info(
                    "Dropping LLM trigger during termination",
                    call_sid=call_sid,
                    frame_type=type(frame).__name__,
                    phase=state.phase.name,
                )
                return
            await self.push_frame(frame, direction)

    termination_input_gate = TerminationInputGateProcessor()
    termination_llm_gate = TerminationLLMGateProcessor()

    stt = build_stt_service()

    llm = build_llm_service()

    tts = build_tts_service()

    USER_TERMINATION_PHRASES = (
        "end the call",
        "cut the call",
        "disconnect",
        "hang up",
        "bye",
        "goodbye",
        "not interested",
        "stop calling",
        "call end",
        "വേണ്ട",
        "നിർത്തു",
        "അവസാനിപ്പിക്കൂ",
        "കട്ട്",
        "നമസ്കാരം",
    )

    class UserTerminationIntentProcessor(FrameProcessor):
        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if (
                termination.accepts_conversation_frames
                and isinstance(frame, TranscriptionFrame)
                and getattr(frame, "is_final", False)
            ):
                if state.phase == CallPhase.CONFIRM:
                    await self.push_frame(frame, direction)
                    return
                text = (frame.text or "").strip().lower()
                if any(phrase in text for phrase in USER_TERMINATION_PHRASES):
                    logger.info(
                        "User requested call termination",
                        call_sid=call_sid,
                        transcript=frame.text,
                    )
                    await _queue_final_message("user_requested")
                    return
            await self.push_frame(frame, direction)

    user_termination_intent = UserTerminationIntentProcessor()

    context = LLMContext(
        messages=[
            {
                "role": "system",
                "content": build_system_prompt(state,caller_number=caller_number),
            }
        ]
    )

    # ── Intro Gate Processor ─────────────────────────────────────────────────
    # Intercepts all customer transcription frames while the call is in the
    # INTRO_GATE phase. Deterministically counts "No" responses (using the
    # existing detect_confirmation validator) so the LLM never needs to track
    # state itself.  After two "No" responses the farewell is injected via TTS
    # and the call is terminated immediately — no slots are collected.

    class IntroGateProcessor(FrameProcessor):
        """Gate that confirms the caller is enquiring about a new Hyundai car
        before allowing the normal slot-filling flow to begin.

        YES (first or second attempt) → transition phase to SLOT_FILLING,
                                        lock language, pass frame to LLM.
        NO  (first time)              → inject redirect TTS, block frame.
        NO  (second time)             → inject farewell TTS, terminate.
        UNCLEAR                       → pass frame to LLM for natural handling.
        """

        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)

            # Only act during the intro gate and on final transcription frames.
            if (
                state.phase != CallPhase.INTRO_GATE
                or not isinstance(frame, TranscriptionFrame)
                or not getattr(frame, "is_final", False)
            ):
                await self.push_frame(frame, direction)
                return

            from app.voice.validators import detect_confirmation, ConfirmationResult

            text = (frame.text or "").strip()
            decision = detect_confirmation(text)

            logger.info(
                "IntroGate decision",
                call_sid=call_sid,
                text=text,
                decision=decision.value,
                intro_no_count=state.intro_no_count,
            )

            if decision == ConfirmationResult.YES:
                # ── Customer confirmed — transition to normal flow ──────────
                logger.info(
                    "IntroGate: customer said YES — transitioning to SLOT_FILLING",
                    call_sid=call_sid,
                )
                state.lock_language("ml")  # Locks phase → SLOT_FILLING, sets current_slot
                # Rebuild the LLM context with the full slot-filling prompt now
                # that the phase has changed.
                context.messages[0]["content"] = build_system_prompt(
                    state, caller_number=caller_number
                )
                # Pass frame to LLM so it can acknowledge and ask for the name.
                await self.push_frame(frame, direction)
                return

            if decision == ConfirmationResult.NO:
                state.intro_no_count += 1

                if state.intro_no_count == 1:
                    # ── First refusal — give the customer a second chance ──
                    logger.info(
                        "IntroGate: first NO — speaking redirect",
                        call_sid=call_sid,
                    )
                    redirect_msg = (
                        "\u0d36\u0d30\u0d3f. \u0d28\u0d3f\u0d32\u0d35\u0d3f\u0d7d "
                        "\u0d2a\u0d41\u0d24\u0d3f\u0d2f Hyundai \u0d15\u0d3e\u0d7c "
                        "\u0d38\u0d02\u0d2c\u0d28\u0d4d\u0d27\u0d3f\u0d1a\u0d4d\u0d1a "
                        "enquiries \u0d2e\u0d3e\u0d24\u0d4d\u0d30\u0d2e\u0d3e\u0d23\u0d4d "
                        "\u0d1e\u0d19\u0d4d\u0d19\u0d33\u0d41\u0d1f\u0d46 Support Desk-\u0d7d "
                        "\u0d15\u0d48\u0d15\u0d3e\u0d30\u0d4d\u0d2f\u0d02 \u0d1a\u0d46\u0d2f\u0d4d\u0d2f\u0d41\u0d28\u0d4d\u0d28\u0d24\u0d4d. "
                        "\u0d24\u0d3e\u0d19\u0d4d\u0d15\u0d7e\u0d15\u0d4d\u0d15\u0d4d "
                        "\u0d2a\u0d41\u0d24\u0d3f\u0d2f Hyundai \u0d35\u0d3e\u0d39\u0d28\u0d19\u0d4d\u0d19\u0d7e "
                        "\u0d28\u0d4b\u0d15\u0d4d\u0d15\u0d3e\u0d7b \u0d24\u0d3e\u0d7d\u0d2a\u0d4d\u0d2a\u0d30\u0d4d\u0d2f\u0d2e\u0d41\u0d23\u0d4d\u0d1f\u0d4b?"
                    )
                    buffer.add_turn("agent", redirect_msg)
                    await tts.push_frame(TTSSpeakFrame(redirect_msg))
                    # Update the system prompt so LLM knows intro_no_count is now 1
                    context.messages[0]["content"] = build_system_prompt(
                        state, caller_number=caller_number
                    )
                    # Block the original "No" frame from reaching the LLM
                    return

                # ── Second refusal — farewell and terminate ────────────────
                logger.info(
                    "IntroGate: second NO — speaking farewell and terminating",
                    call_sid=call_sid,
                )
                farewell_msg = (
                    "\u0d36\u0d30\u0d3f. Popular Hyundai "
                    "\u0d24\u0d3f\u0d30\u0d1e\u0d4d\u0d1e\u0d46\u0d1f\u0d41\u0d24\u0d4d\u0d24\u0d24\u0d3f\u0d28\u0d4d "
                    "\u0d12\u0d30\u0d41\u0d2a\u0d3e\u0d1f\u0d4d \u0d28\u0d28\u0d4d\u0d26\u0d3f. "
                    "Have a Great Day!"
                )
                buffer.add_turn("agent", farewell_msg)
                await tts.push_frame(TTSSpeakFrame(farewell_msg))
                await _queue_final_message("intro_declined")
                # Block frame — call is over
                return

            # UNCLEAR — let the LLM handle it naturally
            await self.push_frame(frame, direction)

    intro_gate = IntroGateProcessor()

    user_aggregator = LLMUserAggregator(
        context,
        params=LLMUserAggregatorParams(
            user_turn_strategies=UserTurnStrategies(
                start=[MinWordsUserTurnStartStrategy(min_words=2)],
                stop=[SpeechTimeoutUserTurnStopStrategy(timeout_secs=0.5)]
            )
        )
    )
    assistant_aggregator = LLMAssistantAggregator(
        context
        # params=LLMAssistantAggregatorParams(
        #     enable_auto_context_summarization=True,
        #     auto_context_summarization_config=LLMAutoContextSummarizationConfig(
        #         max_unsummarized_messages=20
        #     )
        # )
    )
    filler_filter = FillerFilterProcessor()


    idle_retry_count = 0

    def reset_idle_retry_count():
        nonlocal idle_retry_count
        idle_retry_count = 0

    class IdleRetryResetProcessor(FrameProcessor):
        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if isinstance(frame, UserStartedSpeakingFrame):
                reset_idle_retry_count()
            await self.push_frame(frame, direction)

    idle_retry_reset = IdleRetryResetProcessor()

    async def handle_user_idle(idle_processor: IdleFrameProcessor):
        if not ws_connected["active"]:
            return  # WebSocket gone — suppress all idle TTS/LLM
        if greeting_state["active"]:
            return  # Greeting not yet complete — suppress idle check-in
        if termination.is_closing_or_later:
            return  # Call is already in closing sequence — suppress idle retries
        if idle_in_progress_state["active"]:
            return

        nonlocal idle_retry_count
        idle_retry_count += 1
        idle_in_progress_state["active"] = True

        if idle_retry_count == 1:
            await idle_processor.push_frame(
                LLMMessagesAppendFrame(
                    [
                        {
                            "role": "user",
                            "content": (
                                "The customer has gone quiet. As Priya, gently check in — "
                                "in Malayalam, warm and brief, e.g. asking if they're still "
                                "there. Do not repeat your full introduction. Keep it to one "
                                "short sentence."
                            ),
                        }
                    ],
                    run_llm=True,
                )
            )
            return

        if idle_retry_count == 2:
            await idle_processor.push_frame(
                LLMMessagesAppendFrame(
                    [
                        {
                            "role": "user",
                            "content": (
                                "The customer is still silent after your first check-in. As "
                                "Priya, ask once more, briefly and politely, in Malayalam, "
                                "whether they'd like to continue — let them know you'll have "
                                "to end the call if there's no response. One short sentence."
                            ),
                        }
                    ],
                    run_llm=True,
                )
            )
            return

        # Third attempt: give up and end the call.
        await _queue_final_message("idle_timeout")

    user_idle = IdleFrameProcessor(
        callback=handle_user_idle,
        timeout=18.0,
        types=[UserStartedSpeakingFrame, BotStartedSpeakingFrame],
    )

    llm_timing = {"start": 0}
    latency = {
        "speech_end": 0,
        "stt_final": 0,
        "llm_start": 0,
        "llm_first": 0,
        "tts_first": 0,
    }

    class LLMPreTimingProcessor(FrameProcessor):
        async def process_frame(self, frame: Frame, direction: FrameDirection):
            if isinstance(frame, LLMRunFrame):
                llm_timing["start"] = time.time()
                latency["llm_start"] = time.time()
                logger.info(
                    "LATENCY LLM START",
                    after_stt=round(
                        latency["llm_start"] - latency["stt_final"], 3
                    ) if latency["stt_final"] else None,
                )
                logger.info("LLM turn starting...")
            await super().process_frame(frame, direction)
            await self.push_frame(frame, direction)

    class LLMPostTimingProcessor(FrameProcessor):
        async def process_frame(self, frame: Frame, direction: FrameDirection):
            if isinstance(frame, LLMFullResponseStartFrame):
                latency["llm_first"] = time.time()
                logger.info(
                    "LATENCY LLM FIRST",
                    llm_latency=round(
                        latency["llm_first"] - latency["llm_start"], 3
                    ),
                )
                if llm_timing["start"] > 0:
                    logger.info(f"LLM TTFT: {time.time() - llm_timing['start']:.3f}s")
            elif isinstance(frame, LLMFullResponseEndFrame):
                if llm_timing["start"] > 0:
                    logger.info(f"LLM Total Turn Time: {time.time() - llm_timing['start']:.3f}s")
                    llm_timing["start"] = 0
            await super().process_frame(frame, direction)
            await self.push_frame(frame, direction)

    class TranscriptRecorder(FrameProcessor):
        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            if isinstance(frame, TranscriptionFrame) and frame.text:
                latency["stt_final"] = time.time()
                logger.info(
                    "LATENCY STT",
                    stt_latency=round(
                        latency["stt_final"] - latency["speech_end"], 3
                    ) if latency["speech_end"] else None,
                    text=frame.text,
                )
                buffer.add_turn("customer", frame.text)
            await self.push_frame(frame, direction)

    class AgentTranscriptRecorder(FrameProcessor):
        def __init__(self):
            super().__init__()
            self._text_buffer = ""
            self._farewell_detected = False

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            if isinstance(frame, TTSSpeakFrame):
                buffer.add_turn("agent", frame.text.strip())
            elif isinstance(frame, TextFrame):
                self._text_buffer += frame.text
                if not self._farewell_detected:
                    lower_text = self._text_buffer.lower()
                    if "have a great day" in lower_text or "വിളിച്ചതിന് നന്ദി" in lower_text:
                        self._farewell_detected = True
                        logger.info("Farewell phrase detected in LLM stream; locking mic", call_sid=call_sid)
                        await _queue_final_message_after_llm_farewell("business_complete")
            elif isinstance(frame, LLMFullResponseEndFrame):
                if self._text_buffer.strip():
                    buffer.add_turn("agent", self._text_buffer.strip())
                self._text_buffer = ""
                if self._farewell_detected:
                    logger.info("LLM finished farewell turn; queuing CallTerminationFrame", call_sid=call_sid)
                    await self.push_frame(CallTerminationFrame(), direction)
            elif isinstance(frame, (EndFrame, UserStartedSpeakingFrame)):
                if self._text_buffer.strip():
                    buffer.add_turn("agent", self._text_buffer.strip())
                self._text_buffer = ""
            await self.push_frame(frame, direction)

    transcript_recorder = TranscriptRecorder()
    agent_recorder = AgentTranscriptRecorder()

    llm_pre_timing = LLMPreTimingProcessor()
    llm_post_timing = LLMPostTimingProcessor()
    tts_normalizer = TTSNormalizerProcessor()
    usage_recorder = UsageMetricsRecorder(buffer)

    pipeline = Pipeline(
        [
            transport.input(),
            silero_gate,       # Silero VAD second — owns turn detection
            mic_gate,
            stt,
            filler_filter,
            transcript_recorder,
            intro_gate,             # ← NEW: intro gate (before LLM, blocks non-enquiry calls)
            user_termination_intent,
            termination_input_gate,
            user_aggregator,
            idle_retry_reset,
            user_idle,
            termination_llm_gate,
            llm_pre_timing,
            llm,
            llm_post_timing,
            tts_normalizer,
            agent_recorder,
            tts,
            usage_recorder,
            transport.output(),
            speech_lifecycle,
            assistant_aggregator,
        ]
    )

    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            allow_interruptions=True,
            audio_in_sample_rate=8000,
            audio_out_sample_rate=8000,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
    )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected, triggering intro gate greeting", call_sid=call_sid)
        IST = pytz.timezone("Asia/Kolkata")
        now = datetime.now(IST)
        # time_greeting = "GOOD MORNING" if now.hour < 12 else "GOOD AFTERNOON"
        if now.hour < 12:
            time_greeting = "Good morning"
        elif now.hour < 17:
            time_greeting = "Good afternoon"
        else:
            time_greeting = "Good evening"
        await _disable_interruptions()
        await task.queue_frame(
            TTSSpeakFrame(
                # "നമസ്കാരം! Popular Hyundai Kerala-ലേക്ക് സ്വാഗതം. "
                # "ഞാൻ Priya, നിങ്ങളുടെ AI sales assistant..."
                # "നിങ്ങളുടെ പേര് ഒന്ന് പറയാമോ?"
                f"{time_greeting}, Popular Hyundai Support Desk-ൽ നിന്ന് Priya ആണ് സംസാരിക്കുന്നത്. പുതിയ Hyundai കാർ എടുക്കുന്നതിനെക്കുറിച്ച് അന്വേഷിക്കാനാണോ താങ്കൾ വിളിച്ചത്?"
            )
        )

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Transport client disconnected — cancelling pipeline", call_sid=call_sid)
        buffer.end_reason = "dropped"
        ws_connected["active"] = False
        # Get whatever data has been collected so far
        try:
            IST = pytz.timezone("Asia/Kolkata")
            ended_at = datetime.now(IST)
            await save_caller_to_db(call_sid,caller_number,buffer,ended_at)
            logger.info(
                "Dropped-call data saved successfully",
                call_sid=call_sid,
            )
        except Exception as e:
            logger.exception(
                f"Failed to save dropped-call data — keeping in memory {e}",
                call_sid=call_sid,
            )
        await task.cancel(reason="websocket-disconnected")

    runner = PipelineRunner()

    logger.info("Pipeline built", call_sid=call_sid)
    # hangup_task is None — no asyncio.create_task is used in this pipeline.
    # The tuple shape is (task, runner, hangup_task) to allow twilio_webhook
    # to cancel any future background tasks without a signature change.
    return task, runner, None, buffer
