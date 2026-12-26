"""Every booth language end to end at the API: the patient hears, reads and approves in their own language
(tr, en, ar, ru); the doctor reads Turkish whatever the patient's language.

* the pod (flow 2): the questions in the session language; the story read back in that language from the
  signed template lines (never a model, never Turkish); the pre-visit row, its note (``9900_TC``), its page
  and the staff view in Turkish, with the patient's own free-text words kept as said and marked
  "(hastanın kendi dilinde)"; the approval records the language approved and the hash of the doctor's
  Turkish text, and the story states the same facts in every language;
* the cloud (flow 1): the questions and the read-back in the session language, the staff view Turkish, the
  approval recording the language.

Every identity is generated at run time."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry, onset_subject
from onvizit_protocols.phrases import load_phrases
from onvizit_protocols.previsit import OWN_LANGUAGE_TR
from onvizit_protocols.story import readback_closing
from sqlalchemy import select

from onvizit_api import admin_runtime
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from onvizit_api.models import Event
from onvizit_api.previsit_flow import previsit_id_of
from tests.conftest import client_for
from tests.pod import PACKS, PodInference, case
from tests.test_languages import ALL, _app, answer, safe_value, to_questions_in

pytestmark = pytest.mark.integration

LANGS = ("tr", "en", "ar", "ru")
DEPARTMENT = "dahiliye"
NARRATIVE = {
    "tr": "Birkaç gündür midem ağrıyor.",
    "en": "My stomach has been hurting for a few days.",
    "ar": "معدتي تؤلمني منذ بضعة أيام.",
    "ru": "Уже несколько дней болит живот.",
}
FREE = {
    "tr": "Ek bilgim yok.",
    "en": "Nothing more to add.",
    "ar": "لا شيء آخر أضيفه.",
    "ru": "Больше нечего добавить.",
}
#: Letters only Turkish has (a Turkish line in an English or Russian text would carry one).
TURKISH_ONLY = re.compile(r"[ğşıİĞŞ]")
SCRIPT = {"ar": re.compile(r"[\u0600-\u06FF]"), "ru": re.compile(r"[\u0400-\u04FF]")}
REGISTRY = PackRegistry.load(PACKS)


def _in_language(text: str, lang: str) -> bool:
    if lang == "tr":
        return True
    return not TURKISH_ONLY.search(text) and (lang not in SCRIPT or bool(SCRIPT[lang].search(text)))


def _texts(lang: str, department: str = DEPARTMENT) -> set[str]:
    """Every signed patient text of the department in ``lang`` (questions, options, help, wordings) and the
    booth's signed phrases in it (the closing question)."""
    phrases = {p.text for p in load_phrases(PACKS.parent / "phrases", lang).phrases}
    # Kit 3f.2e (SIGNOFF row 42, C-MED and owner signed): the Turkish onset question names the complaint.
    onset = onset_subject.SIGNED_TR if lang == "tr" else frozenset()
    return {c.text for c in REGISTRY.localized(department, lang).clips.values()} | phrases | onset


async def _visit(pod: Any, tc: str, lang: str) -> tuple[str, dict[str, Any], list[str]]:
    """Lookup → session in ``lang`` → consent → narrative → every question answered → the story screen.
    Returns the session, its state and the question texts the patient was shown."""
    found = await pod.lookup(tc)
    r = await pod.session(found["lookup_id"], "c1", language=lang)
    assert r.status_code == 201, r.text
    sid = r.json()["session_id"]
    scopes = [HEALTH_DATA, AI_CROSS_BORDER]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": "kvkk-2026-01" if lang == "tr" else f"kvkk-2026-01:{lang}",
            "scopes": scopes,
            "text_sha256": dict.fromkeys(scopes, "a" * 64),
        },
    )
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["language"] == lang and state["screen"] == "narrative"
    state = await pod.narrate(sid, NARRATIVE[lang])
    shown: list[str] = []
    for n in range(200):
        if state["screen"] == "confirm":
            pending = state["pending_confirmations"]
            decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in pending]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
            state = r.json()
            continue
        if state["screen"] != "question":
            break
        q = state["question"]
        shown.append(q["text_tr"])
        value = FREE[lang] if q["kind"] == "free_text" else safe_value(q)
        state = await pod.answer(sid, q["item_id"], value, n)
    assert state["screen"] == "story", state["screen"]
    return sid, state, shown


