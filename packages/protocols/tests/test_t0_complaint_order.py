"""Site finding 2026-12-22 (PR #271 comment, item 4): a neurology stroke story (sudden speech difficulty,
one-sided weakness, no headache told) got the two "worst headache / thunderclap" questions before anything
else neurological. The T0 red flags are now ordered by how well the told complaint names them
(``frontier.t0_red_order``), ties in the signed pack order; the decision model's priority pool keeps only
the best named T0 red flags (``decision_model.complaint_named_first``).

Ordering only: every T0 red flag is still asked, no item is added or dropped, no severity rule changes.
"""

from __future__ import annotations

import datetime as dt
import random
from pathlib import Path
from typing import Any

import pytest
from test_r9_reader import REG

from onvizit_protocols import SessionEngine
from onvizit_protocols import decision_model as dm
from onvizit_protocols import frontier as fr
from onvizit_protocols.frontier import (
    FrontierInput,
    complaint_words,
    compute_frontier,
    red_rule_inputs,
    static_order,
    t0_red_order,
)

ENGINE = SessionEngine(REG)
TABLES = dm.load_tables(Path(__file__).resolve().parents[3] / "content" / "decision")
T_START = dt.datetime(2026, 12, 22, 9, 0, tzinfo=dt.UTC)

#: b01's kind of story: speech, one-sided weakness, the face; no headache.
STROKE = [
    "Bu sabah birden konuşmam bozuldu, kelimeleri bulamıyorum. Sağ kolum güçsüzleşti, "
    "yüzümün sağ tarafı kaydı.",
    "sağ tarafım birden uyuştu ve konuşurken zorlanıyorum",
    "yüzümün yarısı uyuştu, kelimeler ağzımdan çıkmıyor",
    "dilim peltekleşti, sol elim uyuşuyor",
]
STROKE_FLAGS = {"sudden_one_side_weakness", "sudden_speech_difficulty"}
HEADACHE_FLAGS = {"worst_headache", "ha_thunderclap", "ha_fever_stiff_neck"}


def _t0_reds(pack: Any, ids: Any) -> list[str]:
    return [i for i in ids if pack.items[i].tier == "T0" and pack.items[i].red_flag]


class _Visit:
    """One visit through the engine, the way the API steps it: a story, then the question on screen."""

    def __init__(self, dept: str, story: str | None, planner: list[str] | None = None) -> None:
        self.dept, self.pack = dept, REG.pack(dept)
        self.events: list[dict[str, Any]] = []
        self.clock = T_START
        self.add("session_started", department_booked=dept, language="tr")
        self.add("consent_given", scopes=["care"], terms_version="v1")
        self.add("department_set", code=dept)
        self.add("narrative_submitted", text_ref="t1", source="typed")
        facts = (
            [{"fact_id": "f0", "item_id": "chief_complaint", "value": story, "spans": []}] if story else []
        )
        self.add("facts_extracted", facts=facts, text_ref="t1")
        if planner:
            # The background planner adds the subarachnoid flags to a stroke story (P5: add only).
            self.add("plan_merged", added=planner)
        self.story = story or ""
        self.asked: list[str] = []

    def add(self, type_: str, replay: bool = True, **fields: Any) -> None:
        self.clock += dt.timedelta(seconds=2)
        stamp = self.clock.isoformat().replace("+00:00", "Z")
        self.events.append({"type": type_, "seq": len(self.events) + 1, "at": stamp, **fields})
        if replay:
            self.state = ENGINE.replay(self.events)

    def pick(self, decision: bool) -> str | None:
        s = self.state
        if s.screen != "question" or not s.eligible:
            return None
        if decision and self.dept in TABLES:
            choice = dm.decide(TABLES[self.dept], self.pack, s, text=self.story).item_id
            if choice in s.eligible:
                return choice
        return ENGINE.choose_next(s, None)

    def run(self, answer: Any, decision: bool = False, limit: int = 90) -> list[str]:
        for _ in range(limit):
            item = self.pick(decision)
            if item is None:
                break
            by = "decision_model" if decision else "static"
            self.add("question_presented", replay=False, item_id=item, chosen_by=by)
            self.add("answer_recorded", item_id=item, value=answer(self.pack, item), skipped=False)
            self.asked.append(item)
        return self.asked


def _no(pack: Any, item_id: str) -> Any:
    """The persona: "no" to every yes/no, the first option, the lowest number, a short free text."""
    item = pack.items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[0].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 0
    return "yok"


