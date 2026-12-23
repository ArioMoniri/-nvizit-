"""RB-27: the doctor note and the patient story on the API side.

The API sends confirmed facts only, checks what comes back, falls back to the signed templates on
its own when the inference service does not answer, makes note and story state the same facts, and
stores each text once: a replay reads the stored text and never calls inference.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from functools import cache
from pathlib import Path
from typing import Any

import httpx
import pytest
from onvizit_protocols import PackRegistry
from onvizit_protocols.story import fact_sheet, note_text
from onvizit_protocols.summary import build_patient_summary

from onvizit_api.crypto import LocalKeyProvider
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.inference import InferenceClient
from onvizit_api.model_text import (
    MemoryTextStore,
    VaultTextStore,
    local_template,
    note_and_story,
    text_key,
    usable,
)
from onvizit_api.vault import PiiVault

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
# Role words only, as the synthetic identities of tools/devtools.
IDENTIFIERS = ["Deneme Hasta-001"]
ANSWERS = {
    "chief_complaint": "başım dönüyor, ayakta duramıyorum",
    "dizziness": "yes",
    "worst_headache": "no",
    "severe_bleeding": "no",
    "allergies": "no",
}


@cache
def registry() -> PackRegistry:
    return PackRegistry.load(PACKS)


def sheets(told: bool = False) -> dict[str, dict[str, Any]]:
    pack = registry().pack("noroloji")
    answers = {
        k: {"value": v, "evidence": [{"kind": "answer", "ref": "event:1"}]} for k, v in ANSWERS.items()
    }
    out = {}
    for kind, voice in (("note", "staff"), ("story", "patient")):
        summary = build_patient_summary(pack, list(answers), answers, [], set(), "GREEN", voice=voice)
        rows = [i for sec in summary["sections"] for i in sec["items"]]
        if told:  # told by the patient, not confirmed (P2)
            rows.append(
                {"item_id": "seizure", "label_tr": "Nöbet", "value_tr": "Evet", "status": "told_unconfirmed"}
            )
        out[kind] = fact_sheet(pack, rows, answers, voice=voice)
    return out


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Inference:
    """The inference service double: answers the two lanes from the request it was sent."""

    def __init__(self, *, status: int = 200, tamper: Any = None) -> None:
        self.status = status
        self.tamper = tamper
        self.requests: list[tuple[str, dict[str, Any]]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        kind = request.url.path.rsplit("/", 1)[-1]
        self.requests.append((kind, body))
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": "down"})
        out = local_template(
            kind, {"facts": body["facts"], "templates": body["templates"]}, body["identifiers"]
        )
        if not body["force_template"]:
            # one model-worded sentence in place of the template of the same fact
            for s in out["sentences"]:
                if s["fact_ids"] == ["dizziness"]:
                    text = "Hasta baş dönmesi tarif ediyor." if kind == "note" else "Başım dönüyor."
                    s.update(text=text, text_sha256=sha(text), origin="model")
            out["mode"] = "mixed"
        out["run_id"] = body["run_id"]
        out["prompt"] = "note.v1" if kind == "note" else "patient_story.v1"
        if kind == "note":
            out["oyku"] = note_text((s["step"], s["text"]) for s in out["sentences"])
            out["oyku_sha256"] = sha(out["oyku"])
            out["note"] = {"mode": out["mode"], "prompt": out["prompt"], "run_id": out["run_id"]}
        else:
            out["text"] = " ".join(s["text"] for s in out["sentences"])
            out["story_sha256"] = sha(out["text"])
        if self.tamper is not None:
            self.tamper(kind, out)
        return httpx.Response(200, json=out)

    def client(self) -> InferenceClient:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        return InferenceClient("http://inference.test", "token", http)


SID = uuid.UUID("00000000-0000-7000-8000-000000000001")


async def run(inference: Inference, store: Any = None, **kw: Any) -> dict[str, dict[str, Any]]:
    return await note_and_story(
        store if store is not None else MemoryTextStore(),
        inference.client(),
        SID,
        kw.pop("sheets", None) or sheets(),
        IDENTIFIERS,
        **kw,
    )


async def test_both_lanes_are_called_with_confirmed_facts_only() -> None:
    inference = Inference()
    out = await run(inference, sheets=sheets(told=True), judge_votes=3)
    assert sorted(k for k, _ in inference.requests) == ["note", "story"]
    for _, body in inference.requests:
        assert {f["id"] for f in body["facts"]} == set(ANSWERS)
        assert "seizure" not in json.dumps(body, ensure_ascii=False) and "Nöbet" not in json.dumps(
            body, ensure_ascii=False
        )
        assert body["judge_votes"] == 3 and body["force_template"] is False
        assert body["identifiers"] == IDENTIFIERS
    assert out["note"]["mode"] == "mixed" and out["story"]["mode"] == "mixed"
    assert "Hasta baş dönmesi tarif ediyor." in out["note"]["oyku"]
    assert "Başım dönüyor." in out["story"]["text"]
    assert out["note"]["note"]["prompt"] == "note.v1"


async def test_a_replay_reads_the_stored_text_and_never_calls_inference() -> None:
    store = MemoryTextStore()
    first = await run(Inference(), store)
    again = Inference()
    replayed = await run(again, store)
    assert again.requests == []
    assert replayed == first
    # the same facts with the model down: still the stored text, word for word
    down = Inference(status=503)
    assert await run(down, store) == first and down.requests == []


async def test_changed_facts_are_a_new_text() -> None:
    store = MemoryTextStore()
    await run(Inference(), store)
    changed = sheets()
    for sheet in changed.values():
        sheet["facts"] = [dict(f, value_tr="Hayır") if f["id"] == "dizziness" else f for f in sheet["facts"]]
    assert text_key("note", changed["note"]) != text_key("note", sheets()["note"])
    again = Inference()
    await run(again, store, sheets=changed)
    assert sorted(k for k, _ in again.requests) == ["note", "story"]


@pytest.mark.parametrize("status", [503, 500, 404])
async def test_inference_down_gives_the_signed_templates_locally(status: int) -> None:
    out = await run(Inference(status=status))
    note, story = out["note"], out["story"]
    assert note["mode"] == "template" and story["mode"] == "template"
    assert note["degraded"] is True and story["degraded"] is True
    assert note["yakinma"]["text"] == "başım dönüyor, ayakta duramıyorum"
    assert note["oyku"].startswith("Şikâyet ve seyir: Hasta şikâyetini kendi sözleriyle şöyle anlatıyor:")
    assert "Eşlik eden belirtiler: Baş dönmesi olduğunu belirtiyor." in note["oyku"]
    assert story["text"].startswith("Şikâyetinizi kendi sözlerinizle şöyle anlattınız:")
    assert [s["n"] for s in story["sentences"]] == list(range(1, len(story["sentences"]) + 1))
    for s in story["sentences"]:
        assert set(s) >= {"n", "text", "text_sha256", "origin", "fact_ids", "recordable"}
        assert s["origin"] == "template" and s["text_sha256"] == sha(s["text"])
    assert story["story_sha256"] == sha(story["text"])
    assert note["fact_polarity"] == story["fact_polarity"]


def _drop_a_negative(kind: str, out: dict[str, Any]) -> None:
    if kind == "story":
        out["sentences"] = [s for s in out["sentences"] if s["fact_ids"] != ["worst_headache"]]
        out["fact_polarity"] = [p for p in out["fact_polarity"] if p[0] != "worst_headache"]


def _flip_a_polarity(kind: str, out: dict[str, Any]) -> None:
    if kind == "story":
        out["fact_polarity"] = [[i, "yes" if i == "worst_headache" else p] for i, p in out["fact_polarity"]]


def _invent_a_fact(kind: str, out: dict[str, Any]) -> None:
    if kind == "note":
        text = "Nöbet geçirmiş."
        out["sentences"].append(
            {
                "n": 99,
                "text": text,
                "text_sha256": sha(text),
                "origin": "model",
                "fact_ids": ["seizure"],
                "recordable": True,
                "step": "symptoms",
            }
        )


def _break_a_hash(kind: str, out: dict[str, Any]) -> None:
    if kind == "note":
        out["sentences"][0]["text"] = "Başka bir cümle."


def _reword_a_template(kind: str, out: dict[str, Any]) -> None:
    if kind == "story":
        for s in out["sentences"]:
            if s["fact_ids"] == ["worst_headache"]:
                s.update(
                    text="Hayatımın en şiddetli baş ağrısı.",
                    text_sha256=sha("Hayatımın en şiddetli baş ağrısı."),
                )


@pytest.mark.parametrize(
    "tamper", [_drop_a_negative, _flip_a_polarity, _invent_a_fact, _break_a_hash, _reword_a_template]
)
async def test_an_answer_that_does_not_hold_makes_both_texts_fall_back(tamper: Any) -> None:
    out = await run(Inference(tamper=tamper))
    assert out["note"]["mode"] == "template" and out["story"]["mode"] == "template"
    assert out["note"]["fact_polarity"] == out["story"]["fact_polarity"]
    assert "Nöbet" not in out["note"]["oyku"]
    assert "Hayatının en şiddetli baş ağrısı olmadığını belirttiniz." in out["story"]["text"]


def test_usable_refuses_a_model_sentence_over_a_fixed_fact() -> None:
    sheet = sheets()["note"]
    good = local_template("note", sheet, IDENTIFIERS)
    assert usable("note", good, sheet)
    for s in good["sentences"]:
        if s["fact_ids"] == ["worst_headache"]:
            s["origin"] = "model"
    assert not usable("note", good, sheet)


def test_a_sentence_with_an_identifier_is_not_recordable_in_the_local_fallback() -> None:
    sheet = {
        "facts": [
            {
                "id": "x",
                "label_tr": "Not",
                "value_tr": "Deneme ile geldim",
                "polarity": "value",
                "classes": [],
            }
        ],
        "templates": [{"fact_ids": ["x"], "step": "other", "text": "Not: Deneme ile geldim."}],
    }
    assert [s["recordable"] for s in local_template("story", sheet, IDENTIFIERS)["sentences"]] == [False]
    assert [s["recordable"] for s in local_template("story", sheets()["story"], IDENTIFIERS)["sentences"]][0]


async def test_the_vault_store_keeps_each_text_once(db_url: str) -> None:
    engine = make_engine(db_url)
    sm = make_sessionmaker(engine)
    vault = PiiVault(LocalKeyProvider(b"k" * 32))
    try:
        async with sm() as db, db.begin():
            first = await run(Inference(), VaultTextStore(db, vault))
        async with sm() as db, db.begin():
            again = Inference()
            assert await run(again, VaultTextStore(db, vault)) == first
            assert again.requests == []
            store = VaultTextStore(db, vault)
            key = text_key("story", sheets()["story"])
            # a second write under the same key never replaces the stored text
            await store.put(SID, key, {"text": "başka"})
            assert await store.get(SID, key) == first["story"]
            assert await store.get(uuid.uuid4(), key) is None
        async with sm() as db:
            from sqlalchemy import text

            rows = (await db.execute(text("SELECT count(*) FROM readback_texts"))).scalar_one()
            assert rows == 2
            # the stored text is sealed: no plain sentence in the table that points to it
            sealed = (await db.execute(text("SELECT ciphertext FROM pii_vault"))).scalars().all()
            assert all(b"belirt" not in bytes(c) for c in sealed)
    finally:
        await engine.dispose()


def test_usable_refuses_a_malformed_answer() -> None:
    sheet = sheets()["story"]
    good = local_template("story", sheet, IDENTIFIERS)
    assert usable("story", good, sheet)
    assert not usable("story", None, sheet)
    assert not usable("story", {**good, "mode": "other"}, sheet)
    assert not usable("story", {**good, "sentences": []}, sheet)
    assert not usable("story", {**good, "sentences": [{**good["sentences"][0], "recordable": "yes"}]}, sheet)
    assert not usable("story", {**good, "sentences": good["sentences"][:-1]}, sheet)
    assert not usable("story", {**good, "text": good["text"] + " Ek."}, sheet)


async def test_a_text_without_a_run_id_is_still_stored(db_url: str) -> None:
    engine = make_engine(db_url)
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            store = VaultTextStore(db, PiiVault(LocalKeyProvider(b"k" * 32)))
            await store.put(SID, "k" * 64, {"text": "x", "run_id": "not-a-uuid"})
            assert await store.get(SID, "k" * 64) == {"text": "x", "run_id": "not-a-uuid"}
    finally:
        await engine.dispose()


# ---------------------------------------------------------------- what the row keeps


def sheets_of(answers: dict[str, Any], department: str = "genel") -> dict[str, dict[str, Any]]:
    from onvizit_protocols import previsit

    full = {k: {"value": v, "evidence": [{"kind": "answer", "ref": "event:1"}]} for k, v in answers.items()}
    made = previsit.sheets(registry().pack(department), full, active=full)
    return {"note": made.note, "story": made.story}


async def test_a_staff_only_fact_in_the_note_does_not_throw_the_model_text_away() -> None:
    """The booth's own markers (a blood thinner in the medicine list) are in the doctor's note and never
    in the patient's story; the two texts still state the same facts about what the patient said."""
    both = sheets_of(
        {**ANSWERS, "current_medicines": "yes", "medicine_list": "kumadin", "on_blood_thinner": "yes"}
    )
    note_only = {f["id"] for f in both["note"]["facts"]} - {f["id"] for f in both["story"]["facts"]}
    assert note_only == {"on_blood_thinner"}
    out = await run(Inference(), sheets=both)
    assert out["note"]["degraded"] is False and out["story"]["degraded"] is False
    assert out["note"]["mode"] == "mixed" and out["note"]["prompt"] == "note.v1"
    assert ["on_blood_thinner", "yes"] in out["note"]["fact_polarity"]


