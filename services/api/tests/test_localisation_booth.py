"""RB-58/59/60 on the pod: where a told pain is, asked after the red flags and before the department's other
questions, written to the record; the next questions the place opens. Off by default and while the
drafts are unsigned (the copies signed here live in memory only)."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import localisation as loc
from onvizit_protocols import localisation_ddx as lddx
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.open_prompts import RoleSignOff

from tests.pod import case, safe_value

SIGNOFF = RoleSignOff(role="clinician", at=dt.date(2026, 12, 21), decision=1)


def _signed(doc: Any) -> Any:
    if isinstance(doc, loc.LocalisationFile):
        on = doc.model_copy(
            update={"localisation": loc.Switch(enabled=True), "approved": True, "signoff": SIGNOFF}
        )
        return on.model_copy(update={"approved_sha256": loc.approved_sha256(on)})
    on = doc.model_copy(update={"ddx": lddx.Switch(enabled=True), "approved": True, "signoff": SIGNOFF})
    return on.model_copy(update={"approved_sha256": lddx.approved_sha256(on)})


async def _settings(pod: Any, **values: Any) -> None:
    for key, value in values.items():
        await pod.execute(
            "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
            " VALUES ($1, $2::jsonb, 1, now(), 'test')",
            key,
            json.dumps(value),
        )


def _sign(pod: Any, *, ddx: bool = False) -> None:
    reg = pod.services.registry
    reg.localisation = _signed(reg.localisation)
    if ddx:
        reg.localisation_ddx = _signed(reg.localisation_ddx)


async def _until_localise(pod: Any, sid: str, state: dict[str, Any], seen: list[str]) -> dict[str, Any]:
    """Answer (safe values) and pass the check until the place question shows; ``seen``: items asked."""
    for n in range(120):
        if state.get("localise"):
            return state
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        elif state["screen"] == "question" and state["question"]:
            q = state["question"]
            seen.append(q["item_id"])
            r = await pod.client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"l{n}"},
            )
        else:
            return state
        assert r.status_code == 200, r.text
        state = r.json()
    return state


async def _finish(pod: Any, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    for n in range(200):
        view = state.get("localise")
        if view:
            body: dict[str, Any] = {"area": view["area"], "question_id": view["question_id"]}
            if view["kind"] == "question":
                body["value"] = "no"
            else:
                body["codes"] = view["preset"] or [view["regions"][0]["code"]]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/localise", json=body)
        elif state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        elif state["screen"] == "question" and state["question"]:
            q = state["question"]
            r = await pod.client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"f{n}"},
            )
        else:
            return state
        assert r.status_code == 200, r.text
        state = r.json()
    return state


async def test_off_by_default_and_while_unsigned(pod_factory) -> None:
    one = case(IdentityGenerator(seed=581), "dahiliye", age=40, sex="F")
    pod = pod_factory(one)
    sid, _ = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "İki gündür başım ağrıyor.")
    assert state.get("localise") is None
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/localise", json={"area": "head", "codes": ["bas_alin"]}
    )
    assert r.status_code == 404
    # Switched on, but the drafts are not signed: still nothing.
    await _settings(pod, **{"localisation.enabled": True, "localisation.body_map": True})
    seen: list[str] = []
    state = await _until_localise(pod, sid, state, seen)
    assert state.get("localise") is None


async def test_the_place_is_asked_after_the_red_flags_and_written_to_the_record(pod_factory) -> None:
    one = case(IdentityGenerator(seed=582), "dahiliye", age=40, sex="F")
    pod = pod_factory(one)
    _sign(pod)
    await _settings(pod, **{"localisation.enabled": True, "localisation.body_map": True})
    sid, _ = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "İki gündür başım ağrıyor.")
    seen: list[str] = []
    state = await _until_localise(pod, sid, state, seen)
    view = state["localise"]
    assert view is not None and view["kind"] == "place" and view["area"] == "head" and view["map"] is True
    assert view["view"] == "head" and state["question"] is None
    assert view["text"] == "Ağrı başın neresinde? Tek tarafta mı, iki tarafta mı?"
    # Owner decisions 103, 123: a signed line with Viva's clip is hers (the test stack ships every Turkish
    # clip); the map invitation is her clip too.
    sha = clip_sha256(normalise_clip_text(view["text"]))
    assert view["speaker"] == "viva" and view["clip_url"] == f"/api/v1/clips/{sha}.mp3"
    assert view["clip_sha256"] == sha
    assert view["help_speaker"] == "viva" and view["help_clip_url"].endswith(".mp3")
    assert {"code": "bas_sakak_sag", "label": "Sağ şakak", "view": "head", "side": "sag"} in view["regions"]
    # After the red flags (decision 111) and before the department's other pain questions.
    reds = {i for i, it in pod.services.registry.pack("dahiliye").items.items() if it.red_flag}
    assert reds & set(seen)
    assert not {"pain_qualities", "pain_frequency", "severity_worst", "pain_score"} & set(seen), seen
    # An unknown region, or words that name no place, are refused; a tap is taken.
    bad = await pod.client.post(
        f"/api/v1/sessions/{sid}/localise", json={"area": "head", "codes": ["diz_sag"]}
    )
    assert bad.status_code == 422
    vague = await pod.client.post(
        f"/api/v1/sessions/{sid}/localise", json={"area": "head", "text": "şey işte"}
    )
    assert vague.status_code == 422 and vague.json()["error"]["code"] == "localise_not_understood"
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/localise", json={"area": "head", "text": "sağ şakağımda"}
    )
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["localise"] is None and state["question"] is not None
    [note] = [
        json.loads(e["payload"])["localisation"]
        for e in await pod.fetch(
            "SELECT payload::text AS payload FROM events WHERE session_id = $1 AND type = 'facts_extracted'"
            " AND payload->>'reply_to' = 'localise'",
            sid,
        )
    ]
    assert note["places"]["head"] == {"codes": ["bas_sakak_sag"], "laterality": "one", "source": "words"}
    # Codes only: the patient's words are never kept in the note.
    assert "şakağımda" not in json.dumps(note, ensure_ascii=False)
    state = await _finish(pod, sid, state)
    assert state["screen"] == "story"
    await pod.settle()
    row = await pod.row(one.person.tc)
    content = (
        row["content_json"] if isinstance(row["content_json"], dict) else json.loads(row["content_json"])
    )
    text = json.dumps(content, ensure_ascii=False)
    assert "Ağrı lokalizasyonu: sağ temporal bölge, tek taraflı." in text
    assert "(sağ temporal bölge, tek taraflı)" in text
    assert "Sağ şakak" not in text  # the patient's plain words stay on the booth (decision 122)


async def test_a_place_the_story_told_is_checked_not_asked_cold(pod_factory) -> None:
    one = case(IdentityGenerator(seed=583), "dahiliye", age=40, sex="F")
    pod = pod_factory(one)
    _sign(pod)
    await _settings(pod, **{"localisation.enabled": True})
    sid, _ = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Sağ şakağımda zonklayan bir ağrı var.")
    state = await _until_localise(pod, sid, state, [])
    view = state["localise"]
    assert view["kind"] == "check" and view["preset"] == ["bas_sakak_sag"]
    assert view["help"].startswith("Anlattığınıza göre yeri: Sağ şakak.")
    assert view["map"] is False  # the body map has its own setting
    # The check carries the told place: no clip can hold it, so Vela says it live (decision 103).
    assert view["help_speaker"] == "vela" and view["help_clip_url"] is None
    r = await pod.client.post(f"/api/v1/sessions/{sid}/localise", json={"area": "head", "text": "evet"})
    assert r.status_code == 200, r.text
    assert r.json()["localise"] is None


async def test_the_place_opens_the_next_questions_after_the_red_flags(pod_factory) -> None:
    one = case(IdentityGenerator(seed=584), "noroloji", age=35, sex="M")
    pod = pod_factory(one)
    _sign(pod, ddx=True)
    await _settings(pod, **{"localisation.enabled": True, "localisation.ddx": True})
    sid, _ = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Bir haftadır başım ağrıyor.")
    seen: list[str] = []
    state = await _until_localise(pod, sid, state, seen)
    pack = pod.services.registry.pack("noroloji")
    reds = {i for i, it in pack.items.items() if it.red_flag}
    assert reds & set(seen), "the red flags come first"
    r = await pod.client.post(f"/api/v1/sessions/{sid}/localise", json={"area": "head", "codes": ["goz_sag"]})
    assert r.status_code == 200, r.text
    state = r.json()
    # The one-sided headache's discriminators: a signed item chosen by the place, or a new question.
    opened: list[str] = []
    for n in range(12):
        view = state.get("localise")
        if view:
            assert view["kind"] == "question" and view["question_id"].startswith("lq_")
            assert (
                "migren" not in view["text"].lower() and "küme" not in view["text"].lower()
            )  # never a diagnosis
            opened.append(view["question_id"])
            r = await pod.client.post(
                f"/api/v1/sessions/{sid}/localise", json={"question_id": view["question_id"], "value": "yes"}
            )
        elif state["screen"] == "question" and state["question"]:
            q = state["question"]
            r = await pod.client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"d{n}"},
            )
        else:
            break
        assert r.status_code == 200, r.text
        state = r.json()
    picked = await pod.fetch(
        "SELECT payload->>'item_id' AS item FROM events WHERE session_id = $1 AND type = 'question_presented'"
        " AND payload->>'chosen_by' = 'localisation'",
        sid,
    )
    by_place = {p["item"] for p in picked}
    one_side = {
        "ha_nausea",
        "ha_sound",
        "aura_present",
        "ha_duration",
        "ha_eye_autonomic",
        "ha_activity_worse",
    }
    assert opened or by_place, "the place opened its questions"
    assert by_place <= one_side | {"ha_wakes_from_sleep"}
    assert len(opened) <= pod.services.registry.localisation_ddx.max_new_questions
    # Nothing of the differential is stored.
    events = await pod.fetch("SELECT payload::text AS p FROM events WHERE session_id = $1", sid)
    assert not any("migraine" in e["p"] or "cluster" in e["p"] for e in events)


async def test_a_line_without_a_rendered_clip_is_said_live_by_vela(pod_factory, tmp_path) -> None:
    """With a clip manifest that lacks the place question, the booth never plays a clip for it: Vela says
    it live and Viva keeps her listening pose (decision 103)."""
    one = case(IdentityGenerator(seed=585), "dahiliye", age=40, sex="F")
    manifest = tmp_path / "clips.json"
    manifest.write_text("{}", encoding="utf-8")
    pod = pod_factory(one, clips_manifest=str(manifest))
    _sign(pod)
    await _settings(pod, **{"localisation.enabled": True, "localisation.body_map": True})
    sid, _ = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "İki gündür başım ağrıyor.")
    view = (await _until_localise(pod, sid, state, []))["localise"]
    assert view["kind"] == "place"
    assert view["speaker"] == "vela" and view["clip_url"] is None and view["clip_sha256"] is None
    assert view["help_speaker"] == "vela" and view["help_clip_url"] is None