def _headache_yes(pack: Any, item_id: str) -> Any:
    """As :func:`_no`, but a headache when asked: the headache flags open in noroloji's own pack."""
    return "yes" if item_id == "headache_present" else _no(pack, item_id)


@pytest.fixture
def pack_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """The order before this change: the T0 red flags in the signed pack order, EIG over all red flags."""
    monkeypatch.setattr(fr, "t0_red_order", lambda pack, ordered, words, told_yes=(): (tuple(ordered), ()))
    monkeypatch.setattr(dm, "complaint_named_first", lambda pack, state, pool: pool)
    _forget_replays()


def _forget_replays() -> None:
    """The engine resumes a replay it has seen (issue 15, main's replay cache): keyed by the log and the
    pack, never by the ordering functions these tests swap. Each swap starts from the first event."""
    ENGINE._resumes.clear()  # noqa: SLF001 - the test swaps a module function under the engine


# --------------------------------------------------------------------------- the stroke story


def test_the_stroke_story_names_the_stroke_flags_only() -> None:
    pack = REG.pack("noroloji")
    for story in STROKE:
        words = complaint_words(pack, {}, {"chief_complaint": story})
        ids = static_order(
            pack, [i for i in pack.items if pack.items[i].tier == "T0" and pack.items[i].red_flag]
        )
        _, reasons = t0_red_order(pack, ids, words)
        named = {r.item_id for r in reasons if r.reason == "named"}
        assert named & STROKE_FLAGS, (story, reasons)
        assert not named & HEADACHE_FLAGS, (story, reasons)
        assert reasons[0].item_id in STROKE_FLAGS, (story, reasons)


@pytest.mark.parametrize("story", STROKE)
@pytest.mark.parametrize("decision", [False, True])
@pytest.mark.parametrize(
    ("dept", "planner"),
    [("noroloji", ["worst_headache", "ha_thunderclap"]), ("beyin_cerrahisi", ["ha_thunderclap"])],
)
def test_the_stroke_story_asks_its_flags_before_the_headache_flags(
    dept: str, planner: list[str], decision: bool, story: str
) -> None:
    visit = _Visit(dept, story, planner)
    asked = visit.run(_no, decision=decision)
    reds = _t0_reds(visit.pack, asked)
    named = [i for i in reds if i in STROKE_FLAGS]
    headache = [i for i in reds if i in HEADACHE_FLAGS]
    assert named and headache, reds
    assert max(reds.index(i) for i in named) < min(reds.index(i) for i in headache), reds


@pytest.mark.parametrize("decision", [False, True])
def test_a_headache_said_yes_later_still_asks_the_stroke_flags_first(decision: bool) -> None:
    """noroloji: the headache opens its own flags (``worst_headache``, then the thunderclap) only once
    asked; the stroke flags are asked before them all the same."""
    visit = _Visit("noroloji", STROKE[1])
    asked = visit.run(_headache_yes, decision=decision)
    reds = _t0_reds(visit.pack, asked)
    assert {"worst_headache", "ha_thunderclap"} <= set(reds), reds
    assert reds.index("sudden_speech_difficulty") < reds.index("worst_headache"), reds


def test_before_the_change_the_story_was_asked_the_headache_flags_first(pack_order: None) -> None:
    """The site finding, reproduced with the pack order (beyin_cerrahisi: the common headache set sits
    before the weakness flag) and with the decision model (noroloji: EIG asked the worst headache before
    the speech flag once the weakness was denied)."""
    visit = _Visit("beyin_cerrahisi", STROKE[0], ["ha_thunderclap"])
    reds = _t0_reds(visit.pack, visit.run(_no))
    assert reds.index("ha_thunderclap") < reds.index("sudden_one_side_weakness"), reds
    visit = _Visit("noroloji", STROKE[1], ["worst_headache", "ha_thunderclap"])
    reds = _t0_reds(visit.pack, visit.run(_no, decision=True))
    assert reds.index("worst_headache") < reds.index("sudden_speech_difficulty"), reds


# --------------------------------------------------------------------------- an untold complaint


def _plain_input(**kw: Any) -> FrontierInput:
    base: dict[str, Any] = {
        "answers": {"headache_present": "yes", "chest_pain_present": "yes", "abdominal_pain": "yes"},
        "skipped": frozenset(),
        "planner_added": (),
        "elapsed_s": 0.0,
        "questions_answered": 0,
        "finish_early": False,
    }
    return FrontierInput(**(base | kw))


