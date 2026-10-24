from app.voice.state import CallState


def test_call_state_keeps_existing_slots_contract():
    state = CallState(call_sid="call-1")

    assert state.slots == {"name": None, "phone_number": None, "reason": None}
    assert state.pending_slots == {"name": None, "phone_number": None, "reason": None}
    assert state.confirmed_slots == {"name": None, "phone_number": None, "reason": None}


def test_call_state_supports_pending_and_confirmed_slots():
    state = CallState(call_sid="call-1")

    state.set_pending_slot("phone_number", "9876543210")

    assert state.pending_slots["phone_number"] == "9876543210"
    assert state.confirmed_slots["phone_number"] is None
    assert state.slots["phone_number"] is None

    assert state.confirm_slot("phone_number") is True
    assert state.confirmed_slots["phone_number"] == "9876543210"
    assert state.slots["phone_number"] == "9876543210"


def test_call_state_does_not_confirm_empty_pending_slot():
    state = CallState(call_sid="call-1")

    assert state.confirm_slot("phone_number") is False
    assert state.slots["phone_number"] is None
