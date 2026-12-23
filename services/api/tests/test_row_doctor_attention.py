"""K3E-STAFFLINES (kit 3e; MED-VERIFY ruling 2026-12-23): the packs' signed "Doktor dikkatine" lines (the
``d_*`` staff lines) reach the row the hospital reads, not only the cloud staff view.

Each line that holds on the confirmed answers is one entry of ``_onvizit.staff_lines``: its own ``rule_id``,
the items it read and the signed text exactly as the staff view writes it, in pack order, never a level and
never red; the row's red column and ``clinicalSeverity`` are the red sources' alone. Nothing that is not a
signed line of the pack is written, and no line is written twice.

1. Every pack's every ``d_*`` line, on each way its ``when`` can hold (synthetic answers made from the signed
   predicate), is in the row's lines and on the page; a line that does not hold is not.
2. The pod visits through the go-live client: ortopedi, 82, a fall with hip pain and no weight bearing
   (non-red, ``d_fall_hip_no_weight``); a blood thinner with a head strike (red by ``r_anticoag_head_strike``,
   ``d_anticoag_head_strike`` beside it); the all-no visit has no such line.
3. Kit 3e.1 (MED-VERIFY / MED-DIRECTOR ruling A): the staff-only medicine checks the staff summary shows
   (code ``medicine_check``) are in the row too, each with its own ``medcheck_*`` id and the signed text as
   the summary shows it, after the ``d_*`` lines, once, never a level; the red column is unchanged. The pod
   smoke's drug-allergy visit (dahiliye, a penicillin allergy told, Largopen taken) writes the
   penicillin-group line; the same visit without the allergy writes none.

Every identity is generated at run time; the tests compare codes, booleans and the signed texts."""

from __future__ import annotations

import itertools
import json
import re
from datetime import UTC, datetime
from typing import Any

import pytest
from onvizit_ctl import acceptance
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry, previsit, previsit_html
from onvizit_protocols.form_map import EXTRAS_KEY
from onvizit_protocols.staff_lines import STAFF_LINE_PREFIX_TR, staff_lines_tr

from tests.pod import PACKS, PodInference, case, safe_value
from tests.test_site_safety import LEVEL_WORDS, NON_RED, RED, body_of, extras, projection, visit

REGISTRY = PackRegistry.load(PACKS)
DEPARTMENTS = sorted(d.code for d in REGISTRY.departments())
WITH_LINES = [d for d in DEPARTMENTS if REGISTRY.pack(d).staff_lines]
WRITTEN_AT = datetime(2026, 12, 23, tzinfo=UTC)

HIP = "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"
ANTICOAG = "Doktor dikkatine: Antikoagülan + başa darbe"


def _ways(p: Any) -> list[dict[str, Any]]:
    """Each minimal set of answers that makes the predicate ``p`` hold (one per branch of every ``any``)."""
    if p.all_ is not None:
        out = []
        for combo in itertools.product(*(_ways(sub) for sub in p.all_)):
            merged: dict[str, Any] = {}
            ok = True
            for part in combo:
                for k, v in part.items():
                    if k in merged and merged[k] != v:
                        if isinstance(v, list) and isinstance(merged[k], list):
                            merged[k] = sorted({*merged[k], *v})
                            continue
                        ok = False
                    merged.setdefault(k, v)
            if ok:
                out.append(merged)
        return out
    if p.any_ is not None:
        return [w for sub in p.any_ for w in _ways(sub)]
    assert p.not_ is None, "a d_* line reads no 'not' (a told value could only add a line)"
    if p.eq is not None:
        return [{p.item: p.eq}]
    if p.contains is not None:
        return [{p.item: [p.contains]}]
    if p.in_:
        return [{p.item: p.in_[0]}]
    for op, step in (("gte", 0), ("gt", 1), ("lte", 0), ("lt", -1)):
        bound = getattr(p, op)
        if bound is not None:
            return [{p.item: bound.value + step}]
    if p.answered:
        return [{p.item: "yes"}]
    raise AssertionError(f"no way to make {p!r} hold")


