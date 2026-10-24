"""
PJEngine - boots the PJSUA2 SIP stack once, at app startup.
"""

import sys
import threading
import pjsua2 as pj
from app.config import settings


# ── Custom log writer ──────────────────────────────────────────────────────────

# Substring patterns in PJSUA2 log messages that we want to silently discard.
# These are benign STUN binding-request keepalives sent every ~1.2 s by the
# Grandstream UCM6301 to our RTP port. PJSUA2 tries to decode them as RTP,
# fails with PJMEDIA_RTP_EINVER, and logs an error — but the audio stream is
# completely unaffected (the STUN packet is discarded and processing continues).
_SUPPRESSED_LOG_FRAGMENTS = (
    "RTP decode error: Invalid RTP version",
)


class FilteredLogWriter(pj.LogWriter):
    """Routes PJSUA2 log entries to stdout, suppressing known-harmless noise."""

    def write(self, entry: pj.LogEntry):
        msg = entry.msg
        for fragment in _SUPPRESSED_LOG_FRAGMENTS:
            if fragment in msg:
                return  # silently drop — it is just a STUN keepalive
        # Write everything else exactly as PJSUA2 formatted it.
        sys.stdout.write(msg)
        sys.stdout.flush()


class PJEngine:
    def __init__(self, sip_port: int = 5060):
        self.ep = pj.Endpoint()
        self.ep.libCreate()

        ep_cfg = pj.EpConfig()

        # Conference bridge clock rate MUST match the codec and AudioMediaPort
        # rate (8 kHz). The default (16 kHz) causes double resampling on every
        # frame path (8k→16k→8k) which can corrupt or silence the audio.
        ep_cfg.medConfig.clockRate = 8000
        ep_cfg.medConfig.sndclockRate = 8000
        ep_cfg.medConfig.channelCount = 1
        ep_cfg.medConfig.audioFramePtime = 20

        ep_cfg.logConfig.level = 5
        ep_cfg.logConfig.consoleLevel = 5
        # Install the filtered log writer before libInit() so even early
        # PJSUA2 startup messages pass through our writer.
        self._log_writer = FilteredLogWriter()   # keep a strong reference
        ep_cfg.logConfig.writer = self._log_writer
        # Do NOT set ep_cfg.logConfig.decor — the PJSUA2 default value already
        # includes timestamps, sender filename, and a trailing newline on every
        # entry. Setting decor=0 would strip all formatting and cause log lines
        # to run together.
        self.ep.libInit(ep_cfg)

        sip_transport_cfg = pj.TransportConfig()
        sip_transport_cfg.port = settings.sip_listen_port
        sip_transport_cfg.boundAddress = "0.0.0.0"
        sip_transport_cfg.publicAddress = settings.sip_public_ip

        self.ep.transportCreate(pj.PJSIP_TRANSPORT_UDP, sip_transport_cfg)

        self.ep.libStart()

        self.ep.audDevManager().setNullDev()

        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def _poll_loop(self):
        # required: this thread wasn't created by pjlib itself, so it must
        # be registered before any pjlib calls, or PJSUA2 asserts/crashes.
        self.ep.libRegisterThread("pjsua_poll_thread")

        while self._running:
            self.ep.libHandleEvents(20)

    def shutdown(self):
        self._running = False
        self.ep.libDestroy()


pj_engine = PJEngine()