@pytest.fixture
async def visits(pod_factory) -> dict[str, dict[str, Any]]:
    """One finished, approved visit per booth language, each with its own appointment."""
    gen = IdentityGenerator(seed=2212)
    cases = {lang: case(gen, DEPARTMENT, age=47, sex="F") for lang in LANGS}
    pod = pod_factory(*cases.values(), inference=PodInference(texts="lane"), booth_languages=ALL)
    out: dict[str, dict[str, Any]] = {}
    for lang, one in cases.items():
        before = len(pod.inference.calls)
        sid, _, shown = await _visit(pod, one.person.tc, lang)
        story = (await pod.story(sid)).json()
        lanes = [path for path, _ in pod.inference.calls[before:]]
        r = await pod.decide(sid, story["story_sha256"])
        assert r.status_code == 200, r.text
        await pod.settle()
        row = await pod.row(one.person.tc)
        out[lang] = {"pod": pod, "sid": sid, "shown": shown, "story": story, "lanes": lanes, "row": row}
    return out


async def test_the_questions_are_asked_in_the_patients_language(visits) -> None:
    for lang, v in visits.items():
        assert v["shown"], lang
        signed = _texts(lang)
        # Every question is a signed text of the pack in the session language; none is Turkish.
        assert [t for t in v["shown"] if t not in signed] == [], lang
        assert all(_in_language(t, lang) for t in v["shown"]), lang


async def test_the_story_is_read_back_in_the_patients_language_from_signed_lines(visits) -> None:
    for lang, v in visits.items():
        story = v["story"]
        assert story["language"] == lang
        assert _in_language(story["text"], lang), (lang, story["text"])
        # The patient's own words, as said, in their story.
        assert NARRATIVE[lang].rstrip(".").lower() in story["text"].lower(), lang
        for sentence in story["sentences"]:
            # The words the booth highlights while the sentence is read: the sentence itself, in order.
            assert " ".join(sentence["words"]) == " ".join(sentence["text"].split()), lang
        # A story in another language is the signed template lines in it: no model is asked for it.
        assert ("/internal/story" in v["lanes"]) is (lang == "tr"), lang
        assert "/internal/note" in v["lanes"], lang
        assert v["row"]["patient_story"] == story["text"]
        # Owner-signed plain read-back (2026-12-24): one closing line at the end, with no facts (no «Düzelt»),
        # in the session language; not part of the stored story.
        last = story["sentences"][-1]
        assert last["fact_ids"] == [] and last["text"] == readback_closing(lang), (lang, last)
        assert last["text"] not in story["text"], lang


async def test_the_story_and_the_doctors_note_state_the_same_facts(visits) -> None:
    """The version the patient approved (their language) and the Turkish text written for the doctor come
    from the same confirmed facts: every fact the story states, the note states with the same polarity."""
    for lang, v in visits.items():
        flow = v["pod"].services.previsit
        svc = flow._booth()
        async with v["pod"].services.sessionmaker() as db:
            loaded = await svc.load(db, uuid.UUID(v["sid"]))
            m = await flow._materials(svc, db, loaded, previsit_id_of(loaded))
        story = {i: p for i, p in m.texts["story"]["fact_polarity"]}
        note = {i: p for i, p in m.texts["note"]["fact_polarity"]}
        assert story and all(note.get(i) == p for i, p in story.items()), lang
        assert sorted(story) == sorted({i for s in v["story"]["sentences"] for i in s["fact_ids"]}), lang
        assert m.texts["story"]["story_sha256"] == v["story"]["story_sha256"]
        # The doctor's note comes from the Turkish fact sheet whatever the session language.
        labels = {i.label_tr for i in m.pack.items.values()}
        assert all(f["label_tr"] in labels for f in m.sheets.note["facts"]), lang