def _content(pack: Any, values: dict[str, Any]) -> dict[str, Any]:
    build = type("B", (), {"content": {EXTRAS_KEY: {}}})()
    return previsit.content(
        build,
        pack=pack,
        language="tr",
        written_at=WRITTEN_AT,
        red=previsit.red_sources(pack, values, WRITTEN_AT),
        staff_lines=previsit.row_staff_lines(pack, values),
    )[EXTRAS_KEY]


def _signed(pack: Any) -> dict[str, str]:
    return {line.id: f"{STAFF_LINE_PREFIX_TR}: {line.line_tr}" for line in pack.staff_lines}


def test_every_staff_line_id_fits_the_row_schema() -> None:
    """The row's schema takes a ``d_*`` rule id: a line with another id would make the write refuse."""
    for dept in DEPARTMENTS:
        for line in REGISTRY.pack(dept).staff_lines:
            assert line.id.startswith("d_") and line.id == line.id.lower(), (dept, line.id)


@pytest.mark.parametrize("dept", WITH_LINES)
def test_every_d_line_that_holds_is_in_the_row_with_its_id_and_signed_text(dept: str) -> None:
    pack = REGISTRY.pack(dept)
    signed = _signed(pack)
    order = [line.id for line in pack.staff_lines]
    for line in pack.staff_lines:
        ways = _ways(line.when)
        assert ways, (dept, line.id)
        for values in ways:
            found = _content(pack, values)
            lines = found.get("staff_lines") or []
            mine = [x for x in lines if x.get("rule_id") == line.id]
            assert len(mine) == 1, (dept, line.id, values, lines)
            (entry,) = mine
            assert set(entry) == {"rule_id", "item_ids", "text_tr"}, entry
            assert entry["text_tr"].startswith(signed[line.id]), (entry, signed[line.id])
            assert entry["text_tr"] in staff_lines_tr(pack, values), entry  # as the cloud staff view
            assert entry["item_ids"] and set(entry["item_ids"]) <= set(values), entry
            # Nothing that is not signed: every d_* entry is a line of the pack, in pack order, once each.
            ds = [x for x in lines if str(x.get("rule_id") or "").startswith("d_")]
            assert all(x["rule_id"] in signed and x["text_tr"].startswith(signed[x["rule_id"]]) for x in ds)
            ids = [x["rule_id"] for x in ds]
            assert ids == sorted(ids, key=order.index) and len(ids) == len(set(ids)), ids
            texts = [x["text_tr"] for x in lines]
            assert len(texts) == len(set(texts)), texts
            # Never a level, never red: the red column is the red sources' alone.
            sources = previsit.red_sources(pack, values, WRITTEN_AT)
            assert found["red"]["value"] is bool(sources), (found["red"], sources)
            assert found["clinicalSeverity"] == ("red" if sources else "non_red")
            assert not any("level" in x or "severity" in x for x in lines), lines
            assert not LEVEL_WORDS.search(json.dumps(lines, ensure_ascii=False)), lines
            # The page shows it in its own non-red "Dikkat" block.
            html = previsit_html._doctor_attention(found)
            assert f'data-rule="{line.id}"' in html and 'data-block="doctor_attention"' in html, html
            assert "var(--red)" not in html, html


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_no_d_line_without_its_answers_and_the_red_column_is_unchanged(dept: str) -> None:
    pack = REGISTRY.pack(dept)
    assert previsit.attention_lines(pack, {}) == []
    found = _content(pack, {})
    assert not [x for x in found.get("staff_lines") or [] if str(x.get("rule_id") or "").startswith("d_")]
    assert previsit_html._doctor_attention(found) == ""
    for line in pack.staff_lines:
        for values in _ways(line.when):
            # One answer short of the line (each item it read set to "no"/removed): the line is gone, and
            # the red value is what the red rules say with or without the line.
            for item in values:
                short = {k: v for k, v in values.items() if k != item}
                assert line.id not in [x["rule_id"] for x in previsit.attention_lines(pack, short)]
                content = _content(pack, short)
                assert content["red"]["value"] is bool(previsit.red_sources(pack, short, WRITTEN_AT))


