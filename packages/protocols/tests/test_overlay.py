"""Approved wording overlays (owner decision 72): wording only, through one seam."""

from __future__ import annotations

from conftest import FIXTURE_PACKS, REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.overlay import (
    Overlay,
    apply_overlays,
    editable_keys,
    parse_key,
    text_problem,
    text_sha256,
)

DEPT = "test_kardiyo"


def _registry() -> PackRegistry:
    return PackRegistry.load(FIXTURE_PACKS)


def _first_question(registry: PackRegistry) -> dict:
    question = SessionEngine(registry).replay(Log().start(DEPT).events).question
    assert question is not None
    return question


def _overlay(registry: PackRegistry, key: str, text: str, department: str = DEPT, language: str = "tr"):
    signed = registry.signed_localized(DEPT, language).clips[key].text
    return Overlay(department, language, key, text_sha256(signed), text)


def test_keys_an_overlay_may_touch() -> None:
    assert parse_key("item:onset:text").field == "text"
    assert parse_key("item:onset:option:today") == parse_key("item:onset:option:today")
    assert parse_key("item:onset:option:today").part == "today"
    assert parse_key("item:onset:variant:1").part == "1"
    assert parse_key("clarify:onset").field == "clarify"
    for refused in ("red:script_a", "item:onset:label", "item:onset", "item:ONSET:text", "triage:RED", ""):
        assert parse_key(refused) is None


def test_no_red_script_and_no_derived_item_is_editable() -> None:
    registry = PackRegistry.load(REPO_PACKS)
    for dept in registry.departments():
        pack = registry.pack(dept.code)
        keys = editable_keys(pack)
        assert keys and all(not k.startswith("red:") for k in keys)
        assert all(not pack.is_derived(parse_key(k).item_id) for k in keys)
        assert set(keys) <= set(pack.clips)


def test_text_form_rules() -> None:
    assert text_problem("Şikâyetiniz ne zaman başladı?") is None
    assert text_problem("") == "empty" and text_problem("   ") == "empty"
    assert text_problem("a" * 601) == "too_long"
    assert text_problem("Ağrı var mı? Ateş var mı?") == "several_questions"
    for bad in ("<b>Ağrı</b>", "Merhaba {ad}", "iki\nsatır", " başta boşluk"):
        assert text_problem(bad) == "bad_characters"


def test_an_approved_overlay_reaches_the_question_and_its_clip_key() -> None:
    registry = _registry()
    before = _first_question(registry)
    key = f"item:{before['item_id']}:text"
    new_text = "Bu şikâyetiniz ilk olarak ne zaman başladı?"
    registry.set_overlays([_overlay(registry, key, new_text)])
    after = _first_question(registry)
    assert after["item_id"] == before["item_id"]
    assert after["text_tr"] == new_text
    assert after["clip_sha256"] == clip_sha256(normalise_clip_text(new_text))
    assert after["clip_sha256"] != before["clip_sha256"]
    assert {k: v for k, v in after.items() if k not in ("text_tr", "clip_sha256")} == {
        k: v for k, v in before.items() if k not in ("text_tr", "clip_sha256")
    }


def test_rollback_is_removing_the_overlay() -> None:
    registry = _registry()
    before = _first_question(registry)
    registry.set_overlays([_overlay(registry, f"item:{before['item_id']}:text", "Yeni soru metni?")])
    assert _first_question(registry) != before
    registry.set_overlays([])
    assert _first_question(registry) == before


def test_the_compiled_pack_and_its_hash_never_change() -> None:
    registry = _registry()
    pack, digest = registry.pack(DEPT), registry.pack_hash(DEPT)
    registry.set_overlays([_overlay(registry, key, "Başka bir metin") for key in editable_keys(pack)])
    assert registry.pack(DEPT) is pack and registry.pack_hash(DEPT) == digest
    loc = registry.localized(DEPT, "tr")
    assert all(loc.clips[key].text == "Başka bir metin" for key in editable_keys(pack))
    signed = registry.signed_localized(DEPT, "tr")
    assert signed is not loc
    assert {k: c.text for k, c in signed.clips.items()} == {k: c.text_tr for k, c in pack.clips.items()}


def test_option_overlay_changes_the_text_never_the_code() -> None:
    registry = _registry()
    pack = registry.pack(DEPT)
    key = next(k for k in editable_keys(pack) if parse_key(k).field == "option")
    parsed = parse_key(key)
    registry.set_overlays([_overlay(registry, key, "Yeni seçenek")])
    loc = registry.localized(DEPT, "tr")
    assert loc.options[parsed.item_id][parsed.part] == "Yeni seçenek"
    assert list(loc.options[parsed.item_id]) == [o.code for o in pack.items[parsed.item_id].options]


def test_overlays_that_do_not_apply_are_passed_over() -> None:
    registry = _registry()
    pack, signed = registry.pack(DEPT), registry.signed_localized(DEPT, "tr")
    key = editable_keys(pack)[0]
    good = _overlay(registry, key, "Yeni metin")
    red_key = next(k for k in pack.clips if k.startswith("red:"))
    passed_over = [
        Overlay("baska_bolum", "tr", key, good.signed_sha256, "Yeni metin"),  # another department
        Overlay(DEPT, "en", key, good.signed_sha256, "New text"),  # another language
        Overlay(DEPT, "tr", key, "0" * 64, "Yeni metin"),  # the signed text has changed since
        Overlay(DEPT, "tr", key, good.signed_sha256, "<script>"),  # breaks the form rules
        Overlay(DEPT, "tr", red_key, text_sha256(signed.clips[red_key].text), "Yeni metin"),  # a RED script
        Overlay(DEPT, "tr", "item:yok:text", good.signed_sha256, "Yeni metin"),  # no such item
    ]
    for overlay in passed_over:
        assert apply_overlays(pack, signed, [overlay]) is signed
    assert apply_overlays(pack, signed, [good]).clips[key].text == "Yeni metin"


def test_a_translation_is_overlaid_in_its_own_language_only() -> None:
    registry = PackRegistry.load(REPO_PACKS)
    registry.use_open_prompts(None)  # RB-22's Turkish openings off: only the overlay under test applies
    dept = "kardiyoloji"
    key = editable_keys(registry.pack(dept))[0]
    signed_en = registry.signed_localized(dept, "en").clips[key].text
    registry.set_overlays([Overlay(dept, "en", key, text_sha256(signed_en), "A new wording?")])
    assert registry.localized(dept, "en").clips[key].text == "A new wording?"
    assert registry.localized(dept, "en").clips[key].sha256 == clip_sha256("A new wording?", "en")
    assert registry.localized(dept, "tr") is registry.signed_localized(dept, "tr")
    assert registry.localized("dahiliye", "en") is registry.signed_localized("dahiliye", "en")
