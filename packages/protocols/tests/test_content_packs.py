"""Checks over the real content packs in content/packs."""

from __future__ import annotations

import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.i18n import RED_OPENING
from onvizit_protocols.signoff import read_signoff_record, wording_status

EXPECTED = {"kardiyoloji", "dahiliye", "noroloji", "gogus_hastaliklari", "ortopedi", "genel"}
# Patient copy must not diagnose or prescribe.
FORBIDDEN = re.compile(
    r"\b(teşhis|tanı(nız|sı)?|tedavi|reçete|ilacınızı (alın|bırakın)"
    r"|hastalığınız var(dır)?\.|siz(de)? .* hastalığı var)\b",
    re.I,
)
INFORMAL = re.compile(r"\b(sen|senin|sana|musun|misin|mısın|müsün)\b", re.I)


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def texts(repo: PackRegistry) -> list[tuple[str, str]]:
    out = []
    for d in repo.departments():
        out += [(f"{d.code}:{k}", c.text_tr) for k, c in repo.pack(d.code).clips.items()]
    return out


def test_all_departments_present(repo: PackRegistry) -> None:
    assert {d.code for d in repo.departments()} == EXPECTED


def test_every_red_flag_has_a_red_rule_and_script(repo: PackRegistry) -> None:
    for d in repo.departments():
        pack = repo.pack(d.code)
        flags = {i for i, item in pack.items.items() if item.red_flag}
        ruled = {p.item for r in pack.red_rules for p in [r.when] if p.item}
        assert flags <= ruled, (d.code, flags - ruled)
        assert {"severe_bleeding"} <= flags
        assert len(flags) >= 2, d.code
        for script in pack.red_scripts.values():
            assert "Lütfen hemen görevliye haber verin" in script


def test_department_specific_red_flags(repo: PackRegistry) -> None:
    def flags(code: str) -> set[str]:
        return {i for i, it in repo.pack(code).items.items() if it.red_flag}

    assert {"cp_rest_20min", "cp_sweat_breath", "syncope"} <= flags("kardiyoloji")
    assert {"sudden_one_side_weakness", "sudden_speech_difficulty", "worst_headache"} <= flags("noroloji")
    assert {"breathless_at_rest", "coughing_blood"} <= flags("gogus_hastaliklari")
    assert {"self_harm_thoughts", "severe_bleeding"} <= flags("genel")


def test_core_t0_items_everywhere(repo: PackRegistry) -> None:
    for d in repo.departments():
        items = repo.pack(d.code).items
        for core in ("chief_complaint", "onset", "severity", "allergies", "current_medicines", "pregnancy"):
            assert items[core].tier == "T0", (d.code, core)


def test_patient_copy_is_formal_and_free_of_diagnosis_language(repo: PackRegistry) -> None:
    for where, text in texts(repo):
        assert not FORBIDDEN.search(text), where
        assert not INFORMAL.search(text), where


def test_one_question_per_screen(repo: PackRegistry) -> None:
    for where, text in texts(repo):
        if ":option:" not in where:
            assert text.count("?") <= 1, where


def test_p11_clip_hashes_match_normalised_text(repo: PackRegistry) -> None:
    for d in repo.departments():
        for clip in repo.pack(d.code).clips.values():
            assert clip.spoken_tr == normalise_clip_text(clip.text_tr)
            assert clip.sha256 == clip_sha256(clip.spoken_tr)
            assert not re.search(r"[0-9]", clip.spoken_tr)
    manifest = repo.clip_manifest()
    assert all(k == v.sha256 for k, v in manifest.items())


def test_every_number_is_clinically_signed(repo: PackRegistry) -> None:
    """Pilot gate: no shipped pack may carry an unsigned cap, weight or threshold."""
    assert repo.unsigned_values() == []
    raw = "\n".join(p.read_text(encoding="utf-8") for p in REPO_PACKS.glob("*.yaml"))
    assert "requires clinical sign-off" not in raw
    assert raw.count("signoff: {by:") >= 6 * 7


def test_raw_yaml_numbers_only_in_signed_fields_or_bounds() -> None:
    """Every numeric literal in a pack is a Signed value, an input bound (min/max) or the DSL version."""

    def walk(node: Any, key: str = "") -> list[str]:
        bad: list[str] = []
        if isinstance(node, dict):
            if set(node) == {"value", "signoff"}:
                return bad
            for k, v in node.items():
                bad += walk(v, k)
        elif isinstance(node, list):
            for v in node:
                bad += walk(v, key)
        elif (
            isinstance(node, int | float)
            and not isinstance(node, bool)
            and key not in {"min", "max", "dsl_version"}
        ):
            bad.append(key)
        return bad

    for path in REPO_PACKS.glob("*.yaml"):
        assert walk(yaml.safe_load(path.read_text(encoding="utf-8"))) == [], path.name


def test_unknown_department_falls_back_to_genel(repo: PackRegistry) -> None:
    assert repo.resolve("kardiyoloji") == "kardiyoloji"
    assert repo.resolve("uroloji") == "genel"


