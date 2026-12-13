"""Sim review round 13 m5 (no database): a multi-choice "Bilmiyorum" is the item's unknown.

"bilmiyorum" to "Ağrınızı en iyi hangileri anlatıyor?" was asked three times (P3): the reader now gives
``unknown`` (``onvizit_protocols.understand``), the patient-web posts it as ``["unknown"]`` (a typed
multi-choice candidate) or ``"unknown"`` (the chip), and both are stored as the plain ``"unknown"`` where
the item allows unknown; never where it does not.
"""

from __future__ import annotations

import uuid

import pytest
from onvizit_obs import SafeError

from onvizit_api.booth_service import BoothService, render_value, value_fits

VALIDATE = BoothService._validate_answer

SPEC = {
    "item_id": "pain_qualities",
    "kind": "multi_choice",
    "options": [{"code": "kunt", "text_tr": "Künt"}, {"code": "batici", "text_tr": "Batıcı"}],
}
CLOSED = {**SPEC, "allow_unknown": False}


@pytest.mark.parametrize("value", ["unknown", ["unknown"]])
async def test_m5_a_multi_choice_unknown_is_stored_as_unknown(value: object) -> None:
    assert value_fits(SPEC, value)
    stored = await VALIDATE(object(), None, uuid.uuid4(), SPEC, value, False)  # type: ignore[arg-type]
    assert stored == "unknown"
    assert render_value(SPEC, {"language": "tr"}, "unknown") == "Bilmiyorum"


@pytest.mark.parametrize("value", ["unknown", ["unknown"]])
async def test_m5_never_where_the_item_allows_no_unknown(value: object) -> None:
    assert not value_fits(CLOSED, value)
    with pytest.raises(SafeError):
        await VALIDATE(object(), None, uuid.uuid4(), CLOSED, value, False)  # type: ignore[arg-type]
    assert render_value(CLOSED, {"language": "tr"}, "unknown") is None


async def test_m5_options_still_read() -> None:
    stored = await VALIDATE(object(), None, uuid.uuid4(), SPEC, ["kunt"], False)  # type: ignore[arg-type]
    assert stored == ["kunt"]
    assert not value_fits(SPEC, ["kunt", "unknown"])