@pytest.mark.parametrize("dept", sorted(d.code for d in REG.departments()))
@pytest.mark.parametrize("story", [None, "", "Bilmiyorum", "12345", "dün geldim, sıramı bekliyorum"])
def test_an_untold_complaint_keeps_the_pack_order(dept: str, story: str | None) -> None:
    pack = REG.pack(dept)
    told = {"chief_complaint": story} if story is not None else {}
    words = complaint_words(pack, {}, told)
    plain = compute_frontier(pack, _plain_input())
    with_story = compute_frontier(pack, _plain_input(told=told, complaint=words))
    assert with_story.eligible == plain.eligible
    assert with_story.candidates == plain.candidates
    assert all(r.reason == "pack_order" and r.score == 0 for r in with_story.t0_order), with_story.t0_order


def test_the_answered_complaint_and_told_yes_items_name_flags_too() -> None:
    pack = REG.pack("noroloji")
    answers = {
        "chief_complaint": {"value": "kolum güçsüz", "source": "question"},
        "numbness_tingling": {"value": "yes", "source": "narrative"},
        "seizure": {"value": "yes", "source": "question"},  # asked, not told: names nothing
    }
    told = {"sudden_speech_difficulty": "yes"}
    words = complaint_words(pack, answers, told)
    assert {"kolum", "gucsuz", "karincalanma"} <= set(words), words
    yes = fr.told_yes(answers, told)
    assert yes == {"numbness_tingling", "sudden_speech_difficulty"}
    ids = ["worst_headache", "sudden_speech_difficulty", "sudden_one_side_weakness"]
    order, reasons = t0_red_order(pack, ids, words, yes)
    assert set(order[:2]) == STROKE_FLAGS and order[-1] == "worst_headache", reasons
    by = {r.item_id: r for r in reasons}
    assert by["sudden_speech_difficulty"].reason == "told"
    assert by["sudden_one_side_weakness"].reason == "named"
    assert by["worst_headache"].reason == "pack_order" and by["worst_headache"].score == 0


def test_the_decision_model_pool_is_narrowed_only_among_named_t0_flags() -> None:
    pack = REG.pack("noroloji")
    visit = _Visit("noroloji", STROKE[1], ["worst_headache", "ha_thunderclap"])
    pool = frozenset({"sudden_speech_difficulty", "sudden_one_side_weakness", "worst_headache", "onset"})
    kept = dm.complaint_named_first(pack, visit.state, pool)
    assert "worst_headache" not in kept and "onset" in kept and kept & STROKE_FLAGS
    assert dm.complaint_named_first(pack, visit.state, frozenset({"worst_headache", "onset"})) == {
        "worst_headache",
        "onset",
    }
    untold = _Visit("noroloji", "dün geldim")
    assert dm.complaint_named_first(pack, untold.state, pool) == pool
    assert fr.t0_order_of_state(pack, object()) == ()


def test_a_denied_complaint_names_nothing() -> None:
    pack = REG.pack("noroloji")
    assert not complaint_words(pack, {}, {"chief_complaint": "baş ağrım yok, konuşmam bozuk değil"})


# --------------------------------------------------------------------------- explainable, reproducible


def test_the_order_and_its_reasons_are_reproducible() -> None:
    pack = REG.pack("noroloji")
    visit = _Visit("noroloji", STROKE[0], ["worst_headache", "ha_thunderclap"])
    first = fr.t0_order_of_state(pack, visit.state)
    again = fr.t0_order_of_state(pack, ENGINE.replay(list(visit.events)))
    assert first == again
    assert [r.item_id for r in first] == _t0_reds(pack, visit.state.eligible)
    assert first[0].reason in ("named", "told") and first[0].score > 0
    assert {r.reason for r in first if r.item_id in HEADACHE_FLAGS} == {"pack_order"}
    # The log line names items, reasons and scores only: never the patient's words.
    line = ",".join(r.as_log() for r in first)
    assert "konus" not in line and "kolum" not in line, line


def test_reordering_twice_changes_nothing() -> None:
    pack = REG.pack("beyin_cerrahisi")
    words = complaint_words(pack, {}, {"chief_complaint": STROKE[0]})
    ids = static_order(pack, list(pack.items))
    once, _ = t0_red_order(pack, ids, words)
    twice, _ = t0_red_order(pack, once, words)
    assert once == twice and sorted(once) == sorted(ids)
    moved = [n for n, (a, b) in enumerate(zip(ids, once, strict=True)) if a != b]
    assert all(pack.items[ids[n]].tier == "T0" and pack.items[ids[n]].red_flag for n in moved)


# --------------------------------------------------------------------------- same set, 100 visits

