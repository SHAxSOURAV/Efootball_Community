import pytest
from pydantic import ValidationError

from src.app.module.user.user_validation import (
    UpdateProfileBody,
    validate_formation_value,
)


def test_formation_valid_examples() -> None:
    assert validate_formation_value("4-3-3") == "4-3-3"
    assert validate_formation_value("3-3-2-2") == "3-3-2-2"
    assert validate_formation_value("4-2-3-1") == "4-2-3-1"
    assert validate_formation_value("5-5") == "5-5"


@pytest.mark.parametrize(
    "bad_formation",
    [
        "10",          # single 2-digit number / < 2 digits
        "4-4-3",       # sum = 11 != 10
        "1-2-3-2-2",   # 5 digits (> max 4)
        "4-0-6",       # zero not allowed
        "4-10-0",      # two-digit number not allowed
        "433",         # missing hyphen
    ],
)
def test_formation_invalid_examples(bad_formation: str) -> None:
    with pytest.raises(ValueError):
        validate_formation_value(bad_formation)


def test_update_profile_rejects_email_change() -> None:
    with pytest.raises(ValidationError):
        UpdateProfileBody.model_validate({"email": "new@example.com"})


def test_update_profile_rejects_underage_dob() -> None:
    with pytest.raises(ValidationError):
        UpdateProfileBody.model_validate({"dateOfBirth": "2022-01-01"})


def test_update_profile_accepts_valid_payload() -> None:
    body = UpdateProfileBody.model_validate(
        {
            "name": "Sadim Hasan",
            "phoneNumber": "+8801712345678",
            "gender": "MALE",
            "dateOfBirth": "2001-05-14",
            "playStyle": "QUICK_COUNTER",
            "favoritePlayer": "Lionel Messi",
            "favoriteFormation": "3-3-2-2",
        }
    )
    assert body.favoriteFormation == "3-3-2-2"
    assert body.playStyle == "QUICK_COUNTER"


def test_update_profile_name_max_24_chars() -> None:
    ok = UpdateProfileBody.model_validate({"name": "A" * 24})
    assert ok.name == "A" * 24

    with pytest.raises(ValidationError):
        UpdateProfileBody.model_validate({"name": "A" * 25})
