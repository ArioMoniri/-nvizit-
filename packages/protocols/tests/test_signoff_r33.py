"""Pack revision 33, signed as drafted by the owner in the clinician role on 2026-12-23 (owner decision 160;
docs/review/signoff-r33.md, content/packs/SIGNOFF.md).

* Decision 151: the family block (soygeçmiş) is asked only in the departments that need it, in its signed
words.
* Decision 152: a red flag the story told "yes" is put as its own confirmation; the check itself is unchanged.
* On-site sim item 2 and decision 155: the red-flag audit's must-add items (new wording, rules, told cues;
reused
  signed items).
* On-site sim item 6: the psikiyatri gentle path after "Konuşmak istemiyorum" (booth switch on).
* On-site round 4 (issue #338): the hip-fracture and renal-colic RED rules.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from signoff_pending import pending_section, pending_table_hashes
from test_signoff_r51 import R51_TABLE_HASHES

from onvizit_protocols import PackRegistry, SessionEngine, declined
from onvizit_protocols.compiler import PackCompileError, compile_pack
from onvizit_protocols.decision_model import load_tables
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.frontier import FrontierInput, compute_frontier
from onvizit_protocols.icd_tables import sha256_file
from onvizit_protocols.narrative_fill import CUE_RED_FLAGS
from onvizit_protocols.signoff import read_signoff_record, wording_status
from onvizit_protocols.triage import evaluate

sys.path.insert(0, str(Path(__file__).parent))
import previsit_synthetic as ps  # noqa: E402

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
DECISION = REPO_PACKS.parent / "decision"
REVIEW = REPO_PACKS.parents[1] / "docs" / "review" / "signoff-r33.md"

R33_SECTION = "## Packs, decision tables and translations — revision 33"
#: The pack versions of revision 33 (one step on from revision 32 for every pack it changed).
PACK_VERSIONS = {
    "beyin_cerrahisi": "0.1.7",
    "common": "0.1.17",
    "common_cocuk": "0.1.8",
    "common_genel": "0.1.4",
    "dahiliye": "0.1.12",
    "ddx_abdominal_pain": "0.1.8",
    "ddx_chest_pain": "0.1.4",
    "ddx_headache": "0.1.7",
    "dermatoloji": "0.1.8",
    "dis_hekimligi": "0.1.5",
    "endokrinoloji": "0.1.8",
    "enfeksiyon_hastaliklari": "0.1.5",
    "fiziksel_tip_rehabilitasyon": "0.1.2",
    "gastroenteroloji": "0.1.7",
    "genel_cerrahi": "0.1.7",
    "gogus_hastaliklari": "0.1.11",
    "goz_hastaliklari": "0.1.5",
    "hematoloji": "0.1.4",
    "kadin_dogum": "0.1.7",
    "kalp_damar_cerrahisi": "0.1.5",
    "kardiyoloji": "0.1.12",
    "kulak_burun_bogaz": "0.1.6",
    "nefroloji": "0.1.2",
    "noroloji": "0.1.9",
    "ortopedi": "0.1.13",
    "pediatri": "0.1.3",
    "psikiyatri": "0.1.5",
    "romatoloji": "0.1.2",
    "tibbi_onkoloji": "0.1.5",
    "uroloji": "0.1.13",
}
#: The packs revision 38 (decision 201; test_signoff_r38) edited, one step on.
R38_VERSIONS = {
    "common": "0.1.18",
    "common_cocuk": "0.1.9",
    "dahiliye": "0.1.13",
    "enfeksiyon_hastaliklari": "0.1.6",
    "fiziksel_tip_rehabilitasyon": "0.1.3",
    "pediatri": "0.1.4",
    "uroloji": "0.1.14",
}
#: The decision tables revision 38 (decision 201; test_signoff_r38) signed again.
R38_TABLE_VERSIONS = {"pediatri": "0.1.3"}
#: The göz table of revisions 33 and 39 combined at integration on the hospital line, with revision 39's
#: signature.
COMBINED_TABLE_VERSIONS = {"goz_hastaliklari": "0.1.3"}
#: Revision 50 (C-FLOW v1.0.1, 2026-12-29; test_signoff_r50): the first-person self-harm cues and psikiyatri's
#: guard moved these tables again (each ``signoff`` record stays revision 33's).
R50_TABLE_VERSIONS = {
    "endokrinoloji": "0.1.3",
    "fiziksel_tip_rehabilitasyon": "0.1.3",
    "hematoloji": "0.1.3",
    "nefroloji": "0.1.3",
    "psikiyatri": "0.1.3",
    "romatoloji": "0.1.3",
}
#: Packs a later revision changed again: revisions 36 and 37 (owner decisions 167 and 169; test_signoff_r36,
#: test_signoff_r37), and the draft revision 38 (the reconciliation with revision 31; test_signoff_r38).
#: Pack revision 40 (owner decision 212; test_signoff_r40): pediatri's green-vomit question.
R40_VERSIONS = {"pediatri": "0.1.5"}
#: Pack revision 41 (owner decision 214; test_signoff_r41): the children questions on one screen.
R41_VERSIONS = {"common": "0.1.19"}
#: Pack revision 43 (signed by the owner 2026-12-24; test_urine_screen): the dahiliye urine screen.
R43_VERSIONS = {"dahiliye": "0.1.14"}
LATER_VERSIONS = {
    "noroloji": "0.1.11",
    **R38_VERSIONS,
    **R40_VERSIONS,
    **R41_VERSIONS,
    **R43_VERSIONS,
    "kadin_dogum": "0.1.9",
}  # kadin_dogum: combined at
# integration with revisions 34 and 35 on the hospital line
#: The versions shipped now.
CURRENT_VERSIONS = {**PACK_VERSIONS, **LATER_VERSIONS}
#: Revision 33's noroloji hash, kept in the signed table after revision 36 replaced it.
R33_NOROLOJI = "bba081b7ccf792e4555e16b4d84d594422e6a80b4eed27a434b707ebd391ae1d"
#: Revision 37's noroloji hash (decision 169), the last signed row.
R37_NOROLOJI = "511d7f8896baf2dc0b09b77d66d9e0e1114c2cf8d5eb093bc4a522b79d96b0e9"
#: Revision 36's noroloji hash (decision 167).
R36_NOROLOJI = "037c05c89a102a530957f036afccad20c53c5872d5e3dfe0146c79e29cdf4ae4"
#: The decision tables revision 33 changed (alert rows and the new items' likelihoods), signed again.
TABLE_VERSIONS = {
    "dermatoloji": "0.1.4",
    "endokrinoloji": "0.1.2",
    "fiziksel_tip_rehabilitasyon": "0.1.2",
    "genel_cerrahi": "0.1.3",
    "gogus_hastaliklari": "0.1.5",
    "goz_hastaliklari": "0.1.2",
    "hematoloji": "0.1.2",
    "kalp_damar_cerrahisi": "0.1.2",
    "kulak_burun_bogaz": "0.1.2",
    "nefroloji": "0.1.2",
    "noroloji": "0.1.5",
    "ortopedi": "0.1.7",
    "pediatri": "0.1.2",
    "psikiyatri": "0.1.2",
    "romatoloji": "0.1.2",
    "tibbi_onkoloji": "0.1.2",
    "uroloji": "0.1.5",
}
#: The yes/no items revision 33 adds (decision 155, on-site rounds).
NEW_YES_NO = frozenset(
    {
        "sudden_vision_double", "sudden_breathless_onset", "hernia_incarcerated", "priapism",
        "sudden_hearing_loss", "penetrating_eye_injury", "retinal_detachment_signs", "shoulder_tip_pain",
        "child_face_swelling", "child_colour", "child_green_vomit", "child_testicular_pain",
        "child_ingestion",
        "self_harm_act", "skin_spreading_painful", "rising_pain_after_injury", "open_fracture", "hypo_now",
        "dialysis_missed", "sickle_crisis", "mscc_symptoms", "gca_visual", "aaa_pain", "on_dialysis",
        "low_immunity", "sickle_cell", "single_kidney",
    }
)  # fmt: skip
FAMILY = ("family_history", "family_history_detail")
CHILDREN = ("children_any", "children_daughters", "children_sons", "children_health", "children_health_list")
SIBLINGS = ("siblings_sisters", "siblings_brothers")
BLOCK = (*SIBLINGS, *CHILDREN, *FAMILY)
KEEP_FAMILY = {
    "kardiyoloji",
    "kalp_damar_cerrahisi",
    "dahiliye",
    "endokrinoloji",
    "nefroloji",
    "noroloji",
    "tibbi_onkoloji",
    "hematoloji",
    "psikiyatri",
    "gastroenteroloji",
    "kadin_dogum",
}
KEEP_CHILDREN = {"kadin_dogum"}
#: The signed words of the adult block (revision 23), unchanged.
SIGNED_TEXT = {
    "siblings_sisters": "Kaç kız kardeşiniz var?",
    "siblings_brothers": "Kaç erkek kardeşiniz var?",
    "children_any": "Çocuğunuz var mı?",
    "children_daughters": "Kaç kız çocuğunuz var?",
    "children_sons": "Kaç erkek çocuğunuz var?",
    "family_history": (
        "Anne, baba ya da kardeşlerinizde bunlardan biri var mı? Birden fazlasını seçebilirsiniz."
    ),
}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _adults(repo: PackRegistry) -> list[str]:
    return [d.code for d in repo.departments() if d.code != "pediatri"]


def _active(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> set[str]:
    frontier = compute_frontier(
        repo.pack(dept),
        FrontierInput(
            answers=answers,
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=0,
            finish_early=False,
        ),
    )
    return set(frontier.active)


def _start(
    dept: str, facts: dict[str, Any] | None = None, language: str = "tr", informant: str | None = None
) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language=language)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    mark = {} if informant is None else {"informant": informant}
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600, **mark)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
            for n, (i, v) in enumerate((facts or {}).items())
        ],
    )
    return log


def _default(repo: PackRegistry, dept: str, item_id: str) -> Any:
    item = repo.pack(dept).items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.kind in ("number", "scale"):
        return 40 if item_id == "age_years" else (item.min if item.min is not None else 1)
    return "metin"


def _walk(
    engine: SessionEngine, log: Log, dept: str, answers: dict[str, Any], limit: int = 90
) -> tuple[list[str], Any]:
    asked: list[str] = []
    state = engine.replay(log.events)
    for _ in range(limit):
        if state.screen != "question" or state.question is None:
            break
        item = state.question["item_id"]
        asked.append(item)
        log.answer(item, answers.get(item, _default(engine.registry, dept, item)))
        state = engine.replay(log.events)
    return asked, state


# --------------------------------------------------------------------------- the record


def test_revision_33_is_signed_under_decision_160(repo: PackRegistry) -> None:
    record = read_signoff_record(SIGNOFF)
    hashes = {d.code: repo.pack_hash(d.code) for d in repo.departments()}
    # Signed in revision 38 (the reconciliation with revision 31, decision 201; test_signoff_r38) since.
    assert set(wording_status(hashes, record).values()) == {"signed"}
    assert record.pending == {}
    text = SIGNOFF.read_text(encoding="utf-8")
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M)
    # The 26 rows of revision 33, one per department in order; revisions 36 and 37 (decisions 167 and 169)
    # each added a noroloji row after them and kept revision 33's.
    # Revision 38 (decision 201, test_signoff_r38) appended one row per department after them.
    # On the hospital line kadin_dogum's last row is the pack combined at integration (revisions 33-35, 38).
    assert [r for r in rows if r[0] == "kadin_dogum"][-1] == ("kadin_dogum", hashes["kadin_dogum"])
    # Located by revision 36's noroloji row: revision 33's 26 rows before it, revision 37's after it, then
    # revision 38's 26 rows (decision 201; test_signoff_r38). Later revisions add rows after those.
    at = rows.index(("noroloji", R36_NOROLOJI))
    r33 = rows[at - 26 : at]
    assert [code for code, _ in r33] == sorted(hashes) and ("noroloji", R33_NOROLOJI) in r33
    assert rows[at : at + 2] == [("noroloji", R36_NOROLOJI), ("noroloji", R37_NOROLOJI)]
    assert [code for code, _ in rows[at + 2 : at + 28]] == sorted(hashes)
    last = dict(rows)
    assert all(last[code] == digest for code, digest in hashes.items())
    # "None.", or only unsigned draft decision tables awaiting the owner (no pack among them), or only the
    # relative's en/ar/ru drafts (C-FLOW v1.0.1, never shown; C-MED 2026-12-30): no pack hash is pending.
    assert (
        pending_section().startswith("None.")
        or (pending_table_hashes() and "content/packs/" not in pending_section())
        or "| pending |" not in pending_section()
    )
    status_par = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    # 36: decision 167; 37: 169; 38: 201
    assert any(f"**Signed (revision {n}).**" in status_par for n in (33, 36, 37, 38, 39, 40, 41))
    para = next(p for p in status_par.split("\n\n") if p.startswith("Revision 33 "))
    assert "owner decision 160" in para and "`R33_DECLINED_PATH` on" in para
    assert "replaces revision 20 item 5's YELLOW" in para
    row = next(line for line in text.splitlines() if line.startswith("| 33 |"))
    assert row.endswith(
        "| The clinician (role only), 2026-12-23, decision 160; signed by the clinical owner |"
    )
    review = REVIEW.read_text(encoding="utf-8")
    assert "signed as drafted by the owner in the clinician role on 2026-12-23 (owner decision 160)" in review
    assert "awaiting clinical re-signoff" not in review


@pytest.mark.parametrize("name", sorted(PACK_VERSIONS))
def test_each_changed_pack_carries_its_revision_33_version(name: str) -> None:
    raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(raw)["version"] == CURRENT_VERSIONS[name]
    assert (
        "Pack revision 33" in raw and "pending" not in raw.split("Pack revision 33", 1)[1].split("\n", 1)[0]
    )


@pytest.mark.parametrize("name", sorted(TABLE_VERSIONS))
def test_each_changed_decision_table_is_signed_in_revision_33(name: str) -> None:
    path = DECISION / f"{name}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    section = SIGNOFF.read_text(encoding="utf-8").split(R33_SECTION, 1)[1].split("\n## ", 1)[0]
    assert f"`content/decision/{name}.yaml` v{TABLE_VERSIONS[name]} (sha256 `" in section
    if name in R38_TABLE_VERSIONS:  # signed again in revision 38 (decision 201; test_signoff_r38)
        assert data["version"] == R38_TABLE_VERSIONS[name] and data["signoff"]["revision"] == 38
        return
    if name in COMBINED_TABLE_VERSIONS:  # combined with revision 39 at integration (test_signoff_r39)
        assert data["version"] == COMBINED_TABLE_VERSIONS[name] and data["signoff"]["revision"] == 39
        return
    if name in R50_TABLE_VERSIONS:  # moved again in revision 50 (test_signoff_r50), its record unchanged
        assert data["version"] == R50_TABLE_VERSIONS[name] and data["status"] == "signed"
        assert data["signoff"]["revision"] == 33
        assert f"`content/decision/{name}.yaml` | {TABLE_VERSIONS[name]} → {R50_TABLE_VERSIONS[name]} |" in (
            SIGNOFF.read_text(encoding="utf-8")
        )
        return
    assert data["version"] == TABLE_VERSIONS[name] and data["status"] == "signed"
    assert data["signoff"] == {
        "role": "clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-23",
        "revision": 33,
        "decision": 160,
    }
    # Signed again in revision 51 (test_signoff_r51), its version and record unchanged.
    if R51_TABLE_HASHES.get(name, ("", ""))[1] == sha256_file(path):
        assert data["version"] == R51_TABLE_HASHES[name][0] == TABLE_VERSIONS[name]
        assert f"`content/decision/{name}.yaml` v{TABLE_VERSIONS[name]} (sha256 `" in section
        return
    if pending_table_hashes().get(name) == sha256_file(path):  # an unsigned draft awaiting re-signoff
        assert f"`content/decision/{name}.yaml` v{TABLE_VERSIONS[name]} (sha256 `" in section
        return
    assert f"`content/decision/{name}.yaml` v{TABLE_VERSIONS[name]} (sha256 `{sha256_file(path)}`" in section


def test_no_other_table_was_signed_in_revision_33() -> None:
    for path in sorted(DECISION.glob("*.yaml")):
        revision = yaml.safe_load(path.read_text(encoding="utf-8"))["signoff"]["revision"]
        # Revision 38 (decision 201; test_signoff_r38) signed the pediatri table again.
        later = set(R38_TABLE_VERSIONS) | set(COMBINED_TABLE_VERSIONS)
        assert (revision == 33) == (path.stem in set(TABLE_VERSIONS) - later), path.stem


def test_changed_wording_is_unsigned_and_refused(tmp_path: Path) -> None:
    """The signature covers the signed hashes only: one changed word in a revision-33 confirmation makes the
    pack unsigned again (production refuses to start on it), and every other pack stays signed."""
    packs = tmp_path / "packs"
    shutil.copytree(REPO_PACKS, packs)
    path = packs / "goz_hastaliklari.yaml"
    raw = path.read_text(encoding="utf-8")
    told = "olduğunu söylediniz. Doğru anladım mı?"
    assert told in raw
    path.write_text(raw.replace(told, "olduğunu söylediniz. Doğru mu?", 1), encoding="utf-8")
    changed = PackRegistry.load(packs)
    hashes = {d.code: changed.pack_hash(d.code) for d in changed.departments()}
    status = wording_status(hashes, read_signoff_record(packs / "SIGNOFF.md"))
    assert status["goz_hastaliklari"] == "unsigned"
    assert {s for code, s in status.items() if code != "goz_hastaliklari"} == {"signed"}


def test_the_translations_are_current_and_signed_on_the_ai_draft_basis(repo: PackRegistry) -> None:
    for lang in ("en", "ar", "ru"):
        assert repo.language_status(lang).complete, repo.language_status(lang).problems
        for name in sorted(PACK_VERSIONS):
            path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
            raw = path.read_text(encoding="utf-8")
            header = raw.split("translation_version:", 1)[0]
            part = " ".join(header.split("Re-pinned to pack revision 33", 1)[1].replace("#", " ").split())
            # The draft revision 38's own line follows (test_signoff_r38).
            part = part.split("Re-pinned to pack revision 38", 1)[0]
            assert "decision 160" in part and "pending" not in part, path
            # New translated text (the told lines, the new items) is signed on the AI-draft basis of decision
            # 144; a pack re-pinned for the family block only has none.
            ai = "AI translation, to be reviewed by a native speaker" in part
            assert ai or "no translated text changed" in part, path


# --------------------------------------------------------------------------- decision 151: the family block


def test_the_family_block_keeps_its_signed_words_and_is_doctor_completes_in_common() -> None:
    items = {i["id"]: i for i in _raw("common")["items"]}
    for item_id in BLOCK:
        # Revision 31's D6 tier (T2) on the counts, kept by the draft revision 38 (test_signoff_r38).
        tier = "T2" if item_id in ("siblings_sisters", "siblings_brothers", "children_any") else "T1"
        assert items[item_id]["doctor_completes"] is True and items[item_id]["tier"] == tier, item_id
    for item_id, text in SIGNED_TEXT.items():
        assert items[item_id]["text_tr"] == text, item_id
    order = {r["id"]: r for r in _raw("common")["order_last"]}
    assert order["ol_family_block"]["items"] == list(BLOCK)


def test_question_set_sweep_which_departments_ask_what(repo: PackRegistry) -> None:
    """The sweep: an adult of 40 in every department, then a child in pediatri."""
    answers = {"chief_complaint": "Şikâyetim var", "age_years": 40, "sex": "kadin", "children_any": "yes"}
    sweep: dict[str, tuple[bool, bool, bool]] = {}
    for dept in _adults(repo):
        active = _active(repo, dept, answers)
        sweep[dept] = (
            set(SIBLINGS) <= active,
            set(CHILDREN[:4]) <= active,
            "family_history" in active,
        )
    for dept, (siblings, children, family) in sweep.items():
        assert not siblings, dept
        assert children == (dept in KEEP_CHILDREN), dept
        assert family == (dept in KEEP_FAMILY), dept
    child = _active(repo, "pediatri", {"chief_complaint": "Ateşi var", "age_years": 6, "sex": "erkek"})
    assert {"siblings_sisters", "siblings_brothers", "family_history"} <= child
    print("\n".join(f"{d}: siblings={s} children={c} family={f}" for d, (s, c, f) in sorted(sweep.items())))


def test_a_dropped_item_is_doctor_completes_in_the_department_and_never_asked(repo: PackRegistry) -> None:
    pack = repo.pack("dermatoloji")
    for item_id in BLOCK:
        assert pack.items[item_id].doctor_completes, item_id
    for dept in KEEP_FAMILY:
        assert not repo.pack(dept).items["family_history"].doctor_completes, dept
        assert repo.pack(dept).items["siblings_sisters"].doctor_completes, dept


@pytest.mark.parametrize(
    ("dept", "complaint", "family"),
    [("kardiyoloji", "Göğsümde ağrı oluyor", True), ("dermatoloji", "Kolumda kaşıntı var", False)],
)
def test_sim_flow_adult(engine: SessionEngine, dept: str, complaint: str, family: bool) -> None:
    log = _start(dept)
    asked, state = _walk(engine, log, dept, {"chief_complaint": complaint, "sex": "erkek", "age_years": 45})
    assert ("family_history" in asked) is family, asked
    assert not set(SIBLINGS) & set(asked) and "children_any" not in asked
    assert state.screen != "question"


def test_sim_flow_pediatri(engine: SessionEngine) -> None:
    log = _start("pediatri")
    asked, state = _walk(engine, log, "pediatri", {"sex": "kadin", "age_years": 6, "child_fever": "no"})
    assert {"siblings_sisters", "siblings_brothers", "family_history"} <= set(asked)
    assert state.screen != "question"


def _form(dept: str) -> ps.Output:
    """The output chain with every asked item answered and the department's unasked family block left out."""
    pack = ps.packs().pack(dept)
    answers = {k: v for k, v in ps.answers_of(pack, "pos").items() if not pack.items[k].doctor_completes}
    orig = ps.answers_of
    try:
        ps.answers_of = lambda p, kind: answers  # type: ignore[assignment]
        run = ps.Output(dept, "pos")
    finally:
        ps.answers_of = orig  # type: ignore[assignment]
    return run