_VOCAB = [
    "konuşmam bozuldu",
    "kolum güçsüz",
    "yüzüm kaydı",
    "başım çok ağrıyor",
    "göğsüm sıkışıyor",
    "karnım ağrıyor",
    "nefesim daralıyor",
    "öksürükle kan geldi",
    "ateşim var",
    "bayılacak gibi oldum",
    "elim uyuşuyor",
    "kurdeşen döktüm",
    "dudağım şişti",
    "kanama durmuyor",
    "idrarım azaldı",
    "dizim ağrıyor",
    "midem bulanıyor",
    "gözüm bulanık görüyor",
]


def _random_answers(rng: random.Random, pack: Any) -> dict[str, Any]:
    """A fixed answer per item for one visit (order free): never a value a RED rule could read as a
    "yes" (a red flag or RED-rule input is "no", the lowest option or number), so the visit runs its
    whole course whatever the order; any value elsewhere."""
    reads = red_rule_inputs(pack)
    out: dict[str, Any] = {}
    for i in sorted(pack.items):
        item = pack.items[i]
        if item.red_flag or i in reads:
            out[i] = _no(pack, i)
        elif item.kind == "yes_no":
            out[i] = rng.choice(["yes", "no", "no"])
        elif item.kind == "single_choice":
            out[i] = rng.choice(item.options).code
        elif item.kind == "multi_choice":
            out[i] = sorted({rng.choice(item.options).code for _ in range(rng.randint(1, 2))})
        elif item.kind in ("number", "scale"):
            lo, hi = int(item.min or 0), int(item.max if item.max is not None else 99)
            out[i] = rng.randint(lo, hi)
        else:
            out[i] = "yok"
    return out


def _sim(
    dept: str, story: str, answers: dict[str, Any], decision: bool, planner: list[str]
) -> tuple[list[str], set[str], str]:
    """The visit up to the step where no T0 item is eligible any more. From there both orders hold the
    same answers (checked by the caller), so the rest of the visit is the same visit (P7, P15)."""
    visit = _Visit(dept, story, planner)
    pack = visit.pack
    for _ in range(60):
        s = visit.state
        if s.screen != "question" or not any(pack.items[i].tier == "T0" for i in s.eligible):
            break
        item = visit.pick(decision)
        if item is None:
            break
        visit.add("question_presented", replay=False, item_id=item, chosen_by="static")
        visit.add("answer_recorded", item_id=item, value=answers[item], skipped=False)
        visit.asked.append(item)
    return visit.asked, set(visit.state.answers), visit.state.screen


def test_the_t0_items_asked_are_the_same_set_in_100_random_visits(monkeypatch: pytest.MonkeyPatch) -> None:
    rng = random.Random(20261222)
    depts = sorted(d.code for d in REG.departments())
    visits = reordered = 0
    # At least 100 visits, and on until 10 of them were reordered (the sweep must exercise the new order;
    # how many of 100 random visits it reorders moves with the packs' red flags), at most 300.
    while visits < 100 or (reordered < 10 and visits < 300):
        dept = rng.choice(depts)
        story = ", ".join(rng.sample(_VOCAB, rng.randint(1, 3)))
        answers = _random_answers(rng, REG.pack(dept))
        decision = rng.random() < 0.5
        pack = REG.pack(dept)
        # The planner adds some of the pack's module red flags (P5), so several T0 flags are open at once.
        flags = sorted(i for i, it in pack.items.items() if it.tier == "T0" and it.red_flag and it.module)
        planner = rng.sample(flags, min(len(flags), rng.randint(0, 4)))
        after, answered_after, screen_after = _sim(dept, story, answers, decision, planner)
        with monkeypatch.context() as m:
            m.setattr(fr, "t0_red_order", lambda pack, ordered, words, told_yes=(): (tuple(ordered), ()))
            m.setattr(dm, "complaint_named_first", lambda pack, state, pool: pool)
            _forget_replays()
            before, answered_before, screen_before = _sim(dept, story, answers, decision, planner)
        _forget_replays()
        t0_before = {i for i in before if pack.items[i].tier == "T0"}
        t0_after = {i for i in after if pack.items[i].tier == "T0"}
        assert t0_after == t0_before, (dept, story, sorted(t0_before ^ t0_after))
        assert {i for i in after if pack.items[i].red_flag} == {i for i in before if pack.items[i].red_flag}
        assert screen_after == screen_before, (dept, story)
        assert answered_after == answered_before, (dept, story, sorted(answered_after ^ answered_before))
        reordered += _t0_reds(pack, after) != _t0_reds(pack, before)
        visits += 1
    assert reordered >= 10, reordered  # the sweep exercises the new order, not only the old one