def test_the_yanitlanmadi_lines_and_the_d_lines_are_both_written_once() -> None:
    """A red flag left unknown and a held ``d_*`` line: the "Yanıtlanmadı" line first, then the signed
    attention lines, each once."""
    pack = REGISTRY.pack("ortopedi")
    values = {"recent_injury": "yes", "pain_location": "hip", "cannot_bear_weight": "hic"}
    unknown = dict.fromkeys(sorted(previsit.unknown_is_unanswered(pack))[:1], "unknown")
    lines = previsit.row_staff_lines(pack, {**values, **unknown})
    texts = [x["text_tr"] for x in lines]
    assert texts.count(HIP) == 1 and len(texts) == len(set(texts)), texts
    assert lines[-1] == {
        "rule_id": "d_fall_hip_no_weight",
        "item_ids": ["pain_location", "recent_injury", "cannot_bear_weight"],  # pack order
        "text_tr": HIP,
    }, lines
    if unknown:
        assert texts[0].startswith("Yanıtlanmadı: "), texts


# ── 2. The pod visits ────────────────────────────────────────────────────────────────────────────────


def _answers(values: dict[str, Any], seen: list[str]) -> acceptance.Answer:
    """The visit's own answers: ``values`` where the question is one of them, "no" (or the first option)
    to everything else."""

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        seen.append(q["item_id"])
        if skip:
            return {**body_of(q, None), "skipped": True}
        if q["item_id"] in values:
            value = values[q["item_id"]]
            return body_of(q, value, value if q["kind"] == "free_text" else None)
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    return answer


def _d_lines(found: dict[str, Any]) -> list[dict[str, Any]]:
    return [x for x in found.get("staff_lines") or [] if str(x.get("rule_id") or "").startswith("d_")]


@pytest.mark.integration
async def test_an_elderly_fall_with_hip_pain_and_no_weight_writes_the_signed_line(pod_factory) -> None:
    """The pod smoke's elderly_fall_no_weight: ortopedi, 82 F, a fall, hip pain, "hiç basamıyorum".
    Revision 38 (owner decision 201) made it RED by its own signed rule ``r_fall_hip_cannot_bear``: the row
    is red with that rule as its red reason, and still carries ``d_fall_hip_no_weight`` with its signed
    text, unchanged and with no level (a red row keeps the doctor-attention line); its page shows it."""
    complaint = "Dün evde düştüm, sağ kalçam çok ağrıyor, üstüne hiç basamıyorum."

    def span(words: str) -> list[dict[str, int]]:
        return [{"start": complaint.index(words), "end": complaint.index(words) + len(words)}]

    # The stub model's reading of the story (as on the pod): the fall, the hip and the weight bearing are
    # told facts, confirmed by the patient at the told checks and the end check before they count.
    inference = PodInference()
    inference.extract_facts = [
        {"item_id": "recent_injury", "value": "yes", "spans": span("düştüm")},
        {"item_id": "pain_location", "value": "hip", "spans": span("sağ kalçam")},
        {"item_id": "cannot_bear_weight", "value": "hic", "spans": span("hiç basamıyorum")},
    ]
    one = case(IdentityGenerator(seed=23121), "ortopedi", age=82, sex="F")
    pod = pod_factory(one, inference=inference)
    seen: list[str] = []
    values = {"recent_injury": "yes", "pain_location": "hip", "cannot_bear_weight": "hic"}
    sid, code = await visit(pod, one.person.tc, _answers(values, seen), complaint=complaint)
    assert code == "done" and sid is not None, code
    row = await pod.row(one.person.tc)
    found = extras(row)
    lines = _d_lines(found)
    assert len(lines) == 1, (lines, seen, found.get("staff_lines"))
    (entry,) = lines
    assert entry["rule_id"] == "d_fall_hip_no_weight" and entry["text_tr"] == HIP, entry
    assert "cannot_bear_weight" in entry["item_ids"], entry
    assert set(entry) == {"rule_id", "item_ids", "text_tr"}, entry  # never a level
    # Revision 38, decision 201: RED by the signed r_fall_hip_cannot_bear, the row's only red reason here; the
    # d_* line is no red source.
    rules = {str(s.get("rule_id") or "") for s in found["red"]["sources"]}
    assert "r_fall_hip_cannot_bear" in rules, found["red"]
    assert not any(r.startswith("d_") for r in rules), rules
    assert row["red"] is True and found["red"]["value"] is True and found["clinicalSeverity"] == "red"
    assert row["clinical_severity"] == "red" and await projection(pod, sid) == RED
    html = row["html"]
    band = html.index('data-block="doctor_attention"')
    assert HIP in html[band:] and band < html.index("<main>") and 'data-red="true"' in html