async def test_the_doctor_reads_turkish_whatever_the_patients_language(visits) -> None:
    for lang, v in visits.items():
        row = v["row"]
        content = json.loads(row["content_json"])
        extras = content["_onvizit"]
        note = content["frmnewcomplaint"]["9900_TC"]
        complaint = content["frmnewcomplaint"]["complaintdefination"]
        assert extras["language"] == lang
        # The note is the Turkish pack's text; the patient's own words stay as said, marked when not Turkish.
        assert NARRATIVE[lang].rstrip(".") in note
        assert (f"({OWN_LANGUAGE_TR})" in note) is (lang != "tr"), (lang, note)
        assert (f"({OWN_LANGUAGE_TR})" in complaint) is (lang != "tr"), (lang, complaint)
        bare = note.replace(NARRATIVE[lang].rstrip("."), "").replace(FREE[lang].rstrip("."), "")
        assert not SCRIPT["ar"].search(bare) and not SCRIPT["ru"].search(bare), (lang, note)
        if lang != "tr":
            assert not re.search(r"\b(You|you|your|Your)\b", bare), note
        # The page is Turkish and says the conversation's language.
        assert row["html"].startswith('<!DOCTYPE html>\n<html lang="tr"')
        assert ("Görüşme dili" in row["html"]) is (lang != "tr")
        # The approval: the version the patient approved (their language) and the doctor's Turkish text of
        # the same facts.
        approval = extras["approval"]
        assert approval["story_approved"] is True and approval["language"] == lang
        assert approval["story_sha256"] == v["story"]["story_sha256"]
        assert approval["note_sha256"] == hashlib.sha256(note.encode("utf-8")).hexdigest()
        assert approval["fact_ids"] == sorted({i for s in v["story"]["sentences"] for i in s["fact_ids"]})


async def test_the_decision_event_records_both_versions(visits) -> None:
    for lang, v in visits.items():
        services = v["pod"].services
        query = select(Event).where(Event.session_id == v["sid"], Event.type == "story_decided")
        async with services.sessionmaker() as db:
            events = (await db.execute(query)).scalars().all()
        [decided] = events
        content = json.loads(v["row"]["content_json"])
        assert decided.payload["language"] == lang
        assert decided.payload["story_sha256"] == v["story"]["story_sha256"]
        assert decided.payload["note_sha256"] == content["_onvizit"]["approval"]["note_sha256"]


