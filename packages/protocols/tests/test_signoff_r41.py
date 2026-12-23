"""Pack revision 41 (owner decision 214, clinician role, 2026-12-23; reviewed by the Medical Directorate,
decision 205; #445): the children questions on one screen. The gate ``children_any`` carries the page of the
two counts; the items, ids, rules and records are unchanged."""

from __future__ import annotations

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.frontier import red_rule_inputs

PAGE = ("children_daughters", "children_sons")


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _log(language: str) -> Log:
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language=language)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kadin_dogum")
    return log


@pytest.mark.parametrize(
    ("language", "text", "labels"),
    [
        ("tr", "Kaç kız, kaç erkek?", ["Kız", "Erkek"]),
        ("en", "How many daughters, how many sons?", ["Daughters", "Sons"]),
        ("ar", "كم ابنةً وكم ابنًا؟", ["بنات", "أبناء"]),
        ("ru", "Сколько дочерей и сколько сыновей?", ["Дочери", "Сыновья"]),
    ],
)
def test_the_gate_carries_the_counts_page(
    repo: PackRegistry, language: str, text: str, labels: list[str]
) -> None:
    q = SessionEngine(repo).question_for(_log(language).events, "children_any")
    page = q["page"]
    assert page["id"] == "p_children" and page["text_tr"] == text
    assert [i["item_id"] for i in page["items"]] == list(PAGE)
    assert [i["label_tr"] for i in page["items"]] == labels


def test_the_items_rules_and_tiers_are_unchanged(repo: PackRegistry) -> None:
    pack = repo.pack("kadin_dogum")
    reads = red_rule_inputs(pack) | {
        i for r in pack.yellow_rules for i in str(r.when).split("'") if i in pack.items
    }
    for item_id in ("children_any", *PAGE):
        item = pack.items[item_id]
        assert item.tier == "T1" and not item.doctor_completes and not item.red_flag, item_id
        assert item_id not in reads, item_id
    assert pack.items["children_any"].kind == "yes_no"
    assert all(pack.items[i].kind == "number" for i in PAGE)


def test_no_page_on_a_question_that_is_not_a_gate(repo: PackRegistry) -> None:
    q = SessionEngine(repo).question_for(_log("tr").events, "children_daughters")
    assert "page" not in q


@pytest.mark.parametrize("text", ["bir kızım vardı, vefat etti", "bir cocugum vardi vefat etti"])
def test_a_child_who_died_keeps_todays_reading_on_the_page_gate(text: str) -> None:
    """The page changes no reading: a child who died is no "yes" to the gate (``_DIED``, past event)."""
    from test_r9_reader import term

    from onvizit_protocols.understand import understand

    got = understand(term("kadin_dogum", "children_any"), text)
    assert got.candidates == () and got.abstain == "past_event", text


@pytest.mark.parametrize(
    ("language", "line"),
    [
        ("tr", "Kaç kız, kaç erkek?"),
        ("en", "How many daughters, how many sons?"),
        ("ar", "كم ابنةً وكم ابنًا؟"),
        ("ru", "Сколько дочерей и сколько сыновей?"),
    ],
)
def test_one_neutral_line_serves_a_relatives_session_too(
    repo: PackRegistry, language: str, line: str
) -> None:
    """The relative's-session option (``proxy`` on a page translation) is off: one wording for both."""
    log = _log(language)
    assert SessionEngine(repo).question_for(log.events, "children_any")["page"]["text_tr"] == line
    log.add("narrative_submitted", text_ref="narr-1", source="typed", informant="proxy")
    assert SessionEngine(repo).question_for(log.events, "children_any")["page"]["text_tr"] == line


def test_revision_41_is_recorded_as_signed(repo: PackRegistry) -> None:
    import yaml

    text = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    assert "**Signed (revision 41).**" in text
    para = next(p for p in text.split("## Status", 1)[1].split("\n\n") if p.startswith("Revision 41 "))
    assert "owner decision 214" in para and "Kaç kız, kaç erkek?" in para and "كم ابنةً وكم ابنًا؟" in para
    row = next(line for line in text.splitlines() if line.startswith("| 41 |"))
    assert row.endswith(
        "| The clinician (role only), 2026-12-23, decision 214; signed by the clinical owner |"
    )
    assert yaml.safe_load((REPO_PACKS / "common.yaml").read_text(encoding="utf-8"))["version"] == "0.1.19"
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    for d in repo.departments():
        assert f"| `{d.code}` | `{repo.pack_hash(d.code)}` |" in table, d.code
    for lang in ("ar", "ru"):
        raw = (REPO_PACKS / "i18n" / lang / "common.yaml").read_text(encoding="utf-8")
        assert yaml.safe_load(raw)["pages"]["p_children"].get("proxy") is None, lang  # off (decision 214)
