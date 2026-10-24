"""
PJSUA2 CallSession

Mirrors exactly what app/api/twilio_webhook.py's twilio_ws() does per call:
build the pipeline, run it, clean up the session on disconnect. The only
difference is the "websocket" it hands to build_call_pipeline() is our
PJSUA2FakeWebSocket instead of a real fastapi.WebSocket - build_call_pipeline
itself doesn't need to know the difference (aside from the pipecat_pipeline.py
edits described in the integration notes: no Twilio start-message read, and
PJSUA2Serializer instead of TwilioFrameSerializer).
"""

from datetime import datetime
import asyncio
from collections import deque

import pjsua2 as pj
import structlog

from app.voice.pjsua_files.pjsua2_ws_adapter import PJSUA2FakeWebSocket
from app.voice.session_store import delete_session
import os

import pytz

logger = structlog.get_logger(__name__)

# 20ms of PCM16 audio at 8000 Hz mono = 160 samples x 2 bytes/sample.
# This is the ONE frame size AIAudioBridge's port will ever accept per
# onFrameRequested callback (frameTimeUsec=20000 below). Every item queued
# for outbound playback must be exactly this size - a mismatch here is what
# causes audible clicking/static, because PJSUA2/the PCMA encoder is fed a
# buffer that doesn't match one codec frame's worth of samples.
FRAME_BYTES_8KHZ_20MS = 320

# 20ms of PCM silence, same size as above. Sent when the bot has nothing to
# say, so PJSUA2 always gets a valid, correctly-sized AUDIO frame instead of
# FRAME_TYPE_NONE (which some remote endpoints reject as invalid RTP).
SILENCE_FRAME_8KHZ_20MS = bytes(FRAME_BYTES_8KHZ_20MS)


class AIAudioBridge(pj.AudioMediaPort):
    """Every 20ms: hand PJSUA2 outbound TTS audio, or receive inbound caller
    audio. Must never block - both callbacks fire on PJSUA2's own thread."""

    def __init__(self, session: "CallSession"):
        super().__init__()
        self.session = session
        self._diag_count = 0

        fmt = pj.MediaFormatAudio()
        fmt.type = pj.PJMEDIA_TYPE_AUDIO
        fmt.clockRate = 8000
        fmt.channelCount = 1
        fmt.bitsPerSample = 16
        fmt.frameTimeUsec = 20000
        self.createPort("ai_bridge", fmt)

    def onFrameRequested(self, frame):
        pcm = self.session.pop_outbound_pcm()
        audio = pcm if pcm else SILENCE_FRAME_8KHZ_20MS

        # ByteVector is std::vector<unsigned char> (confirmed by diagnostic).
        # The constructor ByteVector(bytes) creates a properly-filled vector
        # directly from Python bytes. Property assignment frame.buf = ...
        # persists to the underlying C++ MediaFrame via the SWIG setter.
        #
        # The PREVIOUS approach (frame.buf[:320] = audio) was a silent no-op:
        # frame.buf starts with len=0 in onFrameRequested, and slice-assigning
        # 320 bytes into a zero-length vector does nothing.
        frame.buf = pj.ByteVector(audio)
        frame.size = len(audio)
        frame.type = pj.PJMEDIA_FRAME_TYPE_AUDIO

        # Diagnostic: log every 250 frames (~5s) to verify the director
        # is correctly propagating ByteVector data back to C++.
        self._diag_count += 1
        if self._diag_count <= 5 or self._diag_count % 250 == 0:
            import sys
            sys.stderr.write(
                f"[AUDIO_DIAG] #{self._diag_count}: "
                f"buf_len={len(frame.buf)} "
                f"frame.size={frame.size} "
                f"has_pcm={pcm is not None} "
                f"first4={audio[:4].hex() if audio else 'none'}\n"
            )
            sys.stderr.flush()

    def onFrameReceived(self, frame):
        # frame.buf is a pre-allocated buffer; frame.size is the actual audio
        # data length. Slice to frame.size to avoid feeding zero-padded garbage
        # to the pipeline (Silero VAD and AIC filter are sensitive to this).
        pcm_bytes = bytes(frame.buf)[:frame.size]
        self.session.push_inbound_pcm(pcm_bytes)