async def test_the_staff_view_is_turkish_with_the_patients_words_marked(visits, staff_headers) -> None:
    for lang, v in visits.items():
        r = await v["pod"].client.get(f"/api/v1/sessions/{v['sid']}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        items = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        complaint = items["chief_complaint"]
        assert complaint["label_tr"] == REGISTRY.pack(DEPARTMENT).items["chief_complaint"].label_tr
        assert NARRATIVE[lang] in complaint["value_tr"]
        assert complaint["value_tr"].endswith(f"({OWN_LANGUAGE_TR})") is (lang != "tr")
        coded = [i for i in items.values() if i["status"] == "answered" and i["item_id"] != "chief_complaint"]
        # Coded answers read the Turkish pack's words (no English, Arabic or Russian letters).
        assert coded and all(
            not SCRIPT["ar"].search(str(i["value_tr"])) and not SCRIPT["ru"].search(str(i["value_tr"]))
            for i in coded
            if FREE[lang] not in str(i["value_tr"])
        ), lang


# ── the cloud flow ─────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
async def cloud(db_url, tmp_path, issuer, inference):
    app, net = await _app(db_url, tmp_path, issuer, inference, booth_languages=ALL)
    inference.rank_status = 500
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


@pytest.mark.parametrize("lang", LANGS)
async def test_a_cloud_visit_in_each_language(cloud, staff_headers, lang: str) -> None:
    async with client_for(cloud) as client:
        sid, state = await to_questions_in(client, staff_headers, lang)
        assert state["language"] == lang
        signed = _texts(lang, "kardiyoloji")
        n = 0
        while state["screen"] == "question":
            n += 1
            assert n < 80
            assert state["question"]["text_tr"] in signed, state["question"]["text_tr"]
            r = await answer(client, sid, state["question"], safe_value(state["question"]), n)
            assert r.status_code == 200, r.text
            state = r.json()
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        state = (
            await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        ).json()
        assert state["screen"] == "summary"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        assert summary["language"] == lang and _in_language(summary["readback_text_tr"], lang)
        staff = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        rows = {i["item_id"]: i for s in staff["sections"] for i in s["items"]}
        complaint = rows["chief_complaint"]
        assert complaint["label_tr"] == REGISTRY.pack("kardiyoloji").items["chief_complaint"].label_tr
        assert complaint["value_tr"].endswith(f"({OWN_LANGUAGE_TR})") is (lang != "tr")
        r = await client.post(
            f"/api/v1/sessions/{sid}/summary/approve",
            json={"section_ids": "all", "document_hash": summary["document_hash"]},
        )
        assert r.status_code == 200, r.text
        query = select(Event).where(Event.session_id == sid, Event.type == "summary_approved")
        async with cloud.state.services.sessionmaker() as db:
            approved = (await db.execute(query)).scalar_one()
        assert approved.payload["language"] == lang


# ── units ──────────────────────────────────────────────────────────────────────────────────────────


def test_the_speech_probe_keeps_the_voice_of_each_language_in_its_closed_shape() -> None:
    body = {
        "ok": True,
        "code": None,
        "latency_ms": 12,
        "languages": {
            "tr": {"voice": "vela-tr", "own_voice": True, "language": "tr-TR"},
            "ar": {"voice": "default", "own_voice": False, "language": "ar"},
            "de": {"voice": "x", "own_voice": True, "language": "de"},
            "ru": {"voice": "v", "own_voice": "yes", "language": "ru"},
        },
        "notes": ["ar: no voice in tts.voices; spoken with tts.voice", 7],
    }
    out = admin_runtime.remote_result("tts", (200, body), 0.0)
    assert out["languages"] == {
        "tr": {"voice": "vela-tr", "own_voice": True, "language": "tr-TR"},
        "ar": {"voice": "default", "own_voice": False, "language": "ar"},
    }
    assert out["notes"] == ["ar: no voice in tts.voices; spoken with tts.voice"]
    assert "languages" not in admin_runtime.remote_result("stt", (200, body), 0.0)


def test_the_host_speaks_the_patients_language_and_never_a_rewritten_turkish_line() -> None:
    from onvizit_api import settings_registry as reg

    values = reg.defaults()
    shown = reg.presentation(values)
    assert shown["host"]["intro_lines"][0] == "Merhaba, hoş geldiniz! Ben Viva."
    for lang, first in (
        ("en", "Hello, welcome! I'm Viva."),
        ("ar", "مرحبًا، أهلًا وسهلًا بكم! أنا فيفا."),
        ("ru", "Здравствуйте, добро пожаловать! Я Вива."),
    ):
        own = shown["languages"][lang]
        assert own["intro_lines"][0] == first and len(own["intro_lines"]) == len(shown["host"]["intro_lines"])
        assert all(values["colleague.name"] in line for line in own["intro_lines"][2:])
        assert own["handover_line"] and own["return_line"]
    rewritten = reg.presentation(
        {**values, "host.intro_lines": ["Hoş geldiniz.", values["host.intro_lines"][0]]}
    )
    # A line with no signed translation is left out, never said in Turkish.
    assert rewritten["languages"]["en"]["intro_lines"] == ["Hello, welcome! I'm Viva."]