@pytest.mark.parametrize(
    ("dept", "soygecmis"), [("kardiyoloji", True), ("dermatoloji", False), ("pediatri", True)]
)
def test_the_examination_form_is_valid_and_soygecmis_follows_the_department(
    dept: str, soygecmis: bool
) -> None:
    from onvizit_protocols import previsit

    run = _form(dept)
    assert (
        previsit.problems(run.content, run.map, visit_date=ps.VISIT, pack=run.pack, red_column=bool(run.red))
        == []
    )
    assert any(line.startswith("Soygeçmiş: ") for line in run.story.splitlines()) is soygecmis, run.story


# --------------------------------------------------------------------------- decision 152: told confirmations


def test_every_told_flag_of_the_lexicon_has_a_confirmation(repo: PackRegistry) -> None:
    tables = load_tables(DECISION, repo)
    missing = []
    for d in repo.departments():
        pack = repo.pack(d.code)
        table = tables.get(d.code)
        alerted = {i for a in getattr(table, "alerts", ()) for i in a.items} if table else set()
        for item_id in alerted | (CUE_RED_FLAGS & set(pack.items)):
            item = pack.items.get(item_id)
            if item is not None and item.red_flag and item.kind == "yes_no" and not item.text_told_tr:
                missing.append((d.code, item_id))
    # Revision 38 (decision 201): revision 31's split dehydration items have their own confirmations.
    assert not missing, missing


