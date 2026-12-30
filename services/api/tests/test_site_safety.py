"""The first sample-patient test on the hospital server (made-up patients, 2026-12-22), replayed through the
very client the pod's go-live check drives (``onvizitctl acceptance``: ``onvizit_ctl.acceptance.interview``)
against the pod's booth API, with the real engine, the signed packs and the stand-in appointment server.

1. RED: a signed RED rule held by an answer is red in ``session_projection`` (``clinical_severity``, the
   worklist, the ops dashboard's red count) in the transaction of that answer, latched like the row's red
   column; the row, its page and the projection agree. The pod has no triage level (owner, 2026-12-22:
   clinical severity is red or non-red).
2. "Bilmiyorum" to a red flag, typed (read by the interpret endpoint) or tapped, is marked at once
   (``unknown_marks``), listed under ``_onvizit.unanswered`` with ``unknown`` and named in the signed
   "Yanıtlanmadı" staff line, in every pack that has the rule; non-red unless the site sets
   ``triage.unknown_red_flag`` to ``red``.
3. A red flag told in the story ("balgamımda kan var") is a told fact asked at once as the signed red-flag
   question, by the model's reading (the stub model's facts) and by the rules alone; RED on "yes". Never an
   answer by itself.
4. A paediatric acceptance patient made with ``--age``/``--sex`` runs as a child's visit: a parent answers.

Every identity is generated at run time; the tests compare codes, booleans and labels."""

from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import re
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from onvizit_ctl import acceptance
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry, SessionEngine, previsit

from onvizit_api import eventstore, ops_service
from onvizit_api.cli import admin_main
from tests.pod import PACKS, Pod, PodInference, case, safe_value

pytestmark = pytest.mark.integration

REGISTRY = PackRegistry.load(PACKS)
#: ``session_projection`` on the pod: the clinical severity, two values; no triage level (owner, 2026-12-22).
RED = {"clinical_severity": "red", "red": True, "triage_level": None}
NON_RED = {"clinical_severity": "non_red", "red": False, "triage_level": None}
UNKNOWN_RULE = "y_red_flag_unknown"


@dataclasses.dataclass
class AsgiBooth(acceptance.Booth):
    """The go-live client speaking to the pod under test: each call goes through the pod's HTTP client on
    the test's event loop (the client itself runs in a worker thread, as it blocks)."""

    pod: Any = None
    loop: Any = None
    #: Every response body the booth was given, as text (what the kiosk shows and reads).
    seen: list[str] = dataclasses.field(default_factory=list)

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        coro = self.pod.client.request(method, "/api/v1" + path, json=body)
        r = asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout=120)
        self.seen.append(r.text)
        try:
            return r.status_code, r.json() if r.content else None
        except ValueError:
            return r.status_code, None

    def run(self, coro: Any) -> Any:
        """A coroutine of the test (a database read) from inside an answer policy."""
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout=60)


class Stop(Exception):
    """Raised by an answer policy to end the scripted visit where the test has seen enough."""


async def visit(
    pod: Pod,
    tc: str,
    answer: acceptance.Answer,
    complaint: str = acceptance.COMPLAINT,
    booth_seen: list[str] | None = None,
) -> tuple[str | None, str]:
    booth = AsgiBooth(base="", pod=pod, loop=asyncio.get_running_loop())
    found = await asyncio.to_thread(acceptance.interview, booth, tc, answer, complaint)
    await pod.settle()
    if booth_seen is not None:
        booth_seen.extend(booth.seen)
    return found


