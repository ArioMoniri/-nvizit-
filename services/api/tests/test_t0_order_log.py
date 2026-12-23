"""Site finding 2026-12-22 (item 4): a T0 red-flag question logs the order the told complaint gave the T0
red flags, with each flag's reason and score (``t0_order``): item ids and numbers only, never the patient's
words."""

from __future__ import annotations

import logging

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_r29_flow import _story

make_app = redflag.make_app

STROKE = "Bu sabah birden konuşmam bozuldu, sağ kolum güçsüzleşti, yüzümün sağ tarafı kaydı"


async def test_a_t0_red_flag_question_logs_its_order_reasons(make_app, staff_headers, inference, caplog):
    caplog.set_level(logging.INFO, logger="onvizit.booth")
    async with client_for(make_app(decision_model=True)) as client:
        _, state = await _story(client, staff_headers, "noroloji", [STROKE])
        assert state["screen"] == "question"
        assert state["question"]["item_id"] in {"sudden_speech_difficulty", "sudden_one_side_weakness"}
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("t0_order ")]
    assert lines, [r.getMessage() for r in caplog.records]
    line = lines[-1]
    assert "sudden_speech_difficulty:" in line and "sudden_one_side_weakness:" in line, line
    assert ":told:" in line or ":named:" in line, line
    assert "konus" not in line.lower() and "kolum" not in line.lower(), line  # never the patient's words