def test_a_told_red_flag_is_asked_as_its_confirmation(engine: SessionEngine, repo: PackRegistry) -> None:
    item = repo.pack("noroloji").items["sudden_one_side_weakness"]
    q = engine.replay(_start("noroloji", {"sudden_one_side_weakness": "yes"}).events).question
    assert q is not None and q["item_id"] == "sudden_one_side_weakness"
    assert q["confirm_tr"] == item.text_told_tr
    assert q["confirm_tr"].endswith("söylediniz. Doğru anladım mı?")
    assert q["text_tr"] == item.text_tr  # the signed question stays for "Hayır"


def test_the_relatives_and_the_english_confirmation(engine: SessionEngine, repo: PackRegistry) -> None:
    item = repo.pack("noroloji").items["sudden_one_side_weakness"]
    q = engine.replay(
        _start("noroloji", {"sudden_one_side_weakness": "yes"}, informant="proxy").events
    ).question
    assert q is not None and q["confirm_tr"] == item.text_told_proxy_tr
    q = engine.replay(_start("noroloji", {"sudden_one_side_weakness": "yes"}, language="en").events).question
    assert (
        q is not None
        and q["confirm_tr"].startswith("You said ")
        and q["confirm_tr"].endswith("Is that right?")
    )


def test_an_untold_red_flag_is_asked_with_its_signed_question(
    engine: SessionEngine, repo: PackRegistry
) -> None:
    q = engine.question_for(_start("noroloji").events, "sudden_one_side_weakness")
    assert q["confirm_tr"] is None
    assert q["text_tr"] == repo.pack("noroloji").items["sudden_one_side_weakness"].text_tr