@pytest.mark.integration
async def test_a_blood_thinner_with_a_head_strike_writes_the_signed_line_beside_the_red(pod_factory) -> None:
    one = case(IdentityGenerator(seed=23122), "ortopedi", age=74, sex="M")
    pod = pod_factory(one)
    seen: list[str] = []
    # The blood thinner is derived from the medicine named (signed lexicon: Coumadin is varfarin).
    values = {
        "recent_injury": "yes",
        "fall_head_strike": "yes",
        "current_medicines": "yes",
        "medicine_list": "Coumadin",
    }
    complaint = "Düştüm, başımı çarptım. Kan sulandırıcı kullanıyorum."
    sid, code = await visit(pod, one.person.tc, _answers(values, seen), complaint=complaint)
    assert code == "done" and sid is not None, code
    row = await pod.row(one.person.tc)
    found = extras(row)
    entries = {x["rule_id"]: x for x in _d_lines(found)}
    assert "d_anticoag_head_strike" in entries, (entries, seen, found["red"])
    assert entries["d_anticoag_head_strike"]["text_tr"] == ANTICOAG, entries
    # The red is the RED rule's, as without the line.
    rules = {s["rule_id"] for s in found["red"]["sources"]}
    assert "r_anticoag_head_strike" in rules and row["red"] is True and found["clinicalSeverity"] == "red"
    assert not any(str(s.get("rule_id") or "").startswith("d_") for s in found["red"]["sources"]), rules
    assert await projection(pod, sid) == RED
    assert ANTICOAG in row["html"]


@pytest.mark.integration
async def test_the_all_no_visit_has_no_attention_line(pod_factory) -> None:
    one = case(IdentityGenerator(seed=23123), "ortopedi", age=60, sex="F")
    pod = pod_factory(one)
    seen: list[str] = []
    sid, code = await visit(pod, one.person.tc, _answers({}, seen))
    assert code == "done" and sid is not None, code
    row = await pod.row(one.person.tc)
    assert _d_lines(extras(row)) == [] and 'data-block="doctor_attention"' not in row["html"]