def test_signoff_record_covers_shipped_packs(repo: PackRegistry) -> None:
    """A pack edited after sign-off changes its hash; CI fails until SIGNOFF.md lists the new hash,
    either as signed or as pending re-signoff (production refuses pending packs)."""
    record = read_signoff_record(REPO_PACKS / "SIGNOFF.md")
    status = wording_status({d.code: repo.pack_hash(d.code) for d in repo.departments()}, record)
    assert "unsigned" not in status.values(), status
    for code, hashes in record.pending.items():
        assert not hashes & record.signed.get(code, frozenset()), f"{code}: a hash is both signed and pending"


def test_pending_packs_have_a_wording_review_file(repo: PackRegistry) -> None:
    record = read_signoff_record(REPO_PACKS / "SIGNOFF.md")
    status = wording_status({d.code: repo.pack_hash(d.code) for d in repo.departments()}, record)
    if "pending" in status.values():
        review = REPO_PACKS.parents[1] / "docs" / "review" / "pack-wording-2026-12.md"
        assert review.is_file()
        assert "awaiting clinical re-signoff" in review.read_text(encoding="utf-8")


# Translations under content/packs/i18n.

TRANSLATED = ("en", "ar", "ru")
# Same rules as the Turkish copy, per language: no diagnosis or treatment language, formal address.
FORBIDDEN_I18N = {
    "en": re.compile(r"\b(diagnos\w*|treatment|treat you|prescri\w*|you have (a |an )?\w+ disease)\b", re.I),
    "ru": re.compile(r"(диагноз|лечени|рецепт|у вас \w+ болезнь)", re.I),
    "ar": re.compile(r"(تشخيص|علاج|وصفة طبية|لديكم مرض)"),
}
INFORMAL_I18N = {
    "en": re.compile(r"\b(hey|mate|buddy)\b", re.I),
    "ru": re.compile(r"(?<![А-Яа-яЁё])(ты|тебя|тебе|тобой|твой|твоя|твоё|твои)(?![А-Яа-яЁё])", re.I),
    "ar": re.compile(r"(أنتَ|أنتِ|لديكَ|لديكِ|عندكَ|عندكِ)"),
}


def localized_texts(repo: PackRegistry, lang: str) -> list[tuple[str, str]]:
    out = []
    for d in repo.departments():
        loc = repo.localized(d.code, lang)
        out += [(f"{lang}/{d.code}:{k}", c.text) for k, c in loc.clips.items()]
        out += [(f"{lang}/{d.code}:triage:{k}", v) for k, v in loc.triage_texts.items()]
        out += [(f"{lang}/{d.code}:label:{k}", v) for k, v in loc.labels.items()]
    return out


@pytest.mark.parametrize("lang", TRANSLATED)
def test_translation_is_complete_and_current(repo: PackRegistry, lang: str) -> None:
    status = repo.language_status(lang)
    assert status.complete, status.problems


@pytest.mark.parametrize("lang", TRANSLATED)
def test_translations_are_unsigned_ai_drafts(lang: str) -> None:
    """The shipped translations are AI drafts: no clinician signed them. Change this test in the PR
    that adds a real sign-off."""
    for path in sorted((REPO_PACKS / "i18n" / lang).glob("*.yaml")):
        raw = path.read_text(encoding="utf-8")
        doc = yaml.safe_load(raw)
        assert doc["draft"] is True and doc["signoff"] is None, path
        assert raw.startswith("# DRAFT machine translation"), path


@pytest.mark.parametrize("lang", TRANSLATED)
def test_translated_copy_is_formal_and_free_of_diagnosis_language(repo: PackRegistry, lang: str) -> None:
    for where, text in localized_texts(repo, lang):
        assert not FORBIDDEN_I18N[lang].search(text), where
        assert not INFORMAL_I18N[lang].search(text), where


@pytest.mark.parametrize("lang", TRANSLATED)
def test_translated_one_question_per_screen(repo: PackRegistry, lang: str) -> None:
    for where, text in localized_texts(repo, lang):
        if ":option:" not in where:
            assert text.count("?") + text.count("؟") <= 1, where


@pytest.mark.parametrize("lang", TRANSLATED)
def test_translated_red_scripts_keep_the_fixed_safety_opening(repo: PackRegistry, lang: str) -> None:
    for d in repo.departments():
        pack, loc = repo.pack(d.code), repo.localized(d.code, lang)
        for sid, turkish in pack.red_scripts.items():
            has_opening = RED_OPENING["tr"] in turkish
            assert has_opening == (RED_OPENING[lang] in loc.red_scripts[sid]), sid
        assert loc.triage_texts["RED"].startswith(RED_OPENING[lang]), d.code


@pytest.mark.parametrize("lang", TRANSLATED)
def test_translated_text_has_no_numerals_and_language_keyed_clips(repo: PackRegistry, lang: str) -> None:
    """P12 for translations: numbers are written in words; clip keys include the language."""
    for where, text in localized_texts(repo, lang):
        assert not re.search(r"[0-9٠-٩]", text), where
    for d in repo.departments():
        for clip in repo.localized(d.code, lang).clips.values():
            assert clip.spoken == normalise_clip_text(clip.text, lang)
            assert clip.sha256 == clip_sha256(clip.spoken, lang)