def test_a_told_no_is_still_asked_as_its_own_question(engine: SessionEngine) -> None:
    q = engine.replay(_start("noroloji", {"sudden_one_side_weakness": "no"}).events).question
    assert q is not None and q["confirm_tr"] is None


@pytest.mark.parametrize("value", ["yes", "no", "unknown"])
@pytest.mark.parametrize(
    ("dept", "item_id"),
    [
        ("noroloji", "sudden_one_side_weakness"),
        ("kardiyoloji", "cp_cold_sweat"),
        ("goz_hastaliklari", "retinal_detachment_signs"),
    ],
)
def test_the_severity_outcome_is_the_same_told_or_not(
    engine: SessionEngine, dept: str, item_id: str, value: str
) -> None:
    told, plain = _start(dept, {item_id: "yes"}), _start(dept)
    for log in (told, plain):
        log.answer(item_id, value)
    a, b = engine.replay(told.events), engine.replay(plain.events)
    assert a.triage["level"] == b.triage["level"]
    assert (a.red is None) == (b.red is None)
    assert set(a.triage["rules_fired"]) == set(b.triage["rules_fired"])


def test_a_confirmation_only_on_a_yes_no_item() -> None:
    spec = PackSpec.model_validate(_raw("noroloji"))
    commons = {n: PackSpec.model_validate(_raw(n)) for n in spec.includes}
    bad = spec.model_copy(deep=True)
    onset = next(i for i in commons["common"].items if i.id == "onset")
    commons["common"] = commons["common"].model_copy(
        update={
            "items": [
                i if i.id != "onset" else onset.model_copy(update={"text_told_tr": "X."})
                for i in commons["common"].items
            ]
        }
    )
    with pytest.raises(PackCompileError, match="only for yes/no items"):
        compile_pack(bad, commons)


