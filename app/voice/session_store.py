from dataclasses import asdict

from app.voice.state import CallState

_sessions: dict[str, CallState] = {}

def create_session(call_sid: str, caller_number: str | None = None, extension_number: str | None = None) -> CallState:
    state = CallState(call_sid=call_sid, caller_number=caller_number, extension_number=extension_number)
    _sessions[call_sid] = state
    return state

def get_session(call_sid: str) -> CallState | None:
    return _sessions.get(call_sid)

def delete_session(call_sid: str) -> None:
    _sessions.pop(call_sid, None)

def get_all_sessions() -> dict[str, CallState]:
    return _sessions


def serialize_session(state: CallState) -> dict:
    return {
        "call_sid": state.call_sid,
        "phase": state.phase.name,
        "current_slot": state.current_slot,
        "correction_slot": state.correction_slot,
        "pending_slots": state.pending_slots,
        "confirmed_slots": state.confirmed_slots,
        "legacy_slots": state.slots,
        "missing_slots": state.missing_slots(),
        "audit_events": [asdict(event) for event in state.audit_events],
        "transcript": state.transcript,
    }


def get_serialized_sessions() -> dict[str, dict]:
    return {call_sid: serialize_session(state) for call_sid, state in _sessions.items()}
