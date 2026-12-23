"""Pack revision 40 (owner decision 212, clinician role, 2026-12-23; reviewed by the Medical Directorate,
decision 205): pediatri ``child_green_vomit`` asks the past and the present, so a green vomit this morning
still counts. Its RED rule, unknown rule, precedence row and told cue are unchanged."""

from __future__ import annotations

import pytest
import yaml
from conftest import REPO_PACKS
from test_r9_reader import term

from onvizit_protocols import PackRegistry
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
ITEM = "child_green_vomit"
TEXT = "Çocuğunuz yeşil renkli kustu mu ya da kusuyor mu?"
TOLD = "Çocuğunuzun yeşil renkli kustuğunu söylediniz. Doğru anladım mı?"
CHILD = "Yeşil renkli kustun mu ya da kusuyor musun?"
LINES = {
    "en": "Has your child vomited green, or are they vomiting green?",
    "ar": "هل تقيأ طفلكم شيئًا أخضر اللون، سابقًا أو الآن؟",
    "ru": "Была ли у ребёнка рвота зелёного цвета — раньше или сейчас?",
}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def test_the_question_asks_the_past_and_the_present(repo: PackRegistry) -> None:
    item = repo.pack("pediatri").items[ITEM]
    assert (item.text_tr, item.text_told_tr, item.text_told_proxy_tr) == (TEXT, TOLD, None)
    assert (item.kind, item.tier, item.red_flag, item.module) == ("yes_no", "T0", True, None)
    assert yaml.safe_load((REPO_PACKS / "pediatri.yaml").read_text(encoding="utf-8"))["version"] == "0.1.5"
    for lang, line in LINES.items():
        loc = repo.localized("pediatri", lang)
        assert loc.clips[f"item:{ITEM}:text"].text == line, lang
    assert all(ord(c) < 0x0250 or "\u0400" <= c <= "\u04ff" or not c.isalpha() for c in LINES["ru"])
    assert repo.answerer_wordings.child[ITEM] == CHILD


def test_the_red_rule_and_the_unknown_rule_are_unchanged(repo: PackRegistry) -> None:
    pack = repo.pack("pediatri")
    assert evaluate(pack, {ITEM: "yes", "severity": 3}).red_rule == "r_child_green_vomit"
    unknown = evaluate(pack, {ITEM: "unknown", "severity": 3})
    assert unknown.level == "YELLOW" and "y_child_r33_red_flag_unknown" in unknown.rules_fired
    assert evaluate(pack, {ITEM: "no", "severity": 3}).level == "GREEN"
    raw = yaml.safe_load((REPO_PACKS / "pediatri.yaml").read_text(encoding="utf-8"))
    assert {"before": ITEM, "after": "severe_bleeding", "unless_told": ["severe_bleeding"]} in raw[
        "precedence"
    ]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("sabah yeşil kustu ama şimdi kusmuyor", "yes"),
        ("evet yeşil kustu", "yes"),
        ("hayır", "no"),
    ],
)
def test_a_green_vomit_earlier_today_reads_yes(text: str, want: str) -> None:
    assert [c.value for c in understand(term("pediatri", ITEM), text).candidates] == [want]


def test_revision_40_is_recorded_as_signed(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(f"**Signed (revision {n}).**" in text for n in (40, 41))  # 41: decision 214
    para = next(p for p in text.split("## Status", 1)[1].split("\n\n") if p.startswith("Revision 40 "))
    assert "owner decision 212" in para and TEXT in para and CHILD in para
    row = next(line for line in text.splitlines() if line.startswith("| 40 |"))
    assert row.endswith(
        "| The clinician (role only), 2026-12-23, decision 212; signed by the clinical owner |"
    )
    assert f"| `pediatri` | `{repo.pack_hash('pediatri')}` |" in text