# --------------------------------------------------------------------------- decision 155 and sim item 2: new
# red flags

#: dept -> (item, what else the rule needs)
NEW_FLAGS = {
    ("noroloji", "sudden_vision_double"): {},
    ("gogus_hastaliklari", "sudden_breathless_onset"): {},
    ("genel_cerrahi", "hernia_incarcerated"): {},
    ("uroloji", "priapism"): {},
    ("kulak_burun_bogaz", "sudden_hearing_loss"): {},
    ("goz_hastaliklari", "penetrating_eye_injury"): {},
    ("goz_hastaliklari", "retinal_detachment_signs"): {},
    ("pediatri", "child_face_swelling"): {},
    ("pediatri", "child_colour"): {},
    ("pediatri", "child_green_vomit"): {},
    ("pediatri", "child_testicular_pain"): {},
    ("pediatri", "child_ingestion"): {},
    ("psikiyatri", "self_harm_act"): {},
    ("dermatoloji", "skin_spreading_painful"): {},
    ("ortopedi", "rising_pain_after_injury"): {},
    ("ortopedi", "open_fracture"): {},
    ("endokrinoloji", "hypo_now"): {},
    ("nefroloji", "dialysis_missed"): {},
    ("hematoloji", "sickle_crisis"): {},
    ("tibbi_onkoloji", "mscc_symptoms"): {},
    ("romatoloji", "gca_visual"): {},
    ("kalp_damar_cerrahisi", "aaa_pain"): {},
}
#: Reused signed items: (dept, item, source pack).
REUSED = [
    ("noroloji", "bladder_bowel_change", "beyin_cerrahisi"),
    ("noroloji", "saddle_anaesthesia", "ortopedi"),
    ("noroloji", "weakness_progressive", "ortopedi"),
    ("beyin_cerrahisi", "saddle_anaesthesia", "ortopedi"),
    ("beyin_cerrahisi", "weakness_progressive", "ortopedi"),
    ("beyin_cerrahisi", "fall_head_strike", "ortopedi"),
    ("beyin_cerrahisi", "head_injury_loc", "ortopedi"),
    ("beyin_cerrahisi", "head_injury_drowsy", "ortopedi"),
    ("beyin_cerrahisi", "head_injury_vomiting", "ortopedi"),
    ("genel_cerrahi", "blood_vomit_stool", "dahiliye"),
    ("nefroloji", "low_urine", "dahiliye"),
    ("hematoloji", "fever_after_chemo", "tibbi_onkoloji"),
    ("enfeksiyon_hastaliklari", "uro_confused", "uroloji"),
    ("fiziksel_tip_rehabilitasyon", "bladder_bowel_change", "beyin_cerrahisi"),
    ("fiziksel_tip_rehabilitasyon", "saddle_anaesthesia", "ortopedi"),
    ("fiziksel_tip_rehabilitasyon", "weakness_progressive", "ortopedi"),
]


