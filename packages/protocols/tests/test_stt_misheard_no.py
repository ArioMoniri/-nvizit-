"""C-FLOW (kit 3f.2; live voice rounds on the pod): speech-to-text heard "yoo" as «Uyuyor» and "yok la" as
«Yokla». On every red flag and yes/no RED-rule input of every pack such a reply is never a yes (and never a
no either: the booth asks again; C-MED's gate forbids readings toward "no"). The API skips the model lane for
it (``booth_service.interpret``, ``stt_misheard_no``), so the inference service's own guard is not the only
one."""

from __future__ import annotations

import pytest
from site_r17_lanes import lanes
from test_k3e1_reader_false_no import RED
from test_r9_reader import term

from onvizit_protocols.understand import stt_misheard_no

MISHEARD = ("Uyuyor", "uyuyor.", "UYUYOR", "Yokla", "Yokla.", "yokla!")


@pytest.mark.parametrize("text", MISHEARD)
def test_a_misheard_no_is_never_read_on_a_red_item(text: str) -> None:
    for dept, item_id in RED:
        outcome, found = lanes(term(dept, item_id), text)
        values = [v for v, _ in found]
        assert "yes" not in values and "no" not in values, (dept, item_id, text, outcome, values)


@pytest.mark.parametrize("text", MISHEARD)
def test_the_guard_knows_the_misheard_words(text: str) -> None:
    assert stt_misheard_no(text)


@pytest.mark.parametrize(
    "text", ["çok uyuyor", "uyuyor ama uyanmıyor", "yok", "yoo", "yok la", "hayır", "evet"]
)
def test_the_guard_leaves_other_replies_alone(text: str) -> None:
    assert not stt_misheard_no(text)


@pytest.mark.parametrize("text", ["yoo", "yok la"])
def test_the_real_no_words_still_read_no(text: str) -> None:
    for dept, item_id in RED[:40]:
        assert [v for v, _ in lanes(term(dept, item_id), text)[1]] == ["no"], (dept, item_id, text)