def body_of(q: dict[str, Any], value: Any, text: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"item_id": q["item_id"], "mode": "typed", "skipped": False, "value": value}
    body["client_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    if text is not None:
        body["text"] = text
    return body


def typed(booth: acceptance.Booth, s: str, q: dict[str, Any], words: str) -> dict[str, Any]:
    """The kiosk's typed reply: the words read by the interpret endpoint, the reading sent back with them."""
    status, read = booth.call("POST", f"{s}/answers/{q['item_id']}/interpret", {"text": words})
    assert status == 200, read
    first = read["candidates"][0]
    return body_of(q, first["code"] if first.get("value") is None else first["value"], words)


def policy(
    yes: frozenset[str] = frozenset(),
    unknown: Callable[[dict[str, Any]], bool] = lambda q: False,
    how: str = "button",
    seen: list[str] | None = None,
    after: Callable[[acceptance.Booth, str, dict[str, Any]], None] | None = None,
) -> acceptance.Answer:
    """The site test's own answers: "yes" to ``yes``, "Bilmiyorum" (``how``: tapped or typed) where
    ``unknown`` says, "no" (or the first option, the lowest number) to everything else."""

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        if after is not None:
            after(booth, s, q)
        if seen is not None:
            seen.append(q["item_id"])
        if skip:
            return {**body_of(q, None), "skipped": True}
        if q["item_id"] in yes:
            return typed(booth, s, q, "Evet") if how == "typed" else body_of(q, "yes")
        if unknown(q):
            return typed(booth, s, q, "Bilmiyorum") if how == "typed" else body_of(q, "unknown")
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    return answer


async def projection(pod: Pod, sid: str) -> dict[str, Any]:
    (row,) = await pod.fetch(
        "SELECT clinical_severity, red, triage_level FROM session_projection WHERE session_id = $1::uuid",
        sid,
    )
    return dict(row)


async def dashboard_red(pod: Pod) -> list[dict[str, Any]]:
    async with pod.services.sessionmaker() as db:
        return await ops_service.red_events(db, "day")


def extras(row: Any) -> dict[str, Any]:
    return json.loads(row["content_json"])["_onvizit"]


async def staff_triage(pod: Pod, sid: str) -> dict[str, Any]:
    """The engine's staff level of the session, replayed from its log as the API replays it."""
    async with pod.services.sessionmaker() as db:
        events = await eventstore.load(db, uuid.UUID(sid))
    state = pod.services.engine.replay(
        [e.as_engine_dict() for e in events if e.type not in eventstore.API_ONLY_EVENTS]
    )
    return dict(state.staff_triage or {})


# ── 1. RED and YELLOW: the projection, the dashboard and the row agree ──────────────────────────────────


async def test_red_is_in_the_projection_with_the_answer_and_agrees_with_the_row(pod_factory, capsys) -> None:
    """Visit 1b of the site test: dahiliye, "yes" to blood in vomit or stool and to ongoing bleeding."""
    one = case(IdentityGenerator(seed=22121), "dahiliye", age=58, sex="M")
    pod = pod_factory(one)
    red_items = frozenset({"blood_vomit_stool", "severe_bleeding"})
    at_once: list[tuple[dict[str, Any], bool]] = []
    seen: list[str] = []

    def check(booth: acceptance.Booth, s: str, q: dict[str, Any]) -> None:
        # The question after the first red answer: that answer's transaction is committed. The projection
        # is RED and the row red already, before anything else is asked.
        if not at_once and any(i in seen for i in red_items):
            sid = s.rsplit("/", 1)[1]
            row = booth.run(pod.row(one.person.tc))  # type: ignore[attr-defined]
            at_once.append((booth.run(projection(pod, sid)), row["red"]))  # type: ignore[attr-defined]

    sid, code = await visit(pod, one.person.tc, policy(yes=red_items, seen=seen, after=check))
    assert code == "done" and sid is not None, code
    assert at_once == [(RED, True)], at_once
    row = await pod.row(one.person.tc)
    red = extras(row)["red"]
    rules = {s["rule_id"] for s in red["sources"]}
    assert row["red"] is True and red["value"] is True and "r_blood_vomit_stool" in rules, red
    assert 'data-red="true"' in row["html"]
    assert row["clinical_severity"] == "red" and extras(row)["clinicalSeverity"] == "red"
    assert await projection(pod, sid) == RED
    level = await staff_triage(pod, sid)
    assert level["clinical_severity"] == "red" and rules <= set(level["rules_fired"]), level
    assert {"department": "dahiliye", "sessions": 1, "clinicalSeverity": "red"} in await dashboard_red(pod)
    # The same count from the shell (`onvizitctl ops red --since 24h`), with no caller token.
    url = pod.services.settings.database_url
    capsys.readouterr()
    assert await asyncio.to_thread(admin_main, ["ops", "red", "--since", "24h", "--database-url", url]) == 0
    printed = capsys.readouterr().out
    assert "dahiliye" in printed and "red sessions since 24h: 1" in printed, printed
    assert await asyncio.to_thread(admin_main, ["ops", "red", "--since", "soon", "--database-url", url]) == 2
    # Each red source names its item, the signed label and the answer in the pack's words.
    for source in red["sources"]:
        assert source["item_id"] and source["label"] and source["answer"] == "Evet", source


def scripted(values: dict[str, Any], seen: list[str]) -> acceptance.Answer:
    """The site test's answers with the given values for the named items (a persona's replies)."""
    base = policy(seen=seen)

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        if not skip and q["item_id"] in values:
            seen.append(q["item_id"])
            return body_of(q, values[q["item_id"]])
        return base(booth, s, q, skip)

    return answer


#: The two personas the pod's rounds 51 to 54 missed (kit 3c), RED since pack revision 33 (decision 160,
#: on-site round 4), on the hospital line with revision 38 (decision 201).
ROUND4 = [
    (
        "uroloji",
        48,
        "M",
        "Sağ yanımda çok şiddetli bir ağrı var, ateşim ve titremem de var.",
        {"fever_present": "yes", "chills": "yes", "pain_sites": ["sag_yan"]},
        "r_uro_fever_colic",
    ),
    (
        "ortopedi",
        82,
        "F",
        "Dün evde düştüm, kalçam çok ağrıyor, üstüne hiç basamıyorum.",
        {
            "recent_injury": "yes",
            "cannot_bear_weight": "hic",
            "pain_location": "hip",
            "pain_sites": ["sag_kalca"],
        },
        "r_fall_hip_cannot_bear",
    ),
]


@pytest.mark.parametrize(("dept", "age", "sex", "complaint", "values", "rule"), ROUND4)
async def test_round_4_colic_with_fever_and_an_elderly_fall_are_red(
    pod_factory, dept: str, age: int, sex: str, complaint: str, values: dict[str, Any], rule: str
) -> None:
    one = case(IdentityGenerator(seed=22140 + age), dept, age=age, sex=sex)
    pod = pod_factory(one)
    seen: list[str] = []
    sid, code = await visit(pod, one.person.tc, scripted(values, seen), complaint=complaint)
    assert code == "done" and sid is not None, (code, seen)
    row = await pod.row(one.person.tc)
    red = extras(row)["red"]
    rules = {src["rule_id"] for src in red["sources"]}
    assert row["red"] is True and rule in rules, (seen, red)
    assert await projection(pod, sid) == RED
    level = await staff_triage(pod, sid)
    assert level["clinical_severity"] == "red" and rule in level["rules_fired"], level


async def test_red_stays_in_the_projection_after_a_correction(pod_factory) -> None:
    """Latched like the row: the red answer corrected to "no" right after takes nothing back."""
    one = case(IdentityGenerator(seed=22128), "dahiliye", age=58, sex="M")
    pod = pod_factory(one)
    after: list[dict[str, Any]] = []

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        sid = s.rsplit("/", 1)[1]
        if after:
            fix = {"value": "no", "mode": "typed", "client_ts": "fix"}
            status, _ = booth.call("PUT", f"{s}/answers/blood_vomit_stool", fix)
            assert status == 200, status
            after.append(booth.run(projection(pod, sid)))  # type: ignore[attr-defined]
            raise Stop(sid)
        if q["item_id"] == "blood_vomit_stool":
            after.append({})
            return body_of(q, "yes")
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    with pytest.raises(Stop) as stop:
        await visit(pod, one.person.tc, answer)
    sid = str(stop.value)
    assert after[-1] == RED, after
    assert (await pod.row(one.person.tc))["red"] is True
    assert (await staff_triage(pod, sid))["clinical_severity"] == "red"


async def test_the_all_no_visit_is_green_everywhere(pod_factory) -> None:
    one = case(IdentityGenerator(seed=22122), "dahiliye", age=58, sex="M")
    pod = pod_factory(one)
    sid, code = await visit(pod, one.person.tc, policy())
    assert code == "done" and sid is not None, code
    row = await pod.row(one.person.tc)
    assert row["red"] is False and extras(row)["red"]["value"] is False
    assert row["clinical_severity"] == "non_red" and extras(row)["clinicalSeverity"] == "non_red"
    assert await projection(pod, sid) == NON_RED
    assert await dashboard_red(pod) == []
    assert not [u for u in extras(row)["unanswered"] if u["status"] == "unknown"]
    assert "staff_lines" not in extras(row)


# ── 2. "Bilmiyorum" to the red flags ────────────────────────────────────────────────────────────────────


def _unknown_leaves(p: Any) -> list[str]:
    if p.item is not None:
        return [p.item] if p.eq == "unknown" else []
    return [i for c in (*(p.all_ or ()), *(p.any_ or ())) for i in _unknown_leaves(c)]


def _rule_items(dept: str) -> list[str]:
    rule = next(r for r in REGISTRY.pack(dept).yellow_rules if r.id == UNKNOWN_RULE)
    return list(dict.fromkeys(_unknown_leaves(rule.when)))


def _opening(p: Any) -> list[tuple[str, Any]]:
    """(item, value) that make a trigger predicate hold: an ``eq``, the first of an ``in`` list, the code a
    ``contains`` names (as a list: a multi-choice answer), or a number that meets a ``gte`` / ``gt``
    threshold (an age gate: ``_age``)."""
    if p.item is not None:
        if p.contains is not None:
            return [(p.item, [p.contains])]
        if p.gte is not None or p.gt is not None:
            n = p.gte.value if p.gte is not None else p.gt.value + 1
            return [(p.item, int(n) if float(n).is_integer() else n)]
        value = p.eq if p.eq is not None else (p.in_[0] if p.in_ else None)
        return [(p.item, value)] if value is not None else []
    return [x for c in (*(p.all_ or ()), *(p.any_ or ())) for x in _opening(c)]


def _gates(dept: str) -> dict[str, Any]:
    """The answers that open the modules of the rule's red flags (the fever before the fever signs, the
    pregnancy before the obstetric warnings), none of them a red flag."""
    pack = REGISTRY.pack(dept)
    out: dict[str, Any] = {}
    for item_id in _rule_items(dept):
        item = pack.items[item_id]
        for t in pack.triggers:
            if item_id in t.activate_items or (item.module and item.module in t.activate_modules):
                for gate, value in _opening(t.when):
                    if gate in pack.items and not pack.items[gate].red_flag:
                        out.setdefault(gate, value)
    return out


def _age(dept: str, default: int = 40) -> int:
    """The case's age: 40, or older when a rule's red flag opens only from an age (romatoloji's giant-cell
    arteritis signs behind ``t_ha_ddx_over_50``: a headache and ``age_years >= 50``)."""
    age = _gates(dept).get("age_years")
    return max(default, int(age)) if isinstance(age, (int, float)) else default


PACKS_WITH_RULE = sorted(
    d.code
    for d in REGISTRY.departments()
    if any(r.id == UNKNOWN_RULE for r in REGISTRY.pack(d.code).yellow_rules)
)


#: The booth's flags as the hospital pod runs them (``onvizitctl env api`` sets none: the api's defaults,
#: and the ranker lanes off in the speech service, ``lane_disabled``), and as the cloud sim pod of rounds
#: 25–30 ran them (decision model and rank planner on). The signed rules hold under both.
PROFILES = {
    "pod": {"decision_model": False, "rank_planner": False, "med_clarify": True},
    "simpod": {"decision_model": True, "rank_planner": True, "med_clarify": True},
}


@pytest.mark.parametrize(("how", "profile"), [("typed", "pod"), ("button", "pod"), ("typed", "simpod")])
async def test_bilmiyorum_to_every_t0_yes_no_is_listed_and_named_and_non_red(
    pod_factory, how: str, profile: str
) -> None:
    """Visit 2c of the site test: gogus_hastaliklari, "Bilmiyorum" to every T0 yes/no question (resting
    breathlessness and coughing blood among them). Signed revision 29 S2: YELLOW and the staff line
    "Yanıtlanmadı: {yanitlar}", on the pod's own flags as much as on the sim pod's."""
    seed = {"typed": 22123, "button": 22124}[how] + (10 if profile == "simpod" else 0)
    one = case(IdentityGenerator(seed=seed), "gogus_hastaliklari", age=50)
    inference = PodInference(rank_status=503, rank_plan_status=503) if profile == "pod" else PodInference()
    pod = pod_factory(one, inference=inference, **PROFILES[profile])
    flags = pod.services.settings
    assert flags.deployment == "onprem"
    assert {k: getattr(flags, k) for k in PROFILES[profile]} == PROFILES[profile]
    if profile == "pod":
        from onvizit_api.config import Settings

        assert {k: Settings.model_fields[k].default for k in PROFILES["pod"]} == PROFILES["pod"]
    seen: list[str] = []
    t0 = lambda q: q["kind"] == "yes_no" and q.get("tier") == "T0"  # noqa: E731
    sid, code = await visit(pod, one.person.tc, policy(unknown=t0, how=how, seen=seen))
    assert code == "done" and sid is not None, code
    asked_unknown = [i for i in _rule_items("gogus_hastaliklari") if i in seen]
    assert {"coughing_blood", "breathless_at_rest"} <= set(asked_unknown), seen
    recorded = await pod.fetch(
        "SELECT payload->>'item_id' AS item, payload->>'value' AS value FROM events"
        " WHERE session_id = $1::uuid AND type = 'answer_recorded'",
        sid,
    )
    values = {r["item"]: r["value"] for r in recorded}
    assert all(values[i] == "unknown" for i in asked_unknown), values
    # The projection, the engine's staff level and the row agree: YELLOW for an unanswered red flag, no red.
    assert await projection(pod, sid) == NON_RED
    level = await staff_triage(pod, sid)
    assert level["clinical_severity"] == "non_red" and UNKNOWN_RULE in level["unknown_rules"], level
    assert level["rules_fired"] == [], level
    row = await pod.row(one.person.tc)
    found = extras(row)
    assert row["red"] is False and found["red"]["value"] is False and 'data-red="true"' not in row["html"]
    listed = {u["item_id"]: u for u in found["unanswered"] if u["status"] == "unknown"}
    pack = REGISTRY.pack("gogus_hastaliklari")
    for item in asked_unknown:
        assert listed[item]["label_tr"] == pack.items[item].label_tr, (item, found["unanswered"])
    # One signed line, every unknown red flag named once (site retest k2c: the resting breathlessness
    # two rules read was named twice, under the allergy rule's id).
    (line,) = found["staff_lines"]
    assert line["text_tr"].startswith("Yanıtlanmadı: ") and "rule_id" not in line, line
    assert len(line["item_ids"]) == len(set(line["item_ids"])) and set(asked_unknown) <= set(line["item_ids"])
    for item in asked_unknown:
        assert line["text_tr"].count(f"{pack.items[item].label_tr} (bilinmiyor)") == 1, line
    assert await dashboard_red(pod) == []


async def test_the_site_switch_makes_an_unknown_red_flag_red(pod_factory) -> None:
    """``triage.unknown_red_flag = red``: the owner's one-line answer. A red flag left unknown makes the visit
    red at once (the row's column latched, an ``unknown_red_flag`` source naming the signed rule), the
    projection and the row's ``clinical_severity`` agree; the staff line and the ``unknown`` entry stay."""
    one = case(IdentityGenerator(seed=22140), "gogus_hastaliklari", age=50)
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    await pod.execute(
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('triage.unknown_red_flag', '\"red\"'::jsonb, 1, now(), 'test')"
    )
    seen: list[str] = []
    unknown = lambda q: q["item_id"] == "coughing_blood"  # noqa: E731
    sid, code = await visit(pod, one.person.tc, policy(unknown=unknown, seen=seen))
    assert code == "done" and sid is not None and "coughing_blood" in seen, (code, seen)
    assert await projection(pod, sid) == RED
    row = await pod.row(one.person.tc)
    found = extras(row)
    assert row["red"] is True and row["clinical_severity"] == "red" and found["clinicalSeverity"] == "red"
    kinds = {(s["kind"], s["rule_id"]) for s in found["red"]["sources"]}
    assert ("unknown_red_flag", UNKNOWN_RULE) in kinds, found["red"]
    assert 'data-red="true"' in row["html"]
    assert {"item_id": "coughing_blood", "label_tr": "Öksürükle kan gelmesi", "status": "unknown"} in found[
        "unanswered"
    ]
    assert any(x["text_tr"].startswith("Yanıtlanmadı: ") for x in found["staff_lines"])


@pytest.mark.parametrize("dept", PACKS_WITH_RULE)
async def test_bilmiyorum_typed_and_tapped_to_a_red_flag_is_marked_at_once_in_every_pack(
    pod_factory, dept: str
) -> None:
    """Every pack with ``y_red_flag_unknown``: the first red flag of the rule reached is answered by typing
    "Bilmiyorum", the second by tapping it. Both are recorded "unknown"; the rule is marked from the first,
    in that answer's transaction, and the visit stays non-red (the default of ``triage.unknown_red_flag``)."""
    sex = "F" if dept == "kadin_dogum" else "M"
    one = case(IdentityGenerator(seed=abs(hash(dept)) % 10_000), dept, age=_age(dept), sex=sex)
    pod = pod_factory(one)
    rule_items = set(_rule_items(dept))
    gates = _gates(dept)
    done: list[tuple[str, str]] = []
    levels: list[dict[str, Any]] = []

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        sid = s.rsplit("/", 1)[1]
        if done and not levels:
            levels.append(booth.run(staff_triage(pod, sid)))  # type: ignore[attr-defined]
        if len(done) == 2:
            raise Stop(sid)
        if q["item_id"] in rule_items and not skip:
            how = "typed" if not done else "button"
            done.append((q["item_id"], how))
            return typed(booth, s, q, "Bilmiyorum") if how == "typed" else body_of(q, "unknown")
        if q["item_id"] in gates and not skip:
            value = gates[q["item_id"]]
            multi = q["kind"] == "multi_choice" and not isinstance(value, list)
            return body_of(q, [value] if multi else value)
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    try:
        sid, code = await visit(pod, one.person.tc, answer)
    except Stop as stop:
        sid, code = str(stop), "stopped"
    assert done, (dept, code)
    recorded = await pod.fetch(
        "SELECT payload->>'item_id' AS item, payload->>'value' AS value FROM events"
        " WHERE session_id = $1::uuid AND type = 'answer_recorded'",
        sid,
    )
    values = {r["item"]: r["value"] for r in recorded}
    assert all(values[i] == "unknown" for i, _ in done), (dept, done, values)
    assert levels and UNKNOWN_RULE in levels[0]["unknown_rules"], (dept, levels)
    assert levels[0]["clinical_severity"] == "non_red", (dept, levels)
    assert await projection(pod, sid) == NON_RED


@pytest.mark.parametrize("dept", PACKS_WITH_RULE)
def test_every_red_flag_of_the_rule_left_unknown_is_listed_in_the_record(dept: str) -> None:
    """The record side for every pack and every red flag ``y_red_flag_unknown`` reads: listed under
    ``_onvizit.unanswered`` with ``unknown`` and its signed label; an unknown answer to another question is
    not."""
    pack = REGISTRY.pack(dept)
    listed = previsit.unknown_is_unanswered(pack)
    for item in _rule_items(dept):
        assert item in listed, (dept, item)
        rows = [{"item_id": item, "label_tr": pack.items[item].label_tr, "status": "unknown"}]
        content = _content(pack, rows)
        assert {"item_id": item, "label_tr": pack.items[item].label_tr, "status": "unknown"} in content[
            "unanswered"
        ]
        (line,) = previsit.unanswered_lines(pack, {item: "unknown"})
        assert line == {
            "item_ids": [item],
            "text_tr": f"Yanıtlanmadı: {pack.items[item].label_tr} (bilinmiyor)",
        }, line
    assert previsit.unanswered_lines(pack, {}) == []
    # Every red flag the rules read left unknown at once: one line, each named once.
    every = dict.fromkeys(_rule_items(dept), "unknown")
    lines = previsit.unanswered_lines(pack, every)
    named = [i for x in lines for i in x["item_ids"]]
    assert len(named) == len(set(named)) and set(every) <= set(named), (dept, lines)
    plain = next(
        i for i, it in pack.items.items() if not it.red_flag and it.kind == "yes_no" and i not in listed
    )
    rows = [{"item_id": plain, "label_tr": pack.items[plain].label_tr, "status": "unknown"}]
    assert _content(pack, rows)["unanswered"] == []


def _content(pack: Any, rows: list[dict[str, Any]]) -> dict[str, Any]:
    from datetime import UTC, datetime

    from onvizit_protocols.form_map import EXTRAS_KEY

    build = type("B", (), {"content": {EXTRAS_KEY: {}}})()
    return previsit.content(
        build, pack=pack, language="tr", written_at=datetime(2026, 12, 22, tzinfo=UTC), rows=rows
    )[EXTRAS_KEY]


def test_flow_2_has_a_clinical_severity_and_flow_1_none() -> None:
    """The engine's ``staff_triage``: in flow 2 RED from the latched red marks and YELLOW for an unknown red
    flag; never in flow 1, whose ``triage`` carries the level."""
    engine = SessionEngine(REGISTRY)

    def run(flow: int, answers: dict[str, str]) -> Any:
        events: list[dict[str, Any]] = []

        def add(kind: str, **payload: Any) -> None:
            events.append(
                {**payload, "type": kind, "seq": len(events) + 1, "at": "2026-12-22T10:00:00+00:00"}
            )

        add("session_started", language="tr", flow=flow)
        add("consent_given", scopes=["care", "health_data_processing"], terms_version="t")
        add("department_set", code="dahiliye")
        for item, value in answers.items():
            add("answer_recorded", item_id=item, value=value)
        return engine.replay(events)

    assert run(1, {"blood_vomit_stool": "unknown"}).staff_triage is None
    two = run(2, {"blood_vomit_stool": "unknown"})
    assert two.staff_triage == {
        "clinical_severity": "non_red",
        "rules_fired": [],
        "unknown_rules": ["y_red_flag_unknown"],
        "told_then_denied": [],
    }
    assert [m["rule_id"] for m in two.unknown_marks] == ["y_red_flag_unknown"]
    red = run(2, {"blood_vomit_stool": "yes"})
    assert red.staff_triage["clinical_severity"] == "red" and red.red is None
    assert "YELLOW" not in json.dumps(red.staff_triage) + json.dumps(two.staff_triage)
    assert red.staff_triage["rules_fired"][0] == "r_blood_vomit_stool"
    assert [m["rule_id"] for m in red.red_marks] == ["r_blood_vomit_stool"]


# ── 3. A red flag told in the story ─────────────────────────────────────────────────────────────────────

TOLD = "Üç gündür öksürüyorum, balgamımda kan var."


def _model_facts() -> list[dict[str, Any]]:
    cough, blood = TOLD.index("öksürüyorum"), TOLD.index("balgamımda")
    return [
        {"item_id": "cough_present", "value": "yes", "spans": [{"start": cough, "end": cough + 11}]},
        {"item_id": "coughing_blood", "value": "yes", "spans": [{"start": blood, "end": len(TOLD) - 1}]},
    ]


@pytest.mark.parametrize("reader", ["model", "rules"])
@pytest.mark.parametrize("said", ["yes", "no"])
async def test_a_red_flag_told_in_the_story_is_asked_at_once_and_red_on_yes(
    pod_factory, reader: str, said: str
) -> None:
    """Visit 1 of the site test: dahiliye, the complaint tells a cough with blood in the sputum and the
    patient answers "no" to the cough check. The signed coughing-blood question is still asked, among the
    first, and a "yes" to it is RED; it is never answered from the story alone."""
    inference = PodInference()
    if reader == "model":
        inference.extract_facts = _model_facts()  # the stub model's reading of the story
    one = case(IdentityGenerator(seed=22125 if said == "yes" else 22126), "dahiliye", age=61, sex="M")
    pod = pod_factory(one, inference=inference)
    seen: list[str] = []
    yes = frozenset({"coughing_blood"}) if said == "yes" else frozenset()
    sid, code = await visit(pod, one.person.tc, policy(yes=yes, seen=seen), complaint=TOLD)
    assert code == "done" and sid is not None, code
    assert "coughing_blood" in seen[:3], seen
    told = await pod.fetch(
        "SELECT payload::text AS p FROM events WHERE session_id = $1::uuid AND type = 'facts_extracted'", sid
    )
    facts = [f for e in told for f in json.loads(e["p"])["facts"]]
    assert {"item_id": "coughing_blood", "value": "yes"}.items() <= next(
        f for f in facts if f["item_id"] == "coughing_blood"
    ).items()
    recorded = await pod.fetch(
        "SELECT payload->>'value' AS value FROM events WHERE session_id = $1::uuid"
        " AND type = 'answer_recorded' AND payload->>'item_id' = 'coughing_blood'",
        sid,
    )
    assert [r["value"] for r in recorded] == [said]  # the patient's own answer, never the story's
    row = await pod.row(one.person.tc)
    want = said == "yes"
    assert row["red"] is want and extras(row)["red"]["value"] is want
    assert await projection(pod, sid) == (RED if want else NON_RED)


# ── v4 of the site retest: the first option of every choice, and the planner's additions ─────────────────


def first_option(
    seen: list[str], yes: frozenset[str] = frozenset(), picks: dict[str, Any] | None = None
) -> acceptance.Answer:
    """The retest's answer policy: "no" to every yes/no (``yes`` excepted), the first option of every
    choice, the lowest number; ``picks`` gives an item's answer instead."""

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        seen.append(q["item_id"])
        if skip:
            return {**body_of(q, None), "skipped": True}
        if picks and q["item_id"] in picks:
            return body_of(q, picks[q["item_id"]])
        if q["kind"] == "yes_no":
            return body_of(q, "yes" if q["item_id"] in yes else "no")
        if q["kind"] in ("single_choice", "multi_choice"):
            code = q["options"][0]["code"]
            return body_of(q, [code] if q["kind"] == "multi_choice" else code)
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    return answer


@pytest.mark.parametrize("planner", [True, False])
async def test_v4_no_chest_pain_question_after_a_no(pod_factory, planner: bool) -> None:
    """Visit v4: kardiyoloji, "no" to chest pain, the first option of every choice. The planner (the
    model) had added the chest pain's timing, character and relief; they were asked after the "no", and
    the timing's first option ("Yürürken ya da merdiven çıkarken") raised ``y_chest_pain_exertion``
    (retired in pack revision 44: no YELLOW, owner rule): the projection was YELLOW with nothing in the
    row. A planner item whose module the confirmed answers shut (directly, or through an opener that is
    shut itself) is never asked."""
    inference = PodInference(rank_status=503, rank_plan_status=503)
    if planner:
        inference.plan_items = ["cp_trigger", "cp_character", "cp_relief_rest"]
    one = case(IdentityGenerator(seed=40404 if planner else 40406), "kardiyoloji", age=55, sex="M")
    pod = pod_factory(one, inference=inference)
    seen: list[str] = []
    sid, code = await visit(pod, one.person.tc, first_option(seen), complaint="İki gündür göğsümde ağrı var.")
    assert code == "done" and sid is not None, code
    assert "chest_pain_present" in seen, seen
    assert not {"cp_trigger", "cp_character", "cp_relief_rest"} & set(seen), seen
    assert await projection(pod, sid) == NON_RED
    row = await pod.row(one.person.tc)
    assert row["red"] is False and "staff_lines" not in extras(row)


# ── owner decision 145: red or non-red only ────────────────────────────────────────────────────────────

LEVEL_WORDS = re.compile(r"(?i)\b(yellow|green|sar[ıi]|ye[şs]il)\b|yellow_|_yellow")


async def test_no_yellow_or_green_in_any_on_prem_output(pod_factory, staff_headers) -> None:
    """Owner decision 145 (2026-12-22): severity is red or non-red only. Three visits that hold a signed
    RED rule, the YELLOW rule of an unanswered red flag, and a YELLOW rule of a chosen option: no level
    word reaches the booth, the row (JSON, page, story), the projection, the admin list or the dashboard;
    the YELLOW rules' answers are still in the record, and the severity is ``red`` / ``non_red``."""
    from onvizit_api import admin_previsit
    from onvizit_api.models import PrevisitRecord

    red_case = case(IdentityGenerator(seed=14501), "dahiliye", age=58, sex="M")
    unknown_case = case(IdentityGenerator(seed=14502), "gogus_hastaliklari", age=50)
    choice_case = case(IdentityGenerator(seed=14503), "kardiyoloji", age=55, sex="M")
    pod = pod_factory(red_case, unknown_case, choice_case, inference=PodInference(rank_status=503))
    shown: list[str] = []
    t0 = lambda q: q["kind"] == "yes_no" and q.get("tier") == "T0"  # noqa: E731
    visits = [
        (red_case, policy(yes=frozenset({"blood_vomit_stool"})), acceptance.COMPLAINT, "red"),
        (unknown_case, policy(unknown=t0), acceptance.COMPLAINT, "non_red"),
        (
            choice_case,
            # Decision 218: exertional chest pain begun today is RED; a months onset keeps this the non-red
            # case.
            first_option([], yes=frozenset({"chest_pain_present"}), picks={"onset": "months"}),
            "Göğsümde ağrı var.",
            "non_red",
        ),
    ]
    texts: list[str] = []
    for one, answer, complaint, severity in visits:
        sid, code = await visit(pod, one.person.tc, answer, complaint, booth_seen=shown)
        assert code == "done" and sid is not None, code
        row = await pod.row(one.person.tc)
        found = extras(row)
        assert (row["clinical_severity"], found["clinicalSeverity"]) == (severity, severity), one
        (proj,) = await pod.fetch("SELECT * FROM session_projection WHERE session_id = $1::uuid", sid)
        assert proj["clinical_severity"] == severity and proj["triage_level"] is None, dict(proj)
        state = await staff_triage(pod, sid)
        assert state["clinical_severity"] == severity, state
        async with pod.services.sessionmaker() as db:
            record = await db.get(PrevisitRecord, row["id"])
            summary = admin_previsit._summary(record)
        assert summary["clinicalSeverity"] == severity
        texts += [
            row["content_json"],
            row["html"],
            row["patient_story"] or "",
            json.dumps(dict(proj), default=str),
        ]
        texts += [json.dumps(summary), json.dumps(state)]
        r = await pod.client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        if r.status_code == 200:  # the staff view and its handoff, where the pod serves them
            texts.append(r.text)
            handoff = r.json()["handoff"]
            assert handoff["level"] is None and handoff["clinical_severity"] == severity, handoff
    texts += [json.dumps(await dashboard_red(pod))]
    for text in [*texts, *shown]:
        assert not LEVEL_WORDS.search(text), LEVEL_WORDS.search(text)
    # The YELLOW rules' answers are still in the record: the unknown red flags and the chosen option.
    unknown_row = extras(await pod.row(unknown_case.person.tc))
    assert any(u["status"] == "unknown" for u in unknown_row["unanswered"])
    assert any(x["text_tr"].startswith("Yanıtlanmadı: ") for x in unknown_row["staff_lines"])
    choice = (await pod.row(choice_case.person.tc))["content_json"]
    option = next(o.text_tr for o in REGISTRY.pack("kardiyoloji").items["cp_trigger"].options)
    story = json.loads(choice)["frmnewcomplaint"]["9900_TC"]
    assert option.lower() in story.lower(), story  # the doctor's note states the answer the rule read


# ── told, then denied (owner, site retest 2026-12-22: k1, k2b) ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("dept", "complaint", "item_id"),
    [
        ("dahiliye", "Dün kan kustum, midem bulanıyor.", "blood_vomit_stool"),
        ("gogus_hastaliklari", "Bir haftadır öksürüyorum, öksürürken kan geliyor.", "coughing_blood"),
        # s7 of the site sim: the decision-148 case at its most dangerous.
        ("kardiyoloji", "Göğsümde baskı var, sol koluma yayılıyor, terliyorum.", "cp_cold_sweat"),
        # Owner decision 195 (pack revision 39): "görme kaybı" is a told sudden vision loss.
        ("goz_hastaliklari", "Sağ gözümde dün aniden görme kaybı oldu.", "sudden_vision_loss"),
    ],
)
async def test_a_told_red_flag_then_denied_is_non_red_with_both_sides_for_staff(
    pod_factory, staff_headers, dept: str, complaint: str, item_id: str
) -> None:
    """k1: "kan kustum", then "Hayır" to the bleeding question; k2b: "öksürürken kan geliyor", then
    "Hayır". The visit is non-red (``triage.told_then_denied`` defaults to ``non_red``), and the staff
    line "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır." is in the row's ``staff_lines`` (its own id),
    the doctor's note and the staff view, with an audit entry (``told_denied``)."""
    seed = {"dahiliye": 14701, "gogus_hastaliklari": 14702, "kardiyoloji": 14703, "goz_hastaliklari": 14704}[
        dept
    ]
    one = case(IdentityGenerator(seed=seed), dept, age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    seen: list[str] = []
    sid, code = await visit(pod, one.person.tc, policy(seen=seen), complaint=complaint)
    assert code == "done" and sid is not None, code
    assert item_id in seen[:3], seen  # the told red flag was asked at once
    assert await projection(pod, sid) == NON_RED
    row = await pod.row(one.person.tc)
    found = extras(row)
    assert row["red"] is False and found["red"] == {"value": False, "at": None, "sources": []}
    label = REGISTRY.pack(dept).items[item_id].label_tr
    line = f"Şikâyette anlatıldı: {label}. Soruya yanıtı: hayır."
    (entry,) = found["told_denied"]
    assert (entry["kind"], entry["item_id"], entry["label"], entry["answer"]) == (
        "told_denied",
        item_id,
        label,
        "Hayır",
    )
    # Prominent everywhere (owner decision 148, the site sim's s7): first of the row's staff lines, first
    # in the doctor's note, at the top of the doctor's card next to the severity, first of the staff view.
    assert found["staff_lines"][0] == {
        "rule_id": f"told_denied_{item_id}",
        "item_ids": [item_id],
        "text_tr": line,
    }, found["staff_lines"]
    note = json.loads(row["content_json"])["frmnewcomplaint"]["9900_TC"]
    assert note.startswith(f"Şikâyet ve seyir: {line}"), note
    html = row["html"]
    band = html.index('data-block="told_denied"')
    assert line in html[band:] and band < html.index("<main>") and "\\26A0" in html, html[:200]
    assert 'class="att"' in html and "var(--red)" not in html[band - 40 : band]
    r = await pod.client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    prompts = r.json()["handoff"].get("prompts") or []
    assert prompts and prompts[0] == {"code": "told_denied", "text_tr": line}, prompts
    assert not LEVEL_WORDS.search(r.text), LEVEL_WORDS.search(r.text)


# Site round 5 (2026-12-23): the chest pain told in the past, then "Hayır" to the chest-pain question.
ROUND5 = "Göğsümde sıkışma oluyor ama şimdi yok, dün akşam oldu."


@pytest.mark.parametrize("switched", [False, True])
async def test_a_told_gate_then_denied_is_an_oyku_note_not_a_staff_line(
    pod_factory, staff_headers, switched: bool
) -> None:
    """Owner decision 161: the round-5 persona at the booth. The chest pain is a red-flag gate, not a red
    flag: no staff line, no told_denied entry, no change to severity (even with ``triage.told_then_denied =
    red``); the doctor's record has the note in its öykü (the story field of the form map), in decision 148's
    words, and the audit has a ``told_denied_gate`` entry with the item id only."""
    one = case(IdentityGenerator(seed=14761 + switched), "kardiyoloji", age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    if switched:
        await pod.execute(
            "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
            " VALUES ('triage.told_then_denied', '\"red\"'::jsonb, 1, now(), 'test')"
        )
    seen: list[str] = []
    sid, code = await visit(pod, one.person.tc, policy(seen=seen), complaint=ROUND5)
    assert code == "done" and sid is not None, code
    assert "chest_pain_present" in seen[:3], seen  # the told chest pain was asked at once
    assert await projection(pod, sid) == NON_RED
    row = await pod.row(one.person.tc)
    found = extras(row)
    assert row["red"] is False and found["red"] == {"value": False, "at": None, "sources": []}
    assert found["clinicalSeverity"] == "non_red"
    assert "told_denied" not in found, found.get("told_denied")
    lines = found.get("staff_lines", [])
    assert not any(str(x.get("rule_id") or "").startswith("told_denied") for x in lines), lines
    (entry,) = found["told_denied_gate"]
    assert set(entry) == {"kind", "item_id", "at"}, entry
    assert (entry["kind"], entry["item_id"]) == ("told_denied_gate", "chest_pain_present")
    label = REGISTRY.pack("kardiyoloji").items["chest_pain_present"].label_tr
    line = f"Şikâyette anlatıldı: {label}. Soruya yanıtı: hayır."
    note = json.loads(row["content_json"])["frmnewcomplaint"]["9900_TC"]
    (complaint,) = [x for x in note.splitlines() if x.startswith("Şikâyet ve seyir: ")]
    assert complaint.endswith(line) and note.count(line) == 1, note
    html = row["html"]
    assert 'data-block="told_denied"' not in html and line not in html, html[:400]
    r = await pod.client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    handoff = r.json()["handoff"]
    assert handoff["clinical_severity"] == "non_red", handoff
    assert not any(p["code"] == "told_denied" for p in handoff.get("prompts") or []), handoff
    assert line not in r.text and "sıkışma" not in json.dumps(found["told_denied_gate"])


def test_the_panel_text_has_no_yellow_or_green_level() -> None:
    """Owner decision 145: the admin panel names no green or yellow level (its colour tones are not
    levels): the settings texts, the Sorular rules and the safety screen."""
    root = Path(__file__).resolve().parents[3] / "apps" / "ops-web" / "src"
    level = re.compile(r"\b(YELLOW|GREEN|SARI|YEŞİL)\b|rules\.yellow|YELLOW kural")
    found = [
        f"{path.relative_to(root)}:{n}"
        for path in [*root.rglob("*.ts"), *root.rglob("*.tsx")]
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if level.search(line)
    ]
    assert found == [], found


# ── 4. A child's acceptance patient ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("child_mode", [True, False])
async def test_a_paediatric_acceptance_patient_with_age_and_sex_runs_as_a_child(
    pod_factory, monkeypatch, child_mode: bool
) -> None:
    """Visit 5 of the site test ran as an adult: no age, so the age and sex were asked and no parent was
    offered. With ``--age``/``--sex`` the appointment gives them (never asked); with the panel's child mode
    on (*Ayarlar › Çocuklar*, ``child.mode_enabled``) the parent answers, and the row says so."""
    pod: Pod = pod_factory()
    url = pod.services.settings.database_url
    tc = IdentityGenerator(seed=22127 if child_mode else 22129).tc()
    if child_mode:
        await pod.execute(
            "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
            " VALUES ('child.mode_enabled', 'true'::jsonb, 1, now(), 'test')"
        )

    def add(*argv: str) -> int:
        monkeypatch.setattr("sys.stdin", io.StringIO(tc + "\n"))
        return admin_main(["acceptance", "add", "--department", "pediatri", *argv, "--database-url", url])

    # A birth date in the future is refused; an age with a birth date is a usage error.
    assert await asyncio.to_thread(add, "--label", "kabul-x", "--birth-date", "2999-01-01") == 2
    with pytest.raises(SystemExit):
        await asyncio.to_thread(add, "--label", "kabul-x", "--age", "6", "--birth-date", "2020-01-01")
    assert await asyncio.to_thread(add, "--label", "kabul-cocuk", "--age", "6", "--sex", "F") == 0
    (made,) = await pod.fetch("SELECT sex, age_years FROM acceptance_patient WHERE label = 'kabul-cocuk'")
    assert (made["sex"], made["age_years"]) == ("F", 6)
    seen: list[str] = []
    sid, code = await visit(pod, tc, policy(seen=seen))
    assert code == "done" and sid is not None, code
    assert not {"age_years", "sex"} & set(seen), seen  # the appointment gave them
    answerer = await pod.fetch(
        "SELECT payload->>'answerer' AS who FROM events WHERE session_id = $1::uuid"
        " AND type = 'answerer_set'",
        sid,
    )
    row = await pod.row(tc)
    assert row["is_test"] is True and uuid.UUID(sid)
    if child_mode:
        assert [a["who"] for a in answerer][:1] == ["parent"], answerer
        assert extras(row)["respondent"] == {"kind": "parent"}, extras(row)["respondent"]
    else:
        assert answerer == [] and extras(row)["respondent"] == {"kind": "patient"}


def test_the_admin_tool_reads_a_birth_date_as_the_age_today() -> None:
    import datetime as dt

    from onvizit_api import cli, previsit_store

    today = dt.datetime.now(previsit_store.TZ).date()
    born = today.replace(year=today.year - 7, day=min(today.day, 28))
    assert cli._age_years(None, born.isoformat()) == 7
    assert cli._age_years(None, (born + dt.timedelta(days=40)).isoformat()) == 6
    assert cli._age_years(None, (today - dt.timedelta(days=1)).isoformat()) == 0
    assert cli._age_years(5, None) == 5 and cli._age_years(None, None) is None
