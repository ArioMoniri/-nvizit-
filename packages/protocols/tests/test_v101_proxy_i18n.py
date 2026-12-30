"""C-FLOW v1.0.1 relative's wording in en/ar/ru: C-MED ruling (i), 2026-12-29 (addendum 7).

* No unsigned medical text is ever shown and no language drops out: the AI drafts of the relative's lines
  live in ``content/packs/i18n_drafts/proxy.yaml``, never in a live translation file; each
  translation file is its signed content, ``draft: false``.
* The completeness check accepts a missing relative's line (``proxy`` / ``told_proxy``) only for the
  (language, pack, item, key) entries listed there; a missing patient-wording line, or a relative's line not
  listed, still fails.
* In an en/ar/ru relative's visit every relative's line with no signed translation falls back to v1.0.0:
  the signed patient wording of that language (questions and told checks). The handover screen is signed in
  Turkish only, so in en/ar/ru the patient-only items go as in v1.0.0 and the staff read the Turkish
  unasked line for each.
* Known issue (C-MED lists it, no fix here): the harm-word tables are Turkish; en/ar/ru words get no RED
  from them.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, handover, harm_words
from onvizit_protocols.engine import _Acc
from onvizit_protocols.i18n import (
    PENDING_PROXY_KEYS,
    load_pending_proxy,
    load_translation,
    translation_problems,
)

ROOT = Path(__file__).resolve().parents[3]
PACKS = ROOT / "content" / "packs"
I18N = PACKS / "i18n"
REG = PackRegistry.load(PACKS)
ENGINE = SessionEngine(REG)
PENDING = load_pending_proxy(ROOT / "content" / "packs" / "i18n_drafts" / "proxy.yaml")
LANGS = ("en", "ar", "ru")
TURKISH_KEY = {"proxy": "text_proxy_tr", "told_proxy": "text_told_proxy_tr"}


def _spec(pack_id: str) -> Any:
    return REG._specs[pack_id]


def test_the_pending_file_holds_only_relatives_lines_and_none_is_live() -> None:
    assert PENDING, "the drafts are kept, unwired"
    assert {k for *_, k in PENDING} <= set(PENDING_PROXY_KEYS)
    assert {lang for lang, *_ in PENDING} == set(LANGS)
    for lang, pack_id, item_id, key in PENDING:
        tr = load_translation(I18N / lang / f"{pack_id}.yaml")
        assert getattr(tr.items[item_id], key) is None, (lang, pack_id, item_id, key)  # never live
        item = next(i for i in _spec(pack_id).items if i.id == item_id)
        assert getattr(item, TURKISH_KEY[key]) is not None  # the signed Turkish line exists


@pytest.mark.parametrize("lang", LANGS)
def test_every_translation_file_is_signed_and_the_language_is_complete(lang: str) -> None:
    for path in sorted((I18N / lang).glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert raw["draft"] is False and raw["signoff"], path
        assert "NOT YET SIGNED" not in path.read_text(encoding="utf-8"), path
    status = REG.language_status(lang)
    assert status.complete and status.reviewed, status.problems[:5]


@pytest.mark.parametrize("lang", LANGS)
def test_completeness_accepts_a_missing_relatives_line_only_by_key(lang: str) -> None:
    common = load_translation(I18N / lang / "common.yaml")
    spec = _spec("common")
    assert translation_problems(spec, common, PENDING) == []
    # Without the pending list the same file is incomplete: the exemption is the listed keys only.
    assert any(": proxy missing" in p for p in translation_problems(spec, common))
    # A missing patient-wording line still fails (the told check of severe_bleeding).
    items = dict(common.items)
    items["severe_bleeding"] = items["severe_bleeding"].model_copy(update={"told": None})
    problems = translation_problems(spec, common.model_copy(update={"items": items}), PENDING)
    assert problems == [f"{lang}/common item 'severe_bleeding': told missing"]
    # A missing relative's line that was signed in v1.0.0 (not pending) still fails.
    items = dict(common.items)
    items["age_years"] = items["age_years"].model_copy(update={"proxy": None})
    problems = translation_problems(spec, common.model_copy(update={"items": items}), PENDING)
    assert problems == [f"{lang}/common item 'age_years': proxy missing"]


def test_a_pending_relatives_line_counts_only_in_the_packs_it_is_listed_under() -> None:
    """C-MED ruling c (2026-12-30): ``translation_pending`` is keyed by pack as strictly as the completeness
    check. A department skips a pending line only when it is listed under a pack the department is built
    from (``source_pack_ids``)."""
    seen = 0
    for code, pack in REG._packs.items():
        for lang, pack_id, item_id, field in PENDING:
            if pack_id in pack.source_pack_ids:
                assert REG.translation_pending(code, lang, f"item:{item_id}:{field}")
                seen += 1
    assert seen
    # The same line listed under another pack does not count here.
    lang, pack_id, item_id, field = sorted(e for e in PENDING if e[1] == "common")[0]
    dept = next(c for c, p in REG._packs.items() if "common" in p.source_pack_ids)
    foreign = next(p for p in REG._specs if p not in REG._packs[dept].source_pack_ids)
    moved = copy.copy(REG)
    moved._pending_proxy = frozenset({(lang, foreign, item_id, field)})
    assert not moved.translation_pending(dept, lang, f"item:{item_id}:{field}")
    moved._pending_proxy = frozenset({(lang, pack_id, item_id, field)})
    assert moved.translation_pending(dept, lang, f"item:{item_id}:{field}")
    # Only a relative's line, and never Turkish.
    assert not moved.translation_pending(dept, lang, f"item:{item_id}:text")
    assert not moved.translation_pending(dept, "tr", f"item:{item_id}:{field}")


def _safe(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][-1]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") or 1
    return "yok"


def _walk(dept: str, lang: str, flow: int = 2) -> tuple[Log, list[tuple[str, dict[str, Any]]]]:
    log = Log()
    log.add("session_started", department_booked=dept, language=lang, flow=flow)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", informant="proxy")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    seen: list[tuple[str, dict[str, Any]]] = []
    for _ in range(120):
        state = ENGINE.replay(log.events)
        seen.append((state.screen, state.question or {}))
        if state.screen != "question":
            break
        log.answer(state.question["item_id"], _safe(state.question))
    return log, seen


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("dept", ["genel", "dahiliye", "psikiyatri"])
def test_a_relatives_visit_in_en_ar_ru_shows_only_signed_text(dept: str, lang: str) -> None:
    """Each question: the language's signed relative's wording where it is signed, else its signed patient
    wording (v1.0.0); never a pending draft, never Turkish. No handover screen; the patient-only items asked
    as in v1.0.0, and the staff read the Turkish unasked line for each."""
    loc = REG.localized(dept, lang)
    drafts = {
        v
        for lng, packs in yaml.safe_load(
            (ROOT / "content" / "packs" / "i18n_drafts" / "proxy.yaml").read_text(encoding="utf-8")
        )["languages"].items()
        if lng == lang
        for items in packs.values()
        for keys in items.values()
        for v in keys.values()
    }
    log, seen = _walk(dept, lang)
    assert "handover" not in [s for s, _ in seen]
    asked = [q for s, q in seen if s == "question"]
    assert asked
    for q in asked:
        item_id = q["item_id"]
        assert q["text_tr"] not in drafts, (item_id, q["text_tr"])
        proxy = loc.clips.get(f"item:{item_id}:proxy")
        if proxy is not None:
            assert q["text_tr"] == proxy.text, item_id
        else:
            signed = {c.text for k, c in loc.clips.items() if k.startswith(f"item:{item_id}:")}
            assert q["text_tr"] in signed, item_id
    state = ENGINE.replay(log.events)
    private = handover.PATIENT_ONLY_ITEMS & {q["item_id"] for q in asked}
    if private:
        assert set(state.handover["unasked"]) == private
        pack = REG.pack(dept)
        lines = handover.unasked_lines(pack, state.handover["unasked"])
        assert all("Yakını yanıtladığı için" in x["text_tr"] for x in lines)


@pytest.mark.parametrize("lang", LANGS)
def test_a_relatives_told_check_falls_back_to_the_signed_patient_check(lang: str) -> None:
    """``told_proxy`` with no signed translation: the signed patient ``told`` line of that language."""
    loc = REG.localized("noroloji", lang)
    item = REG.pack("noroloji").items["saddle_anaesthesia"]
    text = SessionEngine._told_wording(item, {"value": "yes"}, loc, _Acc(proxy=True, language=lang))
    if f"item:{item.id}:told_proxy" in loc.clips:
        assert text == loc.clips[f"item:{item.id}:told_proxy"].text
    else:
        assert (lang, "noroloji", item.id, "told_proxy") in PENDING or item.text_told_proxy_tr is None
        assert text == loc.clips[f"item:{item.id}:told"].text


def test_known_issue_the_harm_word_tables_are_turkish_only() -> None:
    """C-MED known issue (addendum 7, no fix here): the relative's and the patient's harm-word tables are
    Turkish cue lists, so words typed in en/ar/ru get no RED from them (the RED of the questions themselves
    does not depend on the language)."""
    tables = harm_words.load_tables(harm_words.tables_dir(ROOT / "content"))
    items = set(REG.pack("genel").items)
    for text in (
        "I want to kill myself.",
        "He wants to kill himself.",
        "أريد أن أقتل نفسي",
        "Я хочу убить себя.",
    ):
        for table in tables.values():
            assert harm_words.match(table, text, items, table.informant) == [], text