def test_a_red_row_carries_a_told_in_red_line_with_the_signed_unconfirmed_mark() -> None:
    """MED-DIRECTOR (2026-12-23): a RED visit stops before the told facts are confirmed, so a ``told_in_red``
    line that holds only with a told value is in the red row as the staff view writes it, "(doğrulanmadı:
    <signed labels>)". A non-red row never reads a told value."""
    pack = REGISTRY.pack("ortopedi")
    # Red by r_anticoag_head_strike; the head strike is the injury, the hip confirmed, the weight told.
    values = {"on_blood_thinner": "yes", "fall_head_strike": "yes", "pain_location": "hip"}
    told = {"cannot_bear_weight": "hic"}
    assert previsit.red_sources(pack, values, WRITTEN_AT)
    lines = {x["rule_id"]: x for x in previsit.row_staff_lines(pack, values, told, red=True)}
    hip = lines["d_fall_hip_no_weight"]
    label = pack.items["cannot_bear_weight"].label_tr
    assert hip["text_tr"] == f"{HIP} (doğrulanmadı: {label})", hip
    assert hip["text_tr"] in staff_lines_tr(pack, values, told, red=True)  # as the staff view
    assert "cannot_bear_weight" in hip["item_ids"], hip
    assert lines["d_anticoag_head_strike"]["text_tr"] == ANTICOAG
    # Not red: a told value never completes a line.
    plain = {"fall_head_strike": "yes", "pain_location": "hip"}
    assert "d_fall_hip_no_weight" not in [
        x.get("rule_id") for x in previsit.row_staff_lines(pack, plain, told)
    ]
    # A told "no" or "unknown" never adds a line, even in red.
    for nope in ("no", "unknown"):
        got = previsit.row_staff_lines(pack, values, {"cannot_bear_weight": nope}, red=True)
        assert "d_fall_hip_no_weight" not in [x.get("rule_id") for x in got], got


@pytest.mark.parametrize("status", ["unknown", "skipped", "not_asked", "told_unconfirmed"])
def test_a_red_flag_that_ends_without_an_answer_writes_its_signed_unanswered_line(status: str) -> None:
    """Decision 145, P0 from the pod evaluation (#271): a bleeding-only kadın doğum visit whose red flag
    ``preg_vaginal_bleeding`` ends without a confirmed answer (a reading held back, "Bilmiyorum", skipped, or
    the visit cut) is non-red with the signed "Yanıtlanmadı" line in the row, once."""
    pack = REGISTRY.pack("kadin_dogum")
    item = "preg_vaginal_bleeding"
    label = pack.items[item].label_tr
    values = {item: "unknown"} if status == "unknown" else {}
    rows = [{"item_id": item, "label_tr": label, "status": status}]
    if status == "told_unconfirmed":
        rows[0]["value_tr"] = "Evet"
    build = type("B", (), {"content": {EXTRAS_KEY: {}}})()
    found = previsit.content(
        build,
        pack=pack,
        language="tr",
        written_at=WRITTEN_AT,
        rows=rows,
        red=previsit.red_sources(pack, values, WRITTEN_AT),
        staff_lines=previsit.row_staff_lines(pack, values, rows=rows),
    )[EXTRAS_KEY]
    want = f"Yanıtlanmadı: {label} (bilinmiyor)"
    assert [x["text_tr"] for x in found["staff_lines"]] == [want], found["staff_lines"]
    assert found["staff_lines"][0]["item_ids"] == [item]
    assert found["red"]["value"] is False and found["clinicalSeverity"] == "non_red"


def test_every_red_flag_of_every_pack_left_open_is_named_once() -> None:
    """The same net for every red flag of every pack, those no signed rule names included (the signed
    ``y_red_flag_unknown`` note); a question that is no red flag is never named; nothing turns red."""
    for dept in DEPARTMENTS:
        pack = REGISTRY.pack(dept)
        flags = [i for i, it in pack.items.items() if it.red_flag]
        rows = [{"item_id": i, "label_tr": pack.items[i].label_tr, "status": "skipped"} for i in pack.items]
        lines = previsit.row_staff_lines(pack, {}, rows=rows)
        named = [i for x in lines for i in x["item_ids"]]
        assert sorted(named) == sorted(flags) and len(named) == len(set(named)), (dept, lines)
        assert all(x["text_tr"].startswith(("Yanıtlanmadı: ", "Kafa içi basınç")) for x in lines), lines
        assert not previsit.red_sources(pack, {}, WRITTEN_AT)