async def test_texts_that_disagree_on_a_shared_fact_still_fall_back() -> None:
    def flip(kind: str, out: dict[str, Any]) -> None:
        if kind == "note":
            assert ["severe_bleeding", "no"] in out["fact_polarity"]
            out["fact_polarity"] = [
                [i, "yes" if i == "severe_bleeding" else p] for i, p in out["fact_polarity"]
            ]

    both = sheets_of({**ANSWERS, "medicine_list": "kumadin", "on_blood_thinner": "yes"})
    out = await run(Inference(tamper=flip), sheets=both)
    assert out["note"]["degraded"] is True and out["story"]["degraded"] is True


def test_the_two_texts_agree_only_when_every_shared_fact_has_the_same_polarity() -> None:
    from onvizit_api.model_text import _agree

    both = {"note": {"facts": [{"id": "a"}, {"id": "s"}]}, "story": {"facts": [{"id": "a"}]}}
    note = {"fact_polarity": [["a", "no"], ["s", "yes"]]}
    assert _agree({"note": note, "story": {"fact_polarity": [["a", "no"]]}}, both)
    assert not _agree({"note": note, "story": {"fact_polarity": [["a", "yes"]]}}, both)
    assert not _agree({"note": note, "story": {"fact_polarity": []}}, both)
    assert not _agree({"note": note, "story": {"fact_polarity": [["a", "no"], ["b", "no"]]}}, both)