class CallSession:
    def __init__(self, loop, call, call_sid, state, warm, build_call_pipeline):
        self.call = call
        self.loop = loop
        self.call_sid = call_sid
        self.state = state
        self.warm = warm
        self.build_call_pipeline = build_call_pipeline

        self.fake_ws = PJSUA2FakeWebSocket()
        self._out_buffer = deque()   # queue of exact 320-byte frames only
        # Leftover partial frame between pushes. Only ever touched from the
        # asyncio loop thread (the producer side of _on_outbound_pcm), so no
        # locking is needed - the PJSUA2 thread only ever pops full frames
        # off self._out_buffer, which is a thread-safe deque operation.
        self._out_leftover = bytearray()
        self.fake_ws.outbound_callback = self._on_outbound_pcm

        self._bridge = None
        self.task = None
        self.runner = None
        self._run_future = None

        self._pushed_bytes = 0
        self._popped_frames = 0
        self._starved_frames = 0
        self._hangup_requested = False
        self._cleanup_started = False

    # def attach_media(self, call_audio_media):
    #     self._bridge = AIAudioBridge(self)
    #     call_audio_media.startTransmit(self._bridge)   # caller audio -> us
    #     self._bridge.startTransmit(call_audio_media)    # our audio -> caller

    #     self._run_future = asyncio.run_coroutine_threadsafe(self._run(), self.loop)

    def attach_media(self, call_audio_media):
        if self._bridge is None:
            self._bridge = AIAudioBridge(self)

        call_audio_media.startTransmit(self._bridge)
        self._bridge.startTransmit(call_audio_media)

        if self._run_future is None:
            logger.info("Scheduling pipeline", call_sid=self.call_sid)
            self._run_future = asyncio.run_coroutine_threadsafe(
                self._run(),
                self.loop,
            )

    # def attach_media(self, call_audio_media):
    #     print("attach_media called")

    #     self._player = pj.AudioMediaPlayer()

    #     wav_path = os.path.join(
    #         os.path.dirname(__file__),
    #         "test_fixed.wav",
    #     )

    #     info = self.call.getInfo()
    #     print("REMOTE RTP:", info.remoteUri)
    #     print("CALL STATE:", info.stateText)

    #     print("Opening:", wav_path)

    #     self._player.createPlayer(wav_path)
    #     print("Player created")

    #     self._player.startTransmit(call_audio_media)
    #     print(call_audio_media.getPortId())
    #     print(self._player.getPortId())
    #     print("Transmit started")

    async def _run(self):
        buffer = None
        try:
            self.task, self.runner, _, buffer = await self.build_call_pipeline(
                self.call_sid,
                self.fake_ws,
                self.state,
                self.warm,
                on_call_termination=self.terminate_call,
            )
            logger.info("Starting Pipecat pipeline (PJSUA2)", call_sid=self.call_sid)
            await self.runner.run(self.task)
            logger.info("Pipeline finished naturally", call_sid=self.call_sid)
        except Exception as exc:
            logger.exception("Error in PJSUA2 pipeline", call_sid=self.call_sid, error=str(exc))
        finally:
            delete_session(self.call_sid)
            logger.info("Session cleaned up", call_sid=self.call_sid)

    # called from the PJSUA2 background thread - must be instant, no async
    def push_inbound_pcm(self, pcm_bytes: bytes):
        self.loop.call_soon_threadsafe(self.fake_ws.feed_inbound, pcm_bytes)

    # called from the asyncio loop thread (producer side) - chunks whatever
    # size Cartesia/pipecat hands us into exact FRAME_BYTES_8KHZ_20MS pieces,
    # so onFrameRequested (consumer, PJSUA2 thread) only ever sees correctly
    # sized frames. This is the actual fix for the static/crackling audio -
    # previously arbitrary-sized chunks were queued directly, causing PJSUA2
    # to encode misaligned/oversized buffers as PCMA.
    def _on_outbound_pcm(self, data: bytes):
        self._pushed_bytes += len(data)
        self._out_leftover.extend(data)
        while len(self._out_leftover) >= FRAME_BYTES_8KHZ_20MS:
            frame = bytes(self._out_leftover[:FRAME_BYTES_8KHZ_20MS])
            del self._out_leftover[:FRAME_BYTES_8KHZ_20MS]
            self._out_buffer.append(frame)

    # called from the PJSUA2 background thread - must be instant, no async
    def pop_outbound_pcm(self):
        self._popped_frames += 1
        if self._out_buffer:
            return self._out_buffer.popleft()
        self._starved_frames += 1
        if self._popped_frames % 100 == 0:   # log every ~2s
            logger.info(
                "audio bridge stats",
                call_sid=self.call_sid,
                pushed_bytes=self._pushed_bytes,
                popped_frames=self._popped_frames,
                starved_frames=self._starved_frames,
            )
        return None

    async def terminate_call(self, reason: str = "app-requested"):
        if self._hangup_requested:
            return
        self._hangup_requested = True
        logger.info("Terminating PJSUA2 call", call_sid=self.call_sid, reason=reason)

        # BotStoppedSpeakingFrame means Pipecat has finished producing audio,
        # but PJSUA2 may still have buffered 20 ms frames waiting for RTP.
        # Cartesia TTS is very fast, so the final message might take 8-10 seconds to play.
        await self._drain_outbound_audio(max_wait_seconds=15.0)

        try:
            info = self.call.getInfo()
            if info.state == pj.PJSIP_INV_STATE_DISCONNECTED:
                return
        except Exception as exc:
            logger.warning("Could not inspect call before hangup", call_sid=self.call_sid, error=str(exc))

        try:
            param = pj.CallOpParam()
            self.call.hangup(param)
            logger.info("SIP BYE requested", call_sid=self.call_sid, reason=reason)
        except Exception as exc:
            logger.exception("Failed to hang up PJSUA2 call", call_sid=self.call_sid, error=str(exc))

    async def _drain_outbound_audio(self, max_wait_seconds: float):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max_wait_seconds
        while loop.time() < deadline:
            if not self._out_buffer and not self._out_leftover:
                await asyncio.sleep(0.12)
                return
            await asyncio.sleep(0.02)
        logger.warning("Timed out waiting for outbound audio to drain", call_sid=self.call_sid)

    def stop(self):
        async def _cleanup():
            if self._cleanup_started:
                return
            self._cleanup_started = True
            try:
                await self.fake_ws.close()
            except Exception:
                pass
            if self.task is not None:
                try:
                    await self.task.cancel()
                except Exception:
                    pass

        asyncio.run_coroutine_threadsafe(_cleanup(), self.loop)