# ── 3. The medicine checks (kit 3e.1) ───────────────────────────────────────────────────────────────

#: The signed penicillin-group check as the staff summary shows it (test_medicine_clarify_api).
PENICILLIN = (
    "Doktor dikkatine: penisilin grubu alerjisi bildirildi (penisilin); kullandığı ilaç aynı grupta: Largopen"
)
PENICILLIN_ID = "medcheck_penicillin_penisilin_amoksisilin"
DRUG_ALLERGY_STORY = "Üç gündür boğazım ağrıyor, penisilin alerjim var."
LARGOPEN = [{"said": "Largopen", "name": "Largopen", "ingredient": "amoksisilin", "decision": "confirmed"}]
PENISILIN = [{"said": "penisilin", "name": "penisilin", "ingredient": "penisilin", "decision": "confirmed"}]


def _medcheck(found: dict[str, Any]) -> list[dict[str, Any]]:
    return [x for x in found.get("staff_lines") or [] if str(x.get("rule_id") or "").startswith("medcheck_")]


def test_a_medicine_check_follows_the_d_lines_once_and_leaves_the_red_column_alone() -> None:
    """``row_staff_lines`` puts the medicine checks after the signed ``d_*`` lines, as they are, each once
    (by id and by text); the content's red and ``clinicalSeverity`` are what they are without them, and
    the row's schema takes the ``medcheck_*`` id."""
    pack = REGISTRY.pack("ortopedi")
    values = {"recent_injury": "yes", "pain_location": "hip", "cannot_bear_weight": "hic"}
    check = {"rule_id": PENICILLIN_ID, "item_ids": ["allergy_list", "medicine_list"], "text_tr": PENICILLIN}
    lines = previsit.row_staff_lines(pack, values, medicine_checks=[check, dict(check)])
    assert [x["rule_id"] for x in lines] == ["d_fall_hip_no_weight", PENICILLIN_ID], lines
    assert lines[-1] == check
    build = type("B", (), {"content": {EXTRAS_KEY: {}}})()
    sources = previsit.red_sources(pack, values, WRITTEN_AT)
    found = {
        with_check: previsit.content(
            build,
            pack=pack,
            language="tr",
            written_at=WRITTEN_AT,
            red=sources,
            staff_lines=previsit.row_staff_lines(pack, values, medicine_checks=[check] if with_check else ()),
        )[EXTRAS_KEY]
        for with_check in (False, True)
    }
    assert found[True]["red"] == found[False]["red"]
    assert found[True]["clinicalSeverity"] == found[False]["clinicalSeverity"]
    assert _medcheck(found[True]) == [check] and _medcheck(found[False]) == []
    assert not LEVEL_WORDS.search(json.dumps(_medcheck(found[True]), ensure_ascii=False))
    html = previsit_html._doctor_attention(found[True])
    assert f'data-rule="{PENICILLIN_ID}"' in html and "var(--red)" not in html, html
    from onvizit_protocols.form_schema import EXTRAS_SCHEMA

    pattern = EXTRAS_SCHEMA["properties"]["staff_lines"]["items"]["properties"]["rule_id"]["pattern"]
    assert re.fullmatch(pattern, PENICILLIN_ID) and re.fullmatch(pattern, "d_fall_hip_no_weight")


def _lists_answers(
    values: dict[str, Any], lists: dict[str, tuple[str, list[dict[str, Any]]]], seen: list[str]
):
    plain = _answers(values, seen)

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        if q["item_id"] in lists and not skip:
            seen.append(q["item_id"])
            words, entries = lists[q["item_id"]]
            return {**body_of(q, words, words), "entries": entries}
        return plain(booth, s, q, skip)

    return answer


