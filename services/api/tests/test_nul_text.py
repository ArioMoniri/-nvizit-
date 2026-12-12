"""A request carrying a NUL character is malformed (422), never a 500 from Postgres."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from onvizit_api.schemas import StartSession


def test_nul_in_booked_department_is_rejected() -> None:
    with pytest.raises(ValidationError):
        StartSession(first_name="A", last_name="B", protocol_no="1", booked_department="kar\x00diyo")


def test_plain_text_is_accepted() -> None:
    s = StartSession(first_name="A", last_name="B", protocol_no="1", booked_department="kardiyoloji")
    assert s.booked_department == "kardiyoloji"
