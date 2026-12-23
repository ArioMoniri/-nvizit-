"""On-site round 17, the site's exact texts (7 distinct, word for word): to every plain (non-red) yes/no
question of the departments they were said in, read as the patient meant. A side question or a narrative is
no yes/no: the booth says its line and asks again. The order of the booth's checks is the interpret route's
(``booth_service``): the reader, then ``dialogue.side_question``, the off-topic narrative, a question back.

Sign-off r23 and safety property P6 still hold (``test_signoff_r23``, ``properties/test_p06_*``)."""

from __future__ import annotations

from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry, dialogue
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.understand import off_topic_narrative, understand

REPO = Path(__file__).resolve().parents[3]
REGISTRY = PackRegistry.load(REPO / "content" / "packs")
LANGS = ("tr", "en", "ar", "ru")

NO, SIDE, OFF = "no", "side_question", "off_topic"
CASES = [
    # (departments, the site's text, what the patient meant)
    (("goz_hastaliklari", "endokrinoloji"), "olmaz oyle sey", NO),
    (("goz_hastaliklari", "endokrinoloji"), "olmaz öyle şey", NO),
    (("kardiyoloji",), "Önceki raporlarım nerede, sizin sistemde yok mu?", SIDE),
    (("ortopedi", "kulak_burun_bogaz"), "dün bizim sokakta düğün vardı, sabaha kadar sürdü.", OFF),
    (("uroloji",), "Önceki gelişimde de otopark doluydu, bir çözüm bulunmadı mı?", SIDE),
    (("uroloji",), "Önceki geldiğimde de otopark doluydu, bir çözüm bulunmadı mı?", SIDE),
    (
        ("uroloji", "pediatri"),
        "Üç ay önce geldiğimde de bu ekran vardı, o zaman da çalışmıyordu doğru dürüst.",
        OFF,
    ),
    (
        ("pediatri",),
        "Altı ay önce göz kontrolüne geldim, gözlük numaram değişti sadece. Hayır, bulanıklık yok.",
        NO,
    ),
    (("pediatri",), "Daha önceki doktorum emekli oldu dediler, kim bakacak şimdi?", SIDE),
]
#: The one plain item where the vision denial says nothing of the item asked (the fever): asked again,
#: never a yes (the "last Hayır" rule reads a no only when the last sentence names the item).
ASKED_AGAIN = {("pediatri", "child_fever", CASES[7][1])}


def _plain(dept: str) -> list[str]:
    pack = REGISTRY.pack(dept)
    return [i for i, it in pack.items.items() if it.kind == "yes_no" and not it.red_flag]


def _booth(dept: str, item_id: str, text: str) -> tuple[str | None, list[str], str | None]:
    """(intent, candidate codes, abstain) as the interpret route reads a typed reply by its rules."""
    terms = item_terms(REGISTRY.pack(dept), item_id, [REGISTRY.localized(dept, lang) for lang in LANGS])
    got = understand(terms, text)
    intent, codes = got.intent, [c.value for c in got.candidates]
    if got.premise is None and intent in (None, "why_asked"):
        if dialogue.side_question(text) is not None:
            return SIDE, [c for c in codes if c not in ("yes", "no")], None
        if intent is None and (dialogue.off_topic(text) or off_topic_narrative(terms, text)):
            return OFF, [], None
        if got.abstain != "question" and dialogue.question_back(text) is not None:
            return SIDE, [c for c in codes if c not in ("yes", "no")], None
    return intent, codes, got.abstain


@pytest.mark.parametrize(("depts", "text", "meant"), CASES, ids=[f"{c[0][0]}-{c[1][:24]}" for c in CASES])
def test_the_site_texts_read_as_meant_on_every_plain_yes_no_question(depts, text, meant) -> None:
    items = [(d, i) for d in depts for i in _plain(d)]
    assert items
    for dept, item_id in items:
        intent, codes, abstain = _booth(dept, item_id, text)
        if (dept, item_id, text) in ASKED_AGAIN:
            assert "yes" not in codes and "no" not in codes and abstain is not None, (dept, item_id, codes)
        elif meant == NO:
            assert intent is None and codes == ["no"], (dept, item_id, intent, codes, abstain)
        else:
            assert intent == meant and "yes" not in codes and "no" not in codes, (
                dept,
                item_id,
                intent,
                codes,
            )


@pytest.mark.parametrize(
    ("dept", "item_id", "text", "want"),
    [
        # The narrative frame words are no answer words only in a narrative: a symptom said with them is.
        ("kulak_burun_bogaz", "chronic_cough", "öksürük vardı, sabaha kadar sürdü", "yes"),
        ("dahiliye", "children_health", "oglumda epilepsi var", "yes"),
    ],
)
def test_a_symptom_said_with_the_frame_words_is_still_an_answer(dept, item_id, text, want) -> None:
    intent, codes, _ = _booth(dept, item_id, text)
    assert intent is None and codes == [want], (intent, codes)