async def _drug_allergy_visit(
    pod_factory, seed: int, lists: dict[str, Any], values: dict[str, Any], story: str
):
    one = case(IdentityGenerator(seed=seed), "dahiliye", age=41, sex="F")
    pod = pod_factory(one, inference=PodInference(ranker_enabled=False))  # the ranker off, as on the pod
    seen: list[str] = []
    sid, code = await visit(pod, one.person.tc, _lists_answers(values, lists, seen), complaint=story)
    assert code == "done" and sid is not None, (code, seen)
    return pod, one, sid, seen


@pytest.mark.integration
async def test_a_penicillin_allergy_with_largopen_writes_the_medicine_check_in_the_row(
    pod_factory, staff_headers
) -> None:
    """The pod smoke's drug_allergy_penicillin: dahiliye, 41 F, "Üç gündür boğazım ağrıyor, penisilin alerjim
    var.", Largopen (amoksisilin) confirmed. The row's ``staff_lines`` carries the penicillin-group check
    once, with its id, its items and exactly the text the staff summary shows, no level; the red column and
    ``clinicalSeverity`` are the red sources' alone (the reaction red flag answered no: non-red)."""
    values = {"current_medicines": "yes", "allergies": "yes"}
    lists = {"medicine_list": ("Largopen", LARGOPEN), "allergy_list": ("penisilin", PENISILIN)}
    pod, one, sid, seen = await _drug_allergy_visit(pod_factory, 23125, lists, values, DRUG_ALLERGY_STORY)
    assert "medicine_list" in seen, seen
    row = await pod.row(one.person.tc)
    found = extras(row)
    assert _medcheck(found) == [
        {"rule_id": PENICILLIN_ID, "item_ids": ["allergy_list", "medicine_list"], "text_tr": PENICILLIN}
    ], (found.get("staff_lines"), seen)
    lines = found["staff_lines"]
    assert [x["text_tr"] for x in lines].count(PENICILLIN) == 1, lines
    ids = [str(x.get("rule_id") or "") for x in lines]
    assert all(not i.startswith(("d_", "model_story_")) for i in ids[ids.index(PENICILLIN_ID) + 1 :]), ids
    assert all(not i.startswith("medcheck_") for i in ids[: ids.index(PENICILLIN_ID)]), ids
    # The same text the staff summary shows (handoff prompts, code medicine_check).
    r = await pod.client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    prompts = r.json()["handoff"]["prompts"]
    assert [p["text_tr"] for p in prompts if p["code"] == "medicine_check"] == [PENICILLIN], prompts
    # Never a level, never red: no reaction red flag was answered yes, so the visit is non-red.
    assert not any("medcheck" in str(s.get("rule_id") or "") for s in found["red"]["sources"]), found["red"]
    assert row["red"] is False and found["red"]["value"] is False and found["clinicalSeverity"] == "non_red"
    assert row["clinical_severity"] == "non_red" and await projection(pod, sid) == NON_RED
    assert not LEVEL_WORDS.search(json.dumps(_medcheck(found), ensure_ascii=False))
    html = row["html"]
    band = html.index('data-block="doctor_attention"')
    assert PENICILLIN in html[band:] and band < html.index("<main>") and 'data-red="true"' not in html


@pytest.mark.integration
async def test_the_same_visit_without_the_allergy_has_no_medicine_check(pod_factory, staff_headers) -> None:
    """Largopen confirmed, no allergy: no clash, so neither the staff summary nor the row has the line."""
    lists = {"medicine_list": ("Largopen", LARGOPEN)}
    story = "Üç gündür boğazım ağrıyor."
    pod, one, sid, seen = await _drug_allergy_visit(
        pod_factory, 23126, lists, {"current_medicines": "yes"}, story
    )
    assert "medicine_list" in seen, seen
    row = await pod.row(one.person.tc)
    found = extras(row)
    assert _medcheck(found) == [] and "penisilin grubu" not in row["content_json"], found.get("staff_lines")
    r = await pod.client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    assert not [p for p in r.json()["handoff"]["prompts"] if p["code"] == "medicine_check"]
    assert 'data-rule="medcheck_' not in row["html"]
