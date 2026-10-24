import pytest

from app.voice.validators import (
    ConfirmationResult,
    ValidationStatus,
    detect_confirmation,
    format_phone_number,
    normalize_phone_number,
    validate_name,
    validate_phone_number,
    validate_reason,
)


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        ("98765 43210", "9876543210"),
        ("+91 98765 43210", "919876543210"),
        ("൯൮൭൬൫൪൩൨൧൦", "9876543210"),
        ("nine eight seven six five four three two one zero", "9876543210"),
        ("ഒമ്പത് എട്ട് ഏഴ് ആറ് അഞ്ച് നാല് മൂന്ന് രണ്ട് ഒന്ന് പൂജ്യം", "9876543210"),
    ],
)
def test_normalize_phone_number_extracts_only_supplied_digits(raw_text, expected):
    assert normalize_phone_number(raw_text) == expected


def test_validate_phone_number_accepts_indian_mobile_number():
    result = validate_phone_number("+91 98765 43210")

    assert result.status == ValidationStatus.VALID
    assert result.value == "9876543210"


@pytest.mark.parametrize(
    ("raw_text", "status"),
    [
        ("98765", ValidationStatus.MISSING),
        ("9876543210123", ValidationStatus.AMBIGUOUS),
        ("1234567890", ValidationStatus.INVALID),
        ("call me later", ValidationStatus.MISSING),
    ],
)
def test_validate_phone_number_rejects_bad_numbers(raw_text, status):
    assert validate_phone_number(raw_text).status == status


def test_format_phone_number_formats_valid_length_values():
    assert format_phone_number("9876543210") == "98765 43210"
    assert format_phone_number("+91 9876543210") == "+91 98765 43210"


@pytest.mark.parametrize("raw_text", ["Rahul", "രാഹുൽ", "Anu Nair"])
def test_validate_name_accepts_names(raw_text):
    assert validate_name(raw_text).status == ValidationStatus.VALID


@pytest.mark.parametrize("raw_text", ["", "A", "Rahul 123"])
def test_validate_name_rejects_invalid_names(raw_text):
    assert validate_name(raw_text).status != ValidationStatus.VALID


def test_validate_reason_requires_meaningful_text():
    assert validate_reason("test drive").status == ValidationStatus.VALID
    assert validate_reason("").status == ValidationStatus.MISSING
    assert validate_reason("ok").status == ValidationStatus.INVALID


@pytest.mark.parametrize("raw_text", ["yes", "correct", "ശരി", "അതെ", "okay that is correct"])
def test_detect_confirmation_yes(raw_text):
    assert detect_confirmation(raw_text) == ConfirmationResult.YES


@pytest.mark.parametrize("raw_text", ["no", "wrong", "അല്ല", "ഇല്ല", "no that is wrong"])
def test_detect_confirmation_no(raw_text):
    assert detect_confirmation(raw_text) == ConfirmationResult.NO


@pytest.mark.parametrize("raw_text", ["", "maybe", "yes no", "അറിയില്ല"])
def test_detect_confirmation_unclear(raw_text):
    assert detect_confirmation(raw_text) == ConfirmationResult.UNCLEAR
