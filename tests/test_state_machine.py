from app.voice.state import CallPhase, CallState
from app.voice.state_machine import BookingStateMachine


def test_state_machine_advances_current_slot_after_confirmation():
    state = CallState(call_sid="call-1")
    machine = BookingStateMachine(state)

    proposal = machine.propose_slot("name", "Rahul")
    confirmation = machine.confirm_slot("name", "yes")

    assert proposal["phase"] == CallPhase.CONFIRM.name
    assert confirmation["phase"] == CallPhase.SLOT_FILLING.name
    assert state.current_slot == "phone_number"
    assert state.confirmed_slots["name"] == "Rahul"


def test_state_machine_enters_summary_confirmation_after_all_slots_confirmed():
    state = CallState(call_sid="call-1")
    machine = BookingStateMachine(state)

    machine.propose_slot("name", "Rahul")
    machine.confirm_slot("name", "yes")
    machine.propose_slot("phone_number", "98765 43210")
    machine.confirm_slot("phone_number", "yes")
    machine.propose_slot("reason", "service booking")
    result = machine.confirm_slot("reason", "yes")

    assert result["phase"] == CallPhase.CONFIRM.name
    assert state.current_slot is None
    assert state.all_slots_filled() is True


def test_state_machine_tracks_correction_pending():
    state = CallState(call_sid="call-1")
    machine = BookingStateMachine(state)

    machine.propose_slot("phone_number", "98765 43210")
    machine.confirm_slot("phone_number", "yes")
    correction = machine.propose_slot("phone_number", "91234 56789")

    assert correction["status"] == "correction_pending"
    assert state.correction_slot == "phone_number"
    assert state.pending_slots["phone_number"] == "9123456789"
    assert state.confirmed_slots["phone_number"] == "9876543210"


def test_state_machine_confirmation_accepts_correction():
    state = CallState(call_sid="call-1")
    machine = BookingStateMachine(state)

    machine.propose_slot("phone_number", "98765 43210")
    machine.confirm_slot("phone_number", "yes")
    machine.propose_slot("phone_number", "91234 56789")
    result = machine.confirm_slot("phone_number", "yes")

    assert result["status"] == "confirmed"
    assert state.correction_slot is None
    assert state.confirmed_slots["phone_number"] == "9123456789"
    assert state.slots["phone_number"] == "9123456789"


def test_state_machine_rejects_final_confirmation_with_pending_slots():
    state = CallState(call_sid="call-1")
    machine = BookingStateMachine(state)

    machine.propose_slot("name", "Rahul")
    result = machine.confirm_details("yes")

    assert result["ok"] is False
    assert result["status"] == "pending_slots_require_confirmation"
    assert state.phase == CallPhase.CONFIRM


def test_state_machine_duplicate_metadata_for_repeated_tool_call():
    state = CallState(call_sid="call-1")
    machine = BookingStateMachine(state)

    first = machine.propose_slot("name", "Rahul")
    second = machine.propose_slot("name", "Rahul")

    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["status"] == "already_pending"


def test_state_machine_writes_audit_events():
    state = CallState(call_sid="call-1")
    machine = BookingStateMachine(state)

    machine.propose_slot("name", "Rahul")
    machine.confirm_slot("name", "yes")

    event_names = [event.event for event in state.audit_events]
    assert "booking_pending" in event_names
    assert "booking_confirmed" in event_names
    assert all(event.timestamp for event in state.audit_events)