@pytest.mark.parametrize(("dept", "item_id"), sorted(NEW_FLAGS))
def test_each_new_red_flag(repo: PackRegistry, dept: str, item_id: str) -> None:
    pack = repo.pack(dept)
    item = pack.items[item_id]
    assert item.red_flag and item.kind == "yes_no" and item.tier == "T0" and not item.allow_skip
    assert (
        item.text_tr.count("?") == 1 and item.text_told_tr and item.text_told_tr.endswith("Doğru anladım mı?")
    )
    assert evaluate(pack, {item_id: "yes"}).level == "RED"
    assert evaluate(pack, {item_id: "no"}).level != "RED"
    unknown = evaluate(pack, {item_id: "unknown"})
    assert unknown.level == "YELLOW" and any("unknown" in r for r in unknown.rules_fired), unknown
    for lang in ("en", "ar", "ru"):
        loc = repo.localized(dept, lang)
        assert loc.clips[f"item:{item_id}:text"].text and loc.clips[f"item:{item_id}:told"].text, lang
    if dept != "pediatri":
        assert item.text_told_proxy_tr and item.text_proxy_tr
    table = load_tables(DECISION, repo)[dept]
    assert any(item_id in a.items for a in table.alerts), "no told-flag cue"
    # asked before the universal bleeding screen unless a bleeding was told
    assert "severe_bleeding" in pack.items


