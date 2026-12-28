"""C-MED re-ask ruling on the pod (flow 2, ``previsit_flow.FLOW``), through the booth's own client: a red flag
or red-flag gate answered «Hayır» that the patient's words later describe is asked again once, and the row the
admin panel's records show carries the owner-approved staff line (``previsit.RETOLD_LINE_TR``) and the entry
(``_onvizit.retold``: the original «Hayır», the words, the re-ask's status and answer).

* noroloji: «Hayır. kitap okuyordum, konuşamıyorum» with the «Hayır» to the allergy question; the speech
  flag is asked again; «Evet» (the row is red by the signed rule) or «Hayır» (stands; non-red), line pinned
  word for word.
* A flow-2 red mark first (the weakness flag «Evet»): the words are kept, nothing is asked again; the
  approved not-re-asked line («durum zaten KIRMIZI idi»).
* kardiyoloji: «Hayır» to the chest pain, then «göğsüm sıkışıyor»: asked again with its signed question;
  «Evet» opens the chest-pain red flags.
* The pod has no live staff alert (onprem-v1: "no staff alert"): no ``story_red_flag_alerted`` event is
  written in flow 2; the row is the staff surface.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry

from onvizit_api import eventstore
from tests.pod import PACKS, PodInference, case, safe_value
from tests.test_site_safety import body_of, extras, visit

pytestmark = pytest.mark.integration

REGISTRY = PackRegistry.load(PACKS)
SPEECH = "sudden_speech_difficulty"
WORDS = "Hayır. kitap okuyordum, konuşamıyorum"  # neutral filler (C-MED ruling R1, lexicon proposal)
#: The owner-approved line (C-MED, 2026-12-27), written out here so a change to the constant fails.
LINE = (
    "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: «{sözler}». "
    "Yeniden soruldu; yanıt: {yanıt}."
)


def answers(words_at: str, words: str, item: str, again: str, values: dict[str, Any] | None = None) -> Any:
    """«Hayır» (or a safe value) to every question, ``words`` with the «Hayır» to the first ``words_at``
    question, then ``again`` to ``item`` whenever it is asked after the words; ``values`` override."""
    said = {"done": False}
    values = values or {}

    def answer(booth: Any, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        item_id = q["item_id"]
        if skip:
            return {**body_of(q, None), "skipped": True}
        if item_id == words_at and not said["done"]:
            said["done"] = True
            return body_of(q, "no", words)
        if item_id == item and said["done"]:
            return body_of(q, again)
        if item_id in values:
            return body_of(q, values[item_id])
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    return answer


async def log_of(pod: Any, sid: str) -> list[Any]:
    async with pod.services.sessionmaker() as db:
        return list(await eventstore.load(db, uuid.UUID(sid)))


def presented(log: list[Any]) -> list[str]:
    """The questions put on screen, in order (``question_presented``)."""
    return [str(e.payload["item_id"]) for e in log if e.type == "question_presented"]


def retold_lines(found: dict[str, Any]) -> list[dict[str, Any]]:
    return [x for x in found.get("staff_lines") or [] if str(x.get("rule_id") or "").startswith("retold_")]


@pytest.mark.parametrize(("again", "label", "red"), [("yes", "Evet", True), ("no", "Hayır", False)])
async def test_noroloji_retold_flag_is_asked_again_and_the_row_carries_the_line(
    pod_factory, again: str, label: str, red: bool
) -> None:
    one = case(IdentityGenerator(seed=27101 if red else 27102), "noroloji", age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    sid, code = await visit(pod, one.person.tc, answers("allergies", WORDS, SPEECH, again), "Başım dönüyor.")
    assert code == "done" and sid is not None, code
    shown = presented(await log_of(pod, sid))
    assert shown.count(SPEECH) == 2, shown  # asked once, asked again once, never a third time
    assert shown[shown.index("allergies") + 1] == SPEECH, shown  # asked next
    row = await pod.row(one.person.tc)
    found = extras(row)
    (entry,) = found["retold"]
    assert entry["item_id"] == SPEECH and entry["status"] == "answered" and entry["reason"] is None
    assert entry["denied"] == "Hayır" and entry["answer"] == label and entry["gate"] is False
    assert "konuşamıyorum" in entry["words"]
    (line,) = retold_lines(found)
    assert line == {
        "rule_id": f"retold_{SPEECH}",
        "item_ids": [SPEECH],
        "text_tr": LINE.replace("{sözler}", entry["words"]).replace("{yanıt}", label),
    }
    assert line["text_tr"] == (
        "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: "
        f"«{entry['words']}». Yeniden soruldu; yanıt: {label}."
    )
    assert row["red"] is red
    assert not any(
        str(x.get("rule_id") or "").startswith("told_denied") for x in found.get("staff_lines") or []
    )
    # The pod has no live staff alert (onprem-v1); the row above is its staff surface.
    assert not any(e.type == "story_red_flag_alerted" for e in await log_of(pod, sid))


async def test_after_a_flow_2_red_mark_the_words_are_kept_and_nothing_is_asked_again(pod_factory) -> None:
    one = case(IdentityGenerator(seed=27103), "noroloji", age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    policy = answers("allergies", WORDS, SPEECH, "yes", {"sudden_one_side_weakness": "yes"})
    sid, code = await visit(pod, one.person.tc, policy, "Başım dönüyor.")
    assert code == "done" and sid is not None, code
    shown = presented(await log_of(pod, sid))
    assert shown.index("sudden_one_side_weakness") < shown.index("allergies"), shown
    assert shown.count(SPEECH) == 1, shown
    row = await pod.row(one.person.tc)
    found = extras(row)
    assert row["red"] is True
    (entry,) = found["retold"]
    assert (entry["item_id"], entry["status"], entry["reason"]) == (SPEECH, "not_reasked", "red")
    assert entry["answer"] is None and "konuşamıyorum" in entry["words"]
    (line,) = retold_lines(found)  # owner-approved (C-MED gate): the line of words kept, not asked again
    assert line["text_tr"] == (
        "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: "
        f"«{entry['words']}». Yeniden sorulmadı (durum zaten KIRMIZI idi)."
    )


async def test_kardiyoloji_chest_pain_gate_is_asked_again_with_its_signed_question(pod_factory) -> None:
    one = case(IdentityGenerator(seed=27104), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    texts: dict[str, str] = {}
    gate = "chest_pain_present"
    chest = REGISTRY.pack("kardiyoloji").items[gate]
    state = {"gate": 0, "words": False}

    def policy(booth: Any, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        item_id = q["item_id"]
        if skip:
            return {**body_of(q, None), "skipped": True}
        if item_id == gate:
            state["gate"] += 1
            texts[gate] = q["text_tr"]
            return body_of(q, "no" if not state["words"] else "yes")
        if state["gate"] and not state["words"] and q["kind"] == "yes_no":
            state["words"] = True
            return body_of(q, "no", "Hayır, ama göğsüm sıkışıyor")
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    sid, code = await visit(pod, one.person.tc, policy, "Halsizim.")
    assert code == "done" and sid is not None, code
    shown = presented(await log_of(pod, sid))
    first = shown.index(gate)
    again = shown.index(gate, first + 1)
    assert again == first + 2, shown  # the words came with the next answer; the gate is asked next
    assert shown.count(gate) == 2, shown
    assert texts[gate] == chest.text_tr
    assert REGISTRY.pack("kardiyoloji").items[shown[again + 1]].red_flag, shown  # the chest-pain red flags
    found = extras(await pod.row(one.person.tc))
    (entry,) = found["retold"]
    assert (entry["item_id"], entry["gate"], entry["status"], entry["answer"]) == (
        gate,
        True,
        "answered",
        "Evet",
    )
    assert "göğsüm sıkışıyor" in entry["words"]
    (line,) = retold_lines(found)
    assert line["text_tr"] == LINE.replace("{sözler}", entry["words"]).replace("{yanıt}", "Evet")


@pytest.mark.parametrize(
    ("gate", "words", "seed"), [("child_fever", "Hayır, ama dün akşam ateşi çıktı", 27105)]
)
async def test_pediatri_gate_is_asked_again_on_a_parents_visit(
    pod_factory, gate: str, words: str, seed: int
) -> None:
    """Gate ruling (proxy = patient): in pediatri the parent is always the informant (the API's
    ``proxy_informant``: "there the parent is always the informant"; the questions are signed to the
    parent, "Çocuğunuzun ..."), the normal case there. A complaint gate the parent answered «Hayır» and
    whose words later say it is asked again, with its signed question; the row carries the approved line.
    child_belly_pain is pinned in the engine (``test_pediatri_gates_are_re_asked_on_a_parents_visit``):
    this visit's story does not reach it."""
    one = case(IdentityGenerator(seed=seed), "pediatri", age=6, sex="F")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    texts: dict[str, str] = {}
    state = {"gate": 0, "words": False}

    def policy(booth: Any, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        item_id = q["item_id"]
        if skip:
            return {**body_of(q, None), "skipped": True}
        if item_id == gate:
            state["gate"] += 1
            texts[gate] = q["text_tr"]
            return body_of(q, "no" if not state["words"] else "yes")
        if state["gate"] and not state["words"] and q["kind"] == "yes_no":
            state["words"] = True
            return body_of(q, "no", words)
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    sid, code = await visit(pod, one.person.tc, policy, "Kızım iki gündür halsiz.")
    assert code == "done" and sid is not None, code
    log = await log_of(pod, sid)
    shown = presented(log)
    assert shown.count(gate) == 2, shown
    assert texts[gate] == REGISTRY.pack("pediatri").items[gate].text_tr
    found = extras(await pod.row(one.person.tc))
    (entry,) = found["retold"]
    assert (entry["item_id"], entry["gate"], entry["status"], entry["answer"]) == (
        gate,
        True,
        "answered",
        "Evet",
    )
    (line,) = retold_lines(found)
    assert line["text_tr"] == LINE.replace("{sözler}", entry["words"]).replace("{yanıt}", "Evet")