SAID = "Ben Deneme Hasta-001, kimlik numaram 10000000146, telefon 0532 000 00 00, karnım ağrıyor"


@pytest.mark.parametrize("status", [200, 503])
async def test_an_identity_or_phone_number_said_in_a_reply_is_not_kept_in_any_text(status: int) -> None:
    out = await run(Inference(status=status), sheets=sheets_of({**ANSWERS, "chief_complaint": SAID}))
    note, story = out["note"], out["story"]
    kept = [note["yakinma"]["text"], note["oyku"], story["text"], *(s["text"] for s in note["sentences"])]
    kept += [s["text"] for s in story["sentences"]]
    for text in kept:
        assert "10000000146" not in text and "0532 000 00 00" not in text and "Hasta-001" not in text
    assert "karnım ağrıyor" in note["yakinma"]["text"] and "karnım ağrıyor" in note["oyku"]
    assert "[KİMLİK]" in note["oyku"] and "[KİMLİK]" in story["text"]
    # every hash is the hash of the text that is kept
    assert note["oyku_sha256"] == sha(note["oyku"]) and story["story_sha256"] == sha(story["text"])
    assert note["yakinma"]["text_sha256"] == sha(note["yakinma"]["text"])
    assert all(s["text_sha256"] == sha(s["text"]) for s in [*note["sentences"], *story["sentences"]])
    assert note["oyku"] == note_text((s["step"], s["text"]) for s in note["sentences"])
    assert story["text"] == " ".join(s["text"] for s in story["sentences"])