def test_the_arabic_and_russian_confirmations_use_the_formal_address(repo: PackRegistry) -> None:
    for dept, item_id in NEW_FLAGS:
        if dept == "pediatri":
            continue
        told = repo.localized(dept, "ar").clips[f"item:{item_id}:told"].text
        assert told.startswith("ذكرتم"), (dept, item_id)
        ru = repo.localized(dept, "ru").clips[f"item:{item_id}:told"].text
        assert ru.startswith("Вы сказали"), (dept, item_id)


@pytest.mark.parametrize(("dept", "item_id", "source"), REUSED)
def test_reused_items_keep_their_signed_words(
    repo: PackRegistry, dept: str, item_id: str, source: str
) -> None:
    mine = next(i for i in _raw(dept)["items"] if i["id"] == item_id)
    theirs = next(i for i in _raw(source)["items"] if i["id"] == item_id)
    for key in ("text_tr", "label_tr", "kind", "tier", "text_proxy_tr", "text_told_tr"):
        assert mine.get(key) == theirs.get(key), (dept, item_id, key)
    pack = repo.pack(dept)
    if pack.items[item_id].red_flag:
        assert evaluate(pack, {item_id: "yes"}).level == "RED", (dept, item_id)


def test_the_gates_open_their_modules(repo: PackRegistry) -> None:
    base = {"chief_complaint": "Kontrol", "age_years": 40, "sex": "erkek"}
    assert "dialysis_missed" not in _active(repo, "nefroloji", base)
    assert "dialysis_missed" in _active(repo, "nefroloji", {**base, "on_dialysis": "yes"})
    assert "fever_after_chemo" in _active(repo, "hematoloji", {**base, "low_immunity": "unknown"})
    assert "sickle_crisis" in _active(repo, "hematoloji", {**base, "sickle_cell": "yes"})
    assert "hypo_now" in _active(repo, "endokrinoloji", {**base, "diabetes": "yes"})
    assert "child_testicular_pain" in _active(
        repo, "pediatri", {"chief_complaint": "Ağrı", "age_years": 8, "sex": "erkek"}
    )
    assert "child_testicular_pain" not in _active(
        repo, "pediatri", {"chief_complaint": "Ağrı", "age_years": 8, "sex": "kadin"}
    )
    assert "priapism" in _active(repo, "uroloji", {**base, "sex": "erkek"})
    assert "drowsy_confused" in _active(repo, "dahiliye", {**base, "fever_present": "yes"})


def test_the_combination_rules(repo: PackRegistry) -> None:
    kd = repo.pack("kadin_dogum")
    assert evaluate(kd, {"abd_period_late": "yes", "shoulder_tip_pain": "yes"}).level == "RED"
    assert (
        "r_ectopic_signs"
        in evaluate(kd, {"abd_period_late": "yes", "abd_vaginal_bleeding": "yes"}).rules_fired
    )
    assert evaluate(kd, {"abd_period_late": "no", "shoulder_tip_pain": "yes"}).level != "RED"
    ortho = repo.pack("ortopedi")
    assert evaluate(ortho, {"hot_swollen_joint": "yes", "joint_fever": "yes"}).level == "RED"
    assert evaluate(ortho, {"hot_swollen_joint": "yes", "joint_fever": "no"}).level != "RED"
    bc = repo.pack("beyin_cerrahisi")
    assert evaluate(bc, {"on_blood_thinner": "yes", "fall_head_strike": "yes"}).level == "RED"


def test_the_pre_eclampsia_rule_is_left_to_its_hotfix() -> None:
    """The signed hotfix (claude/hotfix-preeclampsia) owns ddx_obgyn: revision 33 does not touch it."""
    raw = (REPO_PACKS / "ddx_obgyn.yaml").read_text(encoding="utf-8")
    assert "Pack revision 33" not in raw


def test_the_retinal_cues_tell_the_new_flag(repo: PackRegistry) -> None:
    table = load_tables(DECISION, repo)["goz_hastaliklari"]
    row = next(a for a in table.alerts if "retinal_detachment_signs" in a.items)
    for cue in ("perde in", "golge in", "isik cak", "ucusan cisim", "sinek ucus"):
        assert tuple(cue.split()) in row.cues
    rule = next(r for r in repo.pack("goz_hastaliklari").red_rules if r.id == "r_retinal_detachment_signs")
    assert rule.staff_note_tr and rule.script_id == "s_red_goz_hastaliklari"


# --------------------------------------------------------------------------- sim item 6: the gentle path


@pytest.mark.parametrize(
    ("text", "declines"),
    [
        ("Konuşmak istemiyorum.", True),
        ("konusmak istemiyorum", True),
        ("Hiç anlatmak istemiyorum", True),
        ("Şu an bir şey söylemek istemiyorum", True),
        ("Cevap vermek istemem", True),
        ("Konuşmak istemiyorum ama çok kötüyüm, uyuyamıyorum", False),
        ("Doktorla konuşmak istiyorum", False),
        ("Uyuyamıyorum, çok sıkıntılıyım", False),
        ("", False),
    ],
)
def test_the_refusal_is_read_from_the_words(text: str, declines: bool) -> None:
    assert declined.declines_to_talk(text) is declines


