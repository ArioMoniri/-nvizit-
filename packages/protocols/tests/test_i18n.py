"""Pack translations: schema, completeness, staleness, localized engine output, triage invariance."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import FIXTURE_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.compiler import PackCompileError, clip_sha256, load_pack_file, normalise_clip_text
from onvizit_protocols.i18n import RED_OPENING, source_sha256


def fake_translation(spec_path: Path, lang: str) -> dict[str, Any]:
    """A complete translation that prefixes every Turkish text with ``<LANG> ``."""
    spec = load_pack_file(spec_path)
    p = f"{lang.upper()} "
    doc: dict[str, Any] = {
        "translation_version": 1,
        "pack_id": spec.pack_id,
        "language": lang,
        "source_sha256": source_sha256(spec),
        "draft": True,
        "signoff": None,
    }
    if spec.department is not None and spec.triage_texts is not None:
        doc["department_name"] = p + spec.department.name_tr
        doc["triage_texts"] = {k: p + getattr(spec.triage_texts, k) for k in ("GREEN", "YELLOW", "RED")}
    doc["sections"] = {s.id: p + s.title_tr for s in spec.sections}
    doc["groups"] = {g.id: p + g.title_tr for g in spec.groups}
    doc["modules"] = {m.id: p + m.title_tr for m in spec.modules}
    clarify = {c.item_id: c.text_tr for c in spec.clarify_templates}
    doc["items"] = {}
    for item in spec.items:
        entry: dict[str, Any] = {"label": p + item.label_tr, "text": p + item.text_tr}
        if item.help_tr:
            entry["help"] = p + item.help_tr
        if item.id in clarify:
            entry["clarify"] = p + clarify[item.id]
        if item.options:
            entry["options"] = {o.code: p + o.text_tr for o in item.options}
        if item.unit:
            entry["unit"] = p + item.unit.text_tr
        doc["items"][item.id] = entry
    doc["red_scripts"] = {s.id: f"{RED_OPENING[lang]}. {p}{s.text_tr}" for s in spec.red_scripts}
    return doc


@pytest.fixture
def packs(tmp_path: Path) -> Path:
    root = tmp_path / "packs"
    shutil.copytree(FIXTURE_PACKS, root)
    for lang in ("en", "ru"):
        (root / "i18n" / lang).mkdir(parents=True)
        for spec in root.glob("*.yaml"):
            doc = fake_translation(spec, lang)
            (root / "i18n" / lang / spec.name).write_text(yaml.safe_dump(doc, allow_unicode=True), "utf-8")
    return root


def test_complete_translations_make_a_language_available(packs: Path) -> None:
    reg = PackRegistry.load(packs)
    status = {s.code: s for s in reg.languages()}
    assert status["tr"].complete and status["tr"].reviewed
    assert status["en"].complete and not status["en"].reviewed  # drafts are never reviewed
    assert status["ru"].complete
    assert not status["ar"].complete and "ar/common_test: no translation" in status["ar"].problems
    assert not reg.language_status("de").complete


def test_stale_translation_fails_validation(packs: Path) -> None:
    raw = (packs / "common_test.yaml").read_text(encoding="utf-8")
    (packs / "common_test.yaml").write_text(raw.replace("Cinsiyetiniz nedir?", "Cinsiyetiniz?"), "utf-8")
    reg = PackRegistry.load(packs)
    status = reg.language_status("en")
    assert not status.complete
    assert any("stale" in p for p in status.problems)
    with pytest.raises(KeyError):
        reg.localized("test_kardiyo", "en")


def test_missing_item_option_and_extra_keys_are_reported(packs: Path) -> None:
    path = packs / "i18n" / "en" / "test_kardiyo.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    del doc["items"]["palpitations"]
    del doc["items"]["cp_radiation"]["options"]["kol"]
    doc["items"]["cp_rest_20"].pop("help")
    doc["sections"]["ghost"] = "Ghost"
    path.write_text(yaml.safe_dump(doc, allow_unicode=True), "utf-8")
    problems = PackRegistry.load(packs).language_status("en").problems
    assert "en/test_kardiyo items: missing 'palpitations'" in problems
    assert "en/test_kardiyo item 'cp_radiation' options: missing 'kol'" in problems
    assert "en/test_kardiyo item 'cp_rest_20': help missing" in problems
    assert "en/test_kardiyo sections: unknown 'ghost'" in problems


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"signoff": {"by": "dr", "role": "x", "at": "2027-01-01"}}, "draft"),
        ({"draft": False}, "draft"),
        ({"source_sha256": "nope"}, "source_sha256"),
        ({"language": "de"}, "language"),
        ({"surprise": 1}, "surprise"),
    ],
)
def test_malformed_translation_stops_loading(packs: Path, change: dict[str, Any], message: str) -> None:
    path = packs / "i18n" / "en" / "common_test.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc.update(change)
    path.write_text(yaml.safe_dump(doc, allow_unicode=True), "utf-8")
    with pytest.raises(PackCompileError, match=message):
        PackRegistry.load(packs)


def test_signed_translation_is_reviewed(packs: Path) -> None:
    for spec in ("common_test", "test_kardiyo"):
        path = packs / "i18n" / "ru" / f"{spec}.yaml"
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        doc.update(draft=False, signoff={"by": "dr-ru", "role": "clinician", "at": "2027-01-15"})
        path.write_text(yaml.safe_dump(doc, allow_unicode=True), "utf-8")
    assert PackRegistry.load(packs).language_status("ru").reviewed


def test_file_name_must_match_pack_id(packs: Path) -> None:
    shutil.move(packs / "i18n" / "en" / "common_test.yaml", packs / "i18n" / "en" / "other.yaml")
    with pytest.raises(PackCompileError, match="must match the path"):
        PackRegistry.load(packs)


# ------------------------------------------------------------------ engine output


def _log(language: str) -> Log:
    log = Log().start()
    log.events[0]["language"] = language
    return log


def test_question_red_and_summary_are_in_the_session_language(packs: Path) -> None:
    reg = PackRegistry.load(packs)
    engine = SessionEngine(reg)
    log = _log("en").answer("chest_pain_present", "yes")
    s = engine.replay(log.events)
    assert s.language == "en"
    q = s.question
    assert q is not None and q["language"] == "en" and q["text_tr"].startswith("EN ")
    text = reg.pack("test_kardiyo").items[q["item_id"]].text_tr
    assert q["text_tr"] == f"EN {text}"
    assert q["clip_sha256"] == clip_sha256(normalise_clip_text(q["text_tr"], "en"), "en")
    assert q["clip_sha256"] != clip_sha256(normalise_clip_text(q["text_tr"]))  # language is in the key
    assert all(o["text_tr"].startswith("EN ") for o in q["options"])
    log.answer("cp_rest_20", "yes")
    s = engine.replay(log.events)
    assert s.red is not None
    assert s.red["text_tr"].startswith(RED_OPENING["en"])
    assert s.red["staff_text_tr"] == reg.pack("test_kardiyo").red_scripts["s_red_cardiac"]
    summary = engine.patient_summary(s)
    record = engine.patient_summary(s, language="tr")
    assert summary["triage"]["patient_text_tr"].startswith("EN ")
    # The brief (story.py): yes answers read together in the session language, the red flag first (owner
    # report 2026-12: the patient's brief history).
    assert summary["readback_text_tr"].startswith("You mentioned: EN Dinlenirken 20 dakikadan uzun ağrı and ")
    assert "EN Göğüs ağrısı" in summary["readback_text_tr"]
    assert record["readback_text_tr"].startswith("Dinlenirken 20 dakikadan uzun ağrı ve göğüs ağrısı")
    assert record["readback_text_tr"].endswith(" olduğunu belirttiniz.")
    assert [i["status"] for sec in summary["sections"] for i in sec["items"]] == [
        i["status"] for sec in record["sections"] for i in sec["items"]
    ]


def test_unavailable_language_falls_back_to_turkish_text(packs: Path) -> None:
    engine = SessionEngine(PackRegistry.load(packs))
    s = engine.replay(_log("ar").events)
    assert s.question is not None and s.question["language"] == "tr"


def _answers() -> list[tuple[str, Any]]:
    return [
        ("chest_pain_present", "yes"),
        ("cp_rest_20", "no"),
        ("severity", 8),
        ("sex", "kadin"),
        ("pregnancy", "unknown"),
        ("palpitations", "yes"),
        ("cp_duration_days", 40),
    ]


@pytest.mark.parametrize("language", ["en", "ru"])
def test_triage_is_identical_in_every_language(packs: Path, language: str) -> None:
    engine = SessionEngine(PackRegistry.load(packs))
    logs = {lang: _log(lang) for lang in ("tr", language)}
    for item_id, value in _answers():
        for log in logs.values():
            log.answer(item_id, value)
        tr, other = (engine.replay(log.events) for log in logs.values())
        assert tr.triage == other.triage
        assert tr.screen == other.screen and tr.eligible == other.eligible
        assert tr.progress == other.progress and tr.answers == other.answers


@pytest.mark.parametrize("language", ["en", "ru"])
def test_a_question_in_another_language_names_the_turkish_line_video(packs: Path, language: str) -> None:
    """Decision A (#481): an en/ar/ru line with no lip-sync video of its own plays the Turkish line's
    video. The question carries that line's key: the clip key the same question has in a Turkish
    session, step by step."""
    engine = SessionEngine(PackRegistry.load(packs))
    other, tr = _log(language), _log("tr")
    for item, value in _answers():
        a, b = engine.replay(other.events), engine.replay(tr.events)
        if a.question is None:
            break
        assert b.question is not None and a.question["item_id"] == b.question["item_id"]
        assert a.question["language"] == language
        assert a.question["video_key_tr"] == b.question["clip_sha256"] != a.question["clip_sha256"]
        assert b.question["video_key_tr"] is None  # in Turkish the clip key is the video's key
        other.answer(item, value)
        tr.answer(item, value)


def test_the_turkish_line_video_key_is_null_where_the_text_fell_back_to_turkish(packs: Path) -> None:
    engine = SessionEngine(PackRegistry.load(packs))
    q = engine.replay(_log("ar").events).question
    assert q is not None and q["language"] == "tr" and q["video_key_tr"] is None