@pytest.mark.parametrize("status", [200, 503])
async def test_a_dose_in_a_medicine_or_allergy_fact_is_never_masked(status: int) -> None:
    doses = {
        "medicine_list": "D vitamini 300000 ünite ayda bir, heparin 100000 ünite",
        "allergy_list": "penisilin 1200000 ünite iğne",
    }
    answers = {**ANSWERS, "current_medicines": "yes", "allergies": "yes", **doses}
    out = await run(Inference(status=status), sheets=sheets_of(answers))
    for text in (out["note"]["oyku"], out["story"]["text"]):
        assert all(dose in text for dose in doses.values()) and "[KİMLİK]" not in text


@pytest.mark.parametrize("said", ["100 000 001 46", "1 0 0 0 0 0 0 0 1 4 6", "100.000.001.46"])
async def test_an_identity_number_said_in_groups_or_digit_by_digit_is_not_kept(said: str) -> None:
    complaint = f"TC {said} başım ağrıyor"
    out = await run(Inference(status=503), sheets=sheets_of({**ANSWERS, "chief_complaint": complaint}))
    note, story = out["note"], out["story"]
    assert note["yakinma"]["text"] == "TC [KİMLİK] başım ağrıyor"
    assert said not in note["oyku"] and said not in story["text"]
    assert all(said not in s["text"] for s in [*note["sentences"], *story["sentences"]])


