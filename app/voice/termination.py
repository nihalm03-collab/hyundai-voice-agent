from dataclasses import dataclass

from app.voice.state import CallPhase, CallState


FINAL_MESSAGES = {
    # business_complete is kept as a safety fallback (e.g. if confirm_details is
    # ever called on a legacy code path). In the normal flow the LLM speaks the
    # farewell itself before calling end_call(), so user_requested is "" (silent).
    "business_complete": (
        "നന്ദി. ഞങ്ങളുടെ Hyundai sales advisor നിങ്ങൾ പറഞ്ഞ സമയത്ത് നിങ്ങളെ ബന്ധപ്പെടും. "
        "നമസ്കാരം."
    ),
    # Empty: the LLM already spoke the farewell (with callback time) before
    # calling end_call(). Playing another message here would double-speak.
    "user_requested": "",
    "idle_timeout": (
        "ക്ഷമിക്കണം, നിങ്ങളെ ബന്ധപ്പെടാൻ കഴിയാത്തതിനാൽ ഞാൻ ഈ call അവസാനിപ്പിക്കുന്നു. "
        "ആവശ്യമുള്ളപ്പോൾ ദയവായി വീണ്ടും വിളിക്കൂ. നന്ദി."
    ),
    # Empty: IntroGateProcessor already pushed the farewell TTSSpeakFrame directly
    # before calling _queue_final_message, so no second TTS is needed.
    "intro_declined": "",
}



@dataclass
class TerminationController:
    state: CallState
    reason: str | None = None
    final_message: str | None = None
    final_tts_queued: bool = False
    end_frame_queued: bool = False
    hangup_requested: bool = False
    ended: bool = False

    @property
    def is_closing_or_later(self) -> bool:
        return self.state.phase in {
            CallPhase.CLOSING,
            CallPhase.SPEAKING_FINAL_MESSAGE,
            CallPhase.TERMINATING,
            CallPhase.ENDED,
        }

    @property
    def accepts_conversation_frames(self) -> bool:
        return not self.is_closing_or_later

    def request_close(self, reason: str, final_message: str | None = None) -> bool:
        if self.state.phase in {
            CallPhase.SPEAKING_FINAL_MESSAGE,
            CallPhase.TERMINATING,
            CallPhase.ENDED,
        }:
            return False
        if self.state.phase != CallPhase.CLOSING:
            self.state.phase = CallPhase.CLOSING
        self.state.current_slot = None
        self.reason = self.reason or reason
        self.final_message = self.final_message or final_message or FINAL_MESSAGES.get(
            reason, FINAL_MESSAGES["user_requested"]
        )
        self.state.add_audit_event("termination_requested", reason=self.reason)
        return True

    def mark_final_tts_queued(self) -> bool:
        if self.final_tts_queued:
            return False
        self.final_tts_queued = True
        self.state.phase = CallPhase.SPEAKING_FINAL_MESSAGE
        self.state.add_audit_event("termination_final_tts_queued", reason=self.reason)
        return True

    def mark_terminating(self) -> bool:
        if self.state.phase in {CallPhase.TERMINATING, CallPhase.ENDED}:
            return False
        self.state.phase = CallPhase.TERMINATING
        self.state.add_audit_event("termination_started", reason=self.reason)
        return True

    def mark_end_frame_queued(self) -> bool:
        if self.end_frame_queued:
            return False
        self.end_frame_queued = True
        self.state.add_audit_event("termination_end_frame_queued", reason=self.reason)
        return True

    def mark_hangup_requested(self) -> bool:
        if self.hangup_requested:
            return False
        self.hangup_requested = True
        self.state.add_audit_event("termination_hangup_requested", reason=self.reason)
        return True

    def mark_ended(self) -> bool:
        if self.ended:
            return False
        self.ended = True
        self.state.phase = CallPhase.ENDED
        self.state.current_slot = None
        self.state.add_audit_event("termination_ended", reason=self.reason)
        return True
