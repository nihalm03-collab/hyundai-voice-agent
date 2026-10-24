"""
AIAccount + AICall - registers as the Grandstream extension, auto-answers
incoming calls, and hands each one off to a CallSession.
"""

import re

import pjsua2 as pj
import structlog

logger = structlog.get_logger(__name__)


# ── Simple SIP caller number extraction ──────────────────────────────────────

_SIP_USER_RE = re.compile(r"sip:([^@;>\s?]+)", re.IGNORECASE)
_ANONYMOUS_TOKENS = frozenset(
    {"anonymous", "unknown", "restricted", "private", "blocked", "withheld"}
)


def _extract_caller_number(remote_uri: str, remote_contact: str = "") -> str | None:
    """Return a 10-digit Indian mobile number from the SIP From URI, or None.

    Tries ci.remoteUri first, then ci.remoteContact as a fallback.
    Returns None for anonymous callers, international numbers, or malformed URIs.
    """
    for uri in (remote_uri or "", remote_contact or ""):
        m = _SIP_USER_RE.search(uri)
        if not m:
            continue
        user = m.group(1)
        if user.lower() in _ANONYMOUS_TOKENS:
            return None
        digits = re.sub(r"\D", "", user)
        # Strip common country-code prefixes
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        # Accept valid Indian mobile: starts with 6–9, exactly 10 digits
        if re.fullmatch(r"[6-9]\d{9}", digits):
            return digits
    return None


# ── PJSUA2 account + call classes ─────────────────────────────────────────────

class AIAccount(pj.Account):
    def __init__(self, engine, on_incoming_call):
        super().__init__()
        self.engine = engine
        self.on_incoming_call = on_incoming_call

    def onRegState(self, prm):
        ai = self.getInfo()
        logger.info("SIP registration state", status=ai.regStatus, text=ai.regStatusText)

    def onIncomingCall(self, prm):
        call = AICall(self, prm.callId)
        ci = call.getInfo()

        # Extract the caller's phone number as a plain string before answering.
        caller_number = _extract_caller_number(ci.remoteUri, ci.remoteContact)
        logger.info(
            "Incoming call",
            caller_number_available=caller_number is not None,
            raw_uri=ci.remoteUri,
        )

        call_op_param = pj.CallOpParam()
        call_op_param.statusCode = pj.PJSIP_SC_OK
        call.answer(call_op_param)
        self.on_incoming_call(call, caller_number)


class AICall(pj.Call):
    def __init__(self, acc, call_id):
        super().__init__(acc, call_id)
        self.session = None  # set by main.py's handle_incoming_call

    def onCallState(self, prm):
        ci = self.getInfo()
        # logger.info("SIP call state", state=ci.stateText)
        logger.info(
            "---------------SIP call state------------",
            call_id=ci.id,
            state=ci.state,
            state_text=ci.stateText,
            last_status_code=ci.lastStatusCode,
            last_reason=ci.lastReason,
            remote_uri=ci.remoteUri,
            remote_contact=ci.remoteContact,
        )
        if ci.state == pj.PJSIP_INV_STATE_DISCONNECTED:
            if self.session:
                self.session.stop()

    def onCallMediaState(self, prm):
        ci = self.getInfo()
        for mi in ci.media:
            if mi.type == pj.PJMEDIA_TYPE_AUDIO and mi.status == pj.PJSUA_CALL_MEDIA_ACTIVE:
                if self.session:
                    self.session.attach_media(self.getAudioMedia(mi.index))
                    audio = self.getAudioMedia(mi.index)
                    print(type(audio))
                    print(audio.getPortId())


def register_account(engine, ucm_ip, extension, password, on_incoming_call, public_ip=None):
    acc_cfg = pj.AccountConfig()
    acc_cfg.idUri = f"sip:{extension}@{ucm_ip}"
    acc_cfg.regConfig.registrarUri = f"sip:{ucm_ip}"
    cred = pj.AuthCredInfo("digest", "*", extension, 0, password)
    acc_cfg.sipConfig.authCreds.append(cred)

    if public_ip:
        # this is the RTP media transport's config - separate from the SIP
        # transport's publicAddress, and the actual thing that fixes what
        # IP gets advertised in the SDP "c=" line for audio.
        acc_cfg.mediaConfig.transportConfig.boundAddress = "0.0.0.0"
        acc_cfg.mediaConfig.transportConfig.publicAddress = public_ip
        acc_cfg.mediaConfig.transportConfig.port = 10000
        acc_cfg.mediaConfig.transportConfig.portRange = 20
        acc_cfg.mediaConfig.srtpUse = pj.PJMEDIA_SRTP_DISABLED

    # belt-and-suspenders: let pjsua auto-correct the SDP address too,
    # in case the manual public_ip ever goes stale (e.g. DHCP change)
    acc_cfg.natConfig.sdpNatRewriteUse = True

    acc = AIAccount(engine, on_incoming_call)
    acc.create(acc_cfg)
    return acc


def make_outbound_call(account: pj.Account, destination_uri: str) -> AICall:
    """Initiates an outbound SIP call using the provided account."""
    call = AICall(account, pj.PJSUA_INVALID_ID)
    call_op_param = pj.CallOpParam()
    call_op_param.opt.audioCount = 1
    call_op_param.opt.videoCount = 0

    try:
        call.makeCall(destination_uri, call_op_param)
        logger.info("Outbound call initiated", destination=destination_uri)
    except pj.Error as err:
        logger.error("Error making outbound call", error=str(err), destination=destination_uri)
        raise

    return call