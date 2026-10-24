"""
Server-side state machine for the demo call flow. The LLM does intent
classification and slot extraction via prompting, but the STATE ITSELF —
which phase the call is in, whether it's allowed to end, how many reprompts
have happened — is tracked here, not trusted to the model.

Demo scope: single intent ("general enquiry"), single language lock, no DB.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, auto
from typing import Any

from app.voice.language import LanguageProfile, resolve_language

MAX_REPROMPTS = 2
REQUIRED_SLOTS = ("name", "phone", "vehicle_interest", "location","callback_time")  # "budget" temporarily removed


class CallPhase(Enum):
    INTRO_GATE = auto()         # opening gate: confirm customer is calling about a new car enquiry
    GREETING = auto()
    LANGUAGE_LOCK = auto()      # waiting on first user utterance to lock language
    SLOT_FILLING = auto()
    CONFIRM = auto()
    CLOSING = auto()
    SPEAKING_FINAL_MESSAGE = auto()
    TERMINATING = auto()
    ENDED = auto()



# ── Slot value ────────────────────────────────────────────────────────────────

@dataclass
class SlotValue:
    pending: str | None = None
    confirmed: str | None = None
    requires_confirmation: bool = True


@dataclass
class AuditEvent:
    event: str
    phase: str
    details: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class CallState:
    call_sid: str
    caller_number: str | None = None
    extension_number: str | None = None
    phase: CallPhase = CallPhase.INTRO_GATE
    intro_no_count: int = 0                  # number of times customer declined during intro gate
    language: LanguageProfile | None = None  # locked after first user turn
    slots: dict[str, str | None] = field(
        default_factory=lambda: {slot: None for slot in REQUIRED_SLOTS}
    )
    slot_values: dict[str, SlotValue] = field(
        default_factory=lambda: {slot: SlotValue(requires_confirmation=(slot == "phone")) for slot in REQUIRED_SLOTS}
    )
    reprompt_count: int = 0
    transcript: list[dict] = field(default_factory=list)  # [{role, text}, ...]
    current_slot: str | None = None
    correction_slot: str | None = None
    audit_events: list[AuditEvent] = field(default_factory=list)
    processed_tool_calls: set[tuple[str, str, str]] = field(default_factory=set)

    @property
    def pending_slots(self) -> dict[str, str | None]:
        return {slot: value.pending for slot, value in self.slot_values.items()}

    @property
    def confirmed_slots(self) -> dict[str, str | None]:
        return {slot: value.confirmed for slot, value in self.slot_values.items()}

    def set_pending_slot(self, slot_name: str, value: str | None) -> None:
        self._require_known_slot(slot_name)
        self.slot_values[slot_name].pending = value

    def propose_slot(self, slot_name: str, value: str) -> str:
        self._require_known_slot(slot_name)
        current = self.slot_values[slot_name]

        if current.confirmed == value:
            return "already_confirmed"

        if current.pending == value:
            return "already_pending"

        current.pending = value
        return "pending"

    def confirm_slot(self, slot_name: str) -> bool:
        self._require_known_slot(slot_name)
        pending = self.slot_values[slot_name].pending
        if pending is None:
            return False
        self.slot_values[slot_name].confirmed = pending
        self.slot_values[slot_name].pending = None
        self.slots[slot_name] = pending
        return True

    def reject_pending_slot(self, slot_name: str) -> bool:
        self._require_known_slot(slot_name)
        if self.slot_values[slot_name].pending is None:
            return False
        self.slot_values[slot_name].pending = None
        return True

    def confirm_all_pending_slots(self) -> list[str]:
        confirmed: list[str] = []
        for slot_name in self.slot_values:
            if self.confirm_slot(slot_name):
                confirmed.append(slot_name)
        return confirmed

    def _require_known_slot(self, slot_name: str) -> None:
        if slot_name not in self.slot_values:
            raise KeyError(f"unknown slot {slot_name}")

    def next_missing_slot(self) -> str | None:
        missing = self.missing_slots()
        return missing[0] if missing else None

    def mark_tool_call(self, function_name: str, slot_name: str, value: str) -> bool:
        fingerprint = (function_name, slot_name, value)
        if fingerprint in self.processed_tool_calls:
            return False
        self.processed_tool_calls.add(fingerprint)
        return True

    def add_audit_event(self, event: str, **details: Any) -> AuditEvent:
        audit_event = AuditEvent(event=event, phase=self.phase.name, details=details)
        self.audit_events.append(audit_event)
        return audit_event

    def lock_language(self, detected_code: str | None) -> None:
        if self.language is None:
            self.language = resolve_language(detected_code)
            self.phase = CallPhase.SLOT_FILLING
            self.current_slot = self.next_missing_slot()
            self.add_audit_event("language_locked", language=self.language.code)

    def missing_slots(self) -> list[str]:
        return [slot for slot, value in self.confirmed_slots.items() if not value]

    def all_slots_filled(self) -> bool:
        return len(self.missing_slots()) == 0

    def record_turn(self, role: str, text: str) -> None:
        self.transcript.append({"role": role, "text": text})

    def register_silence(self) -> bool:
        """Returns True if the reprompt budget is exhausted and the call
        should move to graceful exit."""
        self.reprompt_count += 1
        return self.reprompt_count > MAX_REPROMPTS