def test_safety_only_keeps_the_red_flags(repo: PackRegistry) -> None:
    pack = repo.pack("psikiyatri")
    answers = {"chief_complaint": "Konuşmak istemiyorum", "age_years": 30, "sex": "kadin"}
    full = compute_frontier(
        pack,
        FrontierInput(
            answers=answers,
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=0,
            finish_early=False,
        ),
    )
    safe = compute_frontier(
        pack,
        FrontierInput(
            answers=answers,
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=0,
            finish_early=True,
            safety_only=True,
        ),
    )
    assert set(safe.askable) == {i for i in full.askable if pack.items[i].red_flag}
    assert {"self_harm_thoughts", "harm_to_others", "self_harm_act"} <= set(safe.askable)


def test_the_gentle_path_asks_only_the_safety_questions_then_ends(engine: SessionEngine) -> None:
    log = _start("psikiyatri")
    log.add("finish_early_requested", reason=declined.REASON)
    asked, state = _walk(engine, log, "psikiyatri", {})
    pack = engine.registry.pack("psikiyatri")
    assert asked and all(pack.items[i].red_flag for i in asked), asked
    assert "self_harm_thoughts" in asked and state.screen != "question"


def test_the_lines_are_in_four_languages_and_the_switch_is_on() -> None:
    from onvizit_protocols.declined import LINES, STAFF_LINE_TR

    for lines in LINES.values():
        assert set(lines) == {"tr", "en", "ar", "ru"}
    assert STAFF_LINE_TR == "Hasta konuşmak istemediğini belirtti; yalnızca güvenlik soruları soruldu."
    assert re.search(
        r"\nR33_DECLINED_PATH = True\n",
        (REPO_PACKS.parents[1] / "services" / "api" / "src" / "onvizit_api" / "booth_service.py").read_text(),
    )


# --------------------------------------------------------------------------- on-site round 4 (issue #338)


def test_a_fall_with_hip_pain_and_no_weight_bearing_is_red(repo: PackRegistry) -> None:
    """A suspected hip fracture: a rule on the signed items, no new wording (NICE CG124)."""
    pack = repo.pack("ortopedi")
    fall = {"recent_injury": "yes", "cannot_bear_weight": "hic"}
    assert evaluate(pack, {**fall, "pain_location": "hip"}).level == "RED"
    assert evaluate(pack, {**fall, "pain_sites": ["sol_kalca"]}).level == "RED"
    # Any other site keeps the signed YELLOW; bearing weight with difficulty is not red.
    assert evaluate(pack, {**fall, "pain_location": "knee"}).level == "YELLOW"
    assert evaluate(pack, {**fall, "cannot_bear_weight": "zor", "pain_location": "hip"}).level != "RED"
    rule = next(r for r in pack.red_rules if r.id == "r_fall_hip_cannot_bear")
    assert rule.staff_note_tr and "kalça kırığı" in rule.staff_note_tr


def test_renal_colic_red_only_with_infection_or_a_single_kidney(repo: PackRegistry) -> None:
    """NICE NG118 1.1: immediate referral with signs of infection or a solitary or transplanted kidney;
    blood in the urine with colic alone is expected and stays as signed (not RED)."""
    pack = repo.pack("uroloji")
    flank = {"pain_sites": ["sag_yan"]}
    assert evaluate(pack, {**flank, "fever_present": "yes", "chills": "yes"}).level == "RED"
    assert evaluate(pack, {**flank, "fever_present": "yes", "chills": "no"}).level == "YELLOW"
    assert evaluate(pack, {**flank, "single_kidney": "yes"}).level == "RED"
    assert evaluate(pack, {**flank, "single_kidney": "no"}).level != "RED"
    assert "single_kidney" in _active(
        repo, "uroloji", {"chief_complaint": "Yanım ağrıyor", "age_years": 40, "sex": "erkek", **flank}
    )
    item = pack.items["single_kidney"]
    assert not item.red_flag and item.text_told_tr and item.text_proxy_tr
    for lang in ("en", "ar", "ru"):
        assert repo.localized("uroloji", lang).clips["item:single_kidney:told"].text


@pytest.mark.parametrize("lang", ["tr", "en", "ar", "ru"])
def test_the_declined_path_lines_are_booth_phrases_with_the_signed_words(lang: str) -> None:
    """Decision 160: ``declined_ack`` and ``declined_close`` are booth phrases of content/phrases, worded as
    signed (``declined.LINES``), not templates, and clip-ready (no ``review: pending``)."""
    from onvizit_protocols.phrases import load_phrases, phrases_dir_for

    phrases = {p.id: p for p in load_phrases(phrases_dir_for(REPO_PACKS), lang).phrases}
    for pid in (declined.PHRASE_ACK, declined.PHRASE_CLOSE):
        assert phrases[pid].text == declined.LINES[pid][lang], (lang, pid)
        assert not phrases[pid].template and not phrases[pid].pending_review
    text = (phrases_dir_for(REPO_PACKS) / "SIGNOFF.md").read_text(encoding="utf-8")
    assert "| 2026-12-23 | `declined_ack`, `declined_close` |" in text
    assert "The clinician (role only), owner decision 160, 2026-12-23" in text