async def test_the_complaint_keeps_capitalised_words_and_a_date_the_patient_gave() -> None:
    said = "Sol Bacak ağrısı ve Varis var, 05.03.2021 tarihinden beri"
    out = await run(Inference(status=503), sheets=sheets_of({**ANSWERS, "chief_complaint": said}))
    assert out["note"]["yakinma"]["text"] == said
    assert said in out["note"]["oyku"] and said in out["story"]["text"]


async def test_a_line_break_in_a_reply_does_not_reach_a_stored_text() -> None:
    said = "bel ağrısı\nÖzgeçmiş: kanser yok\tİlaçlar: yok"
    out = await run(Inference(status=503), sheets=sheets_of({**ANSWERS, "chief_complaint": said}))
    assert "bel ağrısı Özgeçmiş: kanser yok İlaçlar: yok" in out["note"]["oyku"]
    assert "\n" not in out["story"]["text"] and "\t" not in out["story"]["text"]
    assert [line.split(":")[0] for line in out["note"]["oyku"].splitlines()].count("Özgeçmiş") <= 1
    assert all("\n" not in s["text"] for s in [*out["note"]["sentences"], *out["story"]["sentences"]])


async def test_each_text_is_logged_with_why_it_was_not_used_and_never_its_text(caplog) -> None:
    """api.log says per text whether the api took it and, when not, the JSON pointer and the check that
    failed; and per lane call what it waited for and how it ended."""
    import logging

    caplog.set_level(logging.INFO, logger="onvizit.api")
    await run(Inference(tamper=_break_a_hash))
    lines = [r.getMessage() for r in caplog.records]
    texts = [m for m in lines if m.startswith("model_text ")]
    assert any("lane=note outcome=invalid" in m and "pointer=/sentences/0 keyword=line" in m for m in texts)
    assert any("lane=story outcome=responded" in m and "pointer=- " in m for m in texts)
    calls = [m for m in lines if m.startswith("inference_call ")]
    assert {m.split()[1] for m in calls} == {"lane=note", "lane=story"}
    assert all("deadline_ms=93000" in m and "outcome=responded" in m for m in calls)
    assert "baş ağrısı" not in " ".join(lines) and "Hayatının" not in " ".join(lines)
