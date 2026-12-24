"""Owner decision 106 on the pod: before the story read-back the booth asks the closing question; the
answers and the side questions asked during the interview open the pre-visit record and its page as
"Hastanın doktora soruları". Never a clinical answer, never red; "yok" asks nothing."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from tests.pod import TEXT_HASH, case
from tests.test_side_replies import VARIATION, SideInference, _ask

CLOSING = "Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım."


async def _to_closing(pod: Any, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    state = await pod.drive(sid, state, until="dq-1")
    assert state["screen"] == "question" and state["question"]["item_id"] == "dq-1", state["screen"]
    q = state["question"]
    assert q["text_tr"] == CLOSING and q["kind"] == "free_text" and q["allow_skip"] is True
    # Viva asks it with its clip (as any signed question); without one Vela does; never Vida.
    # The speaker comes from the single rule (voice_identity), as for any question.
    assert q["speaker"] in ("viva", "vela")
    if q["speaker"] == "viva":
        assert q["clip_url"] and state["utterance"] is None
    else:
        assert state["utterance"]["speaker"] == "vela" and state["utterance"]["source"] == "side"
    return state


async def _reply(pod: Any, sid: str, words: str | None, skipped: bool = False) -> dict[str, Any]:
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={
            "item_id": "dq-1",
            "value": words,
            "text": words,
            "mode": "typed",
            "client_ts": "dq",
            "skipped": skipped,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _content(pod: Any, tc: str) -> dict[str, Any]:
    await pod.settle()
    row = await pod.row(tc)
    content = (
        row["content_json"] if isinstance(row["content_json"], dict) else json.loads(row["content_json"])
    )
    return {"content": content, "html": row["html"], "red": row["red"]}


async def test_the_questions_open_the_record_and_the_page(pod_factory) -> None:
    one = case(IdentityGenerator(seed=81), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until="allergies")
    assert (await _ask(pod, sid, "allergies", "bu ciddi mi"))["intent"] == "side_question"
    r = await pod.client.get(f"/api/v1/sessions/{sid}/state")
    await _to_closing(pod, sid, r.json())
    after = await _reply(pod, sid, "Ameliyat gerekir mi? İlacımı bırakmalı mıyım?")
    assert after["screen"] == "story"
    got = await _content(pod, one.person.tc)
    block = got["content"]["_onvizit"]
    # First in the block as written (previsit.content); the database's jsonb keeps no key order.
    assert [(q["source"], q["text"]) for q in block["patient_questions"]] == [
        ("side", "bu ciddi mi"),
        ("closing", "Ameliyat gerekir mi? İlacımı bırakmalı mıyım?"),
    ]
    html = got["html"]
    assert "Hastanın doktora soruları" in html
    # On the hover card (owner decisions 115, 119): after the reason and the red alert, before the chips.
    block = html.index('data-block="patient_questions"')
    assert html.index("<main>") < block < html.index("</main>") < html.index("<footer>")
    assert 'data-block="important"' not in html or block < html.index('data-block="important"')
    assert '<li data-source="closing" dir="auto">Ameliyat gerekir mi? İlacımı bırakmalı mıyım?</li>' in html
    assert got["red"] is False
    # A Turkish session's questions are Turkish already: no translation is asked for, none is marked.
    assert "/internal/translate" not in pod.inference.paths()
    assert not any(
        "machine_translated" in q or "text_tr" in q for q in got["content"]["_onvizit"]["patient_questions"]
    )
    assert "çeviri" not in html
    # Never an answer: no answer_recorded for it, the words only in the vault.
    events = await pod.fetch("SELECT type, payload FROM events WHERE session_id = $1", sid)
    assert not any("Ameliyat" in str(e["payload"]) for e in events)
    assert sum(e["type"] == "closing_question_answered" for e in events) == 1


async def test_yok_asks_nothing_and_the_section_is_left_out(pod_factory) -> None:
    one = case(IdentityGenerator(seed=82), "dahiliye", age=45, sex="F")
    two = case(IdentityGenerator(seed=83), "dahiliye", age=50, sex="M")
    pod = pod_factory(one, two, inference=SideInference(replies=[None]))
    for who, (words, skipped) in ((one, ("yok, teşekkürler", False)), (two, (None, True))):
        sid, state = await pod.begin(who.person.tc)
        await _to_closing(pod, sid, await pod.narrate(sid, "Birkaç gündür halsizim."))
        assert (await _reply(pod, sid, words, skipped))["screen"] == "story"
        got = await _content(pod, who.person.tc)
        assert "patient_questions" not in got["content"]["_onvizit"]
        assert 'data-block="patient_questions"' not in got["html"]


async def test_never_in_a_red_session(pod_factory) -> None:
    one = case(IdentityGenerator(seed=84), "dahiliye", age=61, sex="M")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(
        sid, await pod.narrate(sid, "Birkaç gündür halsizim."), {"blood_vomit_stool": "yes"}
    )
    assert (await pod.row(one.person.tc))["red"] is True
    assert state["screen"] == "story" and "dq-1" not in pod.asked


LANGUAGES: dict[str, Any] = {"booth_languages": "tr,en,ar", "allow_unreviewed_translations": True}
ASKED_EN = "Will I need surgery? Should I stop my pills?"
TURKISH = "Ameliyat gerekir mi? İlaçlarımı bırakmalı mıyım?"


@dataclass
class TranslateInference(SideInference):
    """The translation lane (owner decision 118): ``translations`` in order, or ``down`` for no answer."""

    translations: list[str | None] = field(default_factory=lambda: [TURKISH])
    down: bool = False
    translate_requests: list[dict[str, Any]] = field(default_factory=list)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/translate":
            body = json.loads(request.content)
            self.calls.append((request.url.path, body))
            self.translate_requests.append(body)
            if self.down:
                return httpx.Response(503, json={"error": {"code": "unavailable"}})
            out = (self.translations + [None] * len(body["texts"]))[: len(body["texts"])]
            return httpx.Response(
                200,
                json={
                    "translations": out,
                    "validator": "question-translation-guard.v1",
                    "rejected": [[] if t else ["empty"] for t in out],
                    "run_id": body["run_id"],
                },
            )
        return await super().handle(request)


async def _asked_in(pod: Any, tc: str, language: str, words: str, scopes: list[str] | None = None) -> str:
    found = await pod.lookup(tc)
    r = await pod.session(found["lookup_id"], language=language)
    assert r.status_code == 201, r.text
    sid = r.json()["session_id"]
    scopes = scopes or [HEALTH_DATA, AI_CROSS_BORDER]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": f"kvkk-2026-01:{language}",  # the text the patient read, in their language
            "scopes": scopes,
            "text_sha256": dict.fromkeys(scopes, TEXT_HASH),
        },
    )
    assert r.status_code == 200, r.text
    state = r.json()
    state = await pod.drive(sid, await pod.narrate(sid, "I have been tired for a few days."), until="dq-1")
    assert state["question"]["item_id"] == "dq-1" and state["question"]["language"] == language
    assert (await _reply(pod, sid, words))["screen"] == "story"
    return sid


async def test_a_question_in_another_language_is_written_with_its_turkish_translation(pod_factory) -> None:
    """Owner decision 118: the doctor reads the patient's questions in Turkish; the patient's own words
    stay beside the translation, which is marked as a machine translation. Asked once: a later write
    of the same session reuses it."""
    one = case(IdentityGenerator(seed=85), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=TranslateInference(replies=[None]), **LANGUAGES)
    sid = await _asked_in(pod, one.person.tc, "en", ASKED_EN)
    got = await _content(pod, one.person.tc)
    (question,) = got["content"]["_onvizit"]["patient_questions"]
    assert question["source"] == "closing" and question["at"]
    assert (question["text"], question["text_tr"], question["machine_translated"]) == (
        ASKED_EN,
        TURKISH,
        True,
    )
    html = got["html"]
    assert f'<span dir="auto">{TURKISH}</span><span class="orig" dir="auto">{ASKED_EN}</span>' in html
    assert '<span class="mt">makine çevirisi</span>' in html
    # What the lane was asked: the session's language, the patient's words, a short deadline, the
    # identifiers to mask (never the TC in a text).
    (asked,) = pod.inference.translate_requests
    assert asked["language"] == "en" and asked["texts"] == [ASKED_EN]
    assert asked["ai_processing_cross_border"] is True and asked["deadline_ms"] <= 3000
    assert one.person.tc not in json.dumps(asked["texts"])
    # The story decision writes the row again: the translation is kept, the lane is not asked again.
    story = (await pod.story(sid)).json()
    assert (await pod.decide(sid, story["story_sha256"])).status_code == 200
    again = await _content(pod, one.person.tc)
    assert again["content"]["_onvizit"]["approval"]["story_approved"] is True
    assert again["content"]["_onvizit"]["patient_questions"] == [question]
    assert len(pod.inference.translate_requests) == 1


async def test_without_a_usable_translation_the_patients_words_are_written_alone(pod_factory) -> None:
    """The lane down, a translation the check refuses, or no AI consent: the original only, marked
    ``machine_translated: false``; the write is never refused nor held up for it."""
    people = [case(IdentityGenerator(seed=86 + n), "dahiliye", age=40 + n, sex="M") for n in range(3)]
    for who, inference, scopes in (
        (people[0], TranslateInference(replies=[None], down=True), None),
        (people[1], TranslateInference(replies=[None], translations=["<b>Ameliyat</b> gerekir mi?"]), None),
        (people[2], TranslateInference(replies=[None]), [HEALTH_DATA]),
    ):
        pod = pod_factory(who, inference=inference, **LANGUAGES)
        await _asked_in(pod, who.person.tc, "ar", "هل أحتاج إلى عملية؟", scopes=scopes)
        got = await _content(pod, who.person.tc)
        (question,) = got["content"]["_onvizit"]["patient_questions"]
        assert question["machine_translated"] is False and "text_tr" not in question
        assert question["text"] == "هل أحتاج إلى عملية؟"
        assert '<span class="mt">Türkçe çevirisi yok</span>' in got["html"]
        assert "makine çevirisi" not in got["html"]
        assert bool(inference.translate_requests) is (scopes is None)


async def test_the_questions_show_on_the_patients_own_summary(pod_factory) -> None:
    """Owner decision (2026-12-24): the questions for the doctor are on the patient's end summary too, in
    their own words as stored, the side question first; a session with none has an empty list."""
    one = case(IdentityGenerator(seed=82), "dahiliye", age=52, sex="M")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until="allergies")
    assert (await _ask(pod, sid, "allergies", "bu ciddi mi"))["intent"] == "side_question"
    r = await pod.client.get(f"/api/v1/sessions/{sid}/state")
    await _to_closing(pod, sid, r.json())
    assert (await _reply(pod, sid, "İlacımı bırakmalı mıyım?"))["screen"] == "story"
    story = await pod.story(sid)
    assert story.status_code == 200, story.text
    assert story.json()["patient_questions"] == ["bu ciddi mi", "İlacımı bırakmalı mıyım?"]


async def test_no_questions_no_section_on_the_summary(pod_factory) -> None:
    one = case(IdentityGenerator(seed=83), "dahiliye", age=40, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    await _to_closing(pod, sid, await pod.narrate(sid, "Birkaç gündür halsizim."))
    assert (await _reply(pod, sid, "yok"))["screen"] == "story"
    story = await pod.story(sid)
    assert story.status_code == 200, story.text
    assert story.json()["patient_questions"] == []


async def test_a_symptom_told_at_the_closing_question_goes_into_the_oyku(pod_factory) -> None:
    """Form audit 2026-12-24 (C-FORM item 2): a closing reply that asks nothing ("Dün akşam da biraz kan
    gördüm.") ends the doctor's öykü (9900_TC) in the patient's words and is no longer listed as a
    question; the story decision approves the same öykü (#314). Never red from it."""
    one = case(IdentityGenerator(seed=91), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until="allergies")
    await _to_closing(pod, sid, state)
    told = "Dün akşam da biraz kan gördüm."
    assert (await _reply(pod, sid, told))["screen"] == "story"
    got = await _content(pod, one.person.tc)
    assert "patient_questions" not in got["content"]["_onvizit"]
    oyku = got["content"]["frmnewcomplaint"]["9900_TC"]
    assert oyku.endswith(f"Görüşmenin sonunda şunu da ekledi: «{told}»"), oyku
    assert got["red"] is False
    story = (await pod.story(sid)).json()
    assert (await pod.decide(sid, story["story_sha256"])).status_code == 200
    again = await _content(pod, one.person.tc)
    assert again["content"]["_onvizit"]["approval"]["story_approved"] is True
    assert again["content"]["frmnewcomplaint"]["9900_TC"] == oyku


async def test_the_summary_lists_exactly_the_doctors_questions(pod_factory) -> None:
    """C-MED gate (2026-12-24): the patient's end summary lists the doctor's own question list, not a second
    one. A symptom told at the closing question ("Dün akşam kan gördüm.") goes into the öykü and is not
    listed as a question on either side."""
    one = case(IdentityGenerator(seed=92), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    await _to_closing(pod, sid, await pod.narrate(sid, "Birkaç gündür halsizim."))
    assert (await _reply(pod, sid, "Dün akşam kan gördüm."))["screen"] == "story"
    assert (await pod.story(sid)).json()["patient_questions"] == []
    got = await _content(pod, one.person.tc)
    assert "patient_questions" not in got["content"]["_onvizit"]


async def test_a_symptom_with_a_question_reads_as_on_the_doctors_form(pod_factory) -> None:
    """C-MED gate: "kan gördüm, bu önemli mi?" is in the öykü, and the summary's list is exactly the doctor's
    list for it (whatever ``split_closing`` keeps there)."""
    one = case(IdentityGenerator(seed=93), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    await _to_closing(pod, sid, await pod.narrate(sid, "Birkaç gündür halsizim."))
    said = "kan gördüm, bu önemli mi?"
    assert (await _reply(pod, sid, said))["screen"] == "story"
    mine = (await pod.story(sid)).json()["patient_questions"]
    got = await _content(pod, one.person.tc)
    doctors = [q["text"] for q in got["content"]["_onvizit"].get("patient_questions", [])]
    assert mine == doctors
    assert said in got["content"]["frmnewcomplaint"]["9900_TC"]


async def test_the_booths_side_reply_never_joins_the_patients_questions(pod_factory) -> None:
    """C-MED gate: only the patient's own stored words are listed; the booth's answer to a side question is
    never among them."""
    one = case(IdentityGenerator(seed=94), "dahiliye", age=52, sex="M")
    pod = pod_factory(one, inference=SideInference(replies=[VARIATION]))
    sid, state = await pod.begin(one.person.tc)
    await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until="allergies")
    assert (await _ask(pod, sid, "allergies", "bu ciddi mi"))["intent"] == "side_question"
    r = await pod.client.get(f"/api/v1/sessions/{sid}/state")
    await _to_closing(pod, sid, r.json())
    assert (await _reply(pod, sid, "yok"))["screen"] == "story"
    listed = (await pod.story(sid)).json()["patient_questions"]
    assert listed == ["bu ciddi mi"]
    assert all(VARIATION not in q for q in listed)
