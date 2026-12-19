"""Simulation round 24, the flow (pure parts). F2: a "yes" to the told-list check that names the told
medicines (P2: "evet coumadin iciyorum her aksam") confirms the list; any other word leaves the list to its
own check (``told_list_restated``)."""

from __future__ import annotations

import pytest

from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.told_list_reply import told_list_restated

LEX = load_lexicons()


@pytest.mark.parametrize(
    ("reply", "added"),
    [
        ("evet coumadin iciyorum her aksam", []),  # P2, live
        ("evet coumadin", []),
        ("evet, coumadin kullaniyorum", []),
        ("he dedim ya coumadin, baska bisey yok", []),
        ("evet coumadin 5 mg gunde bir", []),
        ("evet coumadin bi de lasix", ["Lasix"]),
    ],
)
def test_f2_a_yes_naming_the_told_medicines_confirms_the_list(reply, added):
    assert told_list_restated(reply, ["Coumadin"], LEX) == added


@pytest.mark.parametrize(
    "reply",
    [
        "coumadin iciyorum her aksam",  # no yes
        "evet coumadin degil lasix",  # the told name denied
        "evet coumadin kullaniyordum ama biraktim",  # stopped
        "evet coumadin iciyorum her aksam ama bazen unutuyorum",
        "evet lasix iciyorum",  # no told name
        "evet coumadin bi de mavi bi hap",  # a medicine the lexicon does not name
        "evet annem coumadin kullaniyor",  # a relative's
        "evet coumadin mi?",
        "evet",  # a bare yes is the tap's case, read by the caller
        "",
    ],
)
def test_f2_any_other_reply_leaves_the_list_to_its_own_check(reply):
    assert told_list_restated(reply, ["Coumadin"], LEX) is None


def test_f2_no_told_list_or_lexicon_is_never_a_confirmation():
    assert told_list_restated("evet coumadin", [], LEX) is None
    assert told_list_restated("evet coumadin", ["Coumadin"], None) is None
