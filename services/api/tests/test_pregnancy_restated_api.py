"""C-SIM verify-5 finding 12 (#271 comment 8034890471), C-MED ruling (c), pack revision 46 (sign-off pending).

Through the API: a woman answers «Hayır» to the pregnancy question, then types «Hamileyim, 26 haftalığım»
as the reply to the last-period question. The next question is the pregnancy question again, as a check of
what was said; the week is read for its own check; the staff line keeps the words. A reply that does not
state a pregnancy («Hamile değilim, 10 gün önce») changes nothing.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_capture import events

pytestmark = pytest.mark.integration
make_app = redflag.make_app  # the same app fixture (real engine, content/packs) as test_answer_integrity

SAID = "Hamileyim, 26 haftalığım"
RESTATED = "Hamile olduğunuzu söylediniz. Şu anda hamile misiniz?"
WOMAN = {"sex": "kadin", "age_years": 29, "pregnancy": "no", "current_medicines": "yes", "allergies": "yes"}


async def _at_lmp(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
    inference.extract_facts = []
    state = await say(client, sid, text="adet gecikmesi", done=True)
    seen: list[str] = []
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] != "lmp_days_ago":
        n += 1
        assert n < 80, seen
        q = state["question"]
        seen.append(q["item_id"])
        body = {"item_id": q["item_id"], "value": WOMAN.get(q["item_id"], safe_value(q)), "mode": "typed"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json={**body, "client_ts": f"p{n}"})
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "question", (state["screen"], seen)
    assert "pregnancy" in seen, seen
    return sid, state


async def test_a_stated_pregnancy_is_put_again_at_once(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _at_lmp(client, staff_headers, inference)
        state = await reply(client, sid, "lmp_days_ago", 30, SAID, "lmp")
        q = state["question"]
        assert q["item_id"] == "pregnancy", q["item_id"]
        assert q["confirm_tr"] == RESTATED
        assert q["told"]["value"] == "yes" and q["told"]["part"] == "restated"
        weeks = [f for f in state["pending_confirmations"] if f["item_id"] == "gestation_weeks"]
        assert [f["value"] for f in weeks] == [26], weeks
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "pregnancy", "value": "no", "mode": "typed", "client_ts": "re"},
        )
        assert r.status_code == 200, r.text
        log = await events(app, sid)
        restated = [
            f
            for e in log
            if e.type == "facts_extracted"
            for f in e.payload.get("facts", [])
            if f.get("told_part") == "restated"
        ]
        assert [f["item_id"] for f in restated] == ["pregnancy"], restated
        # The staff line: the patient's words, vaulted (no PHI in the log).
        [line] = restated[0]["related"]
        assert line["item_id"] == "pregnancy_stated_later" and line["value"] != SAID
        answers = [
            e.payload for e in log if e.type == "answer_recorded" and e.payload["item_id"] == "pregnancy"
        ]
        assert [a["value"] for a in answers] == ["no", "no"], answers


async def test_a_denial_is_no_statement(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _at_lmp(client, staff_headers, inference)
        state = await reply(client, sid, "lmp_days_ago", 10, "Hamile değilim, 10 gün önce", "lmp")
        assert (state.get("question") or {}).get("item_id") != "pregnancy"


async def test_a_second_statement_joins_the_staff_line(make_app, staff_headers, inference):
    """C-MED (gate of e712bc1ff): the second statement is not asked again, but its words join the staff line
    («1. kez: "…"; 2. kez: "…"»), vaulted."""
    import uuid

    from onvizit_api import eventstore

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _at_lmp(client, staff_headers, inference)
        await reply(client, sid, "lmp_days_ago", 30, SAID, "lmp")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "pregnancy", "value": "no", "mode": "typed", "client_ts": "re"},
        )
        assert r.status_code == 200, r.text
        q = r.json()["question"]
        again = "Aslında ikiz gebeyim"
        state = await reply(client, sid, q["item_id"], safe_value(q), again, "again")
        assert (state.get("question") or {}).get("confirm_tr") != RESTATED
        services = app.state.services
        async with services.sessionmaker() as db:
            log = await eventstore.load(db, uuid.UUID(sid))
            lines = [
                f["related"][0]["value"]
                for e in log
                if e.type == "facts_extracted"
                for f in e.payload.get("facts", [])
                if f.get("told_part") == "restated"
            ]
            assert len(lines) == 2, lines
            assert await services.vault.resolve_refs(db, lines[-1]) == f'1. kez: "{SAID}"; 2. kez: "{again}"'


async def _past_sex_and_age(client, sid: str, state: dict[str, Any], who: dict[str, Any]) -> dict[str, Any]:
    """The visit walked until the sex and the age are answered as ``who`` gives them (C-MED, first run of this
    file on d69d20c81: kadin_dogum asks the onset, the severity and the age before the sex, so stopping at the
    first other question left the sex unknown and the man's and the girl's rules unreached). Every other
    question takes ``who``'s value or the first safe one."""
    n, done = 0, set()
    while state["screen"] == "question" and not {"sex", "age_years"} <= done:
        n += 1
        assert n < 40, done
        q = state["question"]
        value = who.get(q["item_id"], safe_value(q))
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"m{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        if q["item_id"] in ("sex", "age_years"):
            done.add(q["item_id"])
        state = r.json()
    assert {"sex", "age_years"} <= done, done
    return state


#: Owner bug of 2026-12-26: never asked of a man.
PREGNANCY_QUESTIONS = ("pregnancy", "gestation_weeks", "pregnancy_confirmed", "preg_vaginal_bleeding")


@pytest.mark.parametrize(
    ("words", "note"),
    [("hamileyim", True), ("Eşim hamile, ona da bakılsın", False), ("Eşim hamile, kontrole geldim", False)],
)
async def test_a_mans_words_of_a_pregnancy_go_to_staff_only(make_app, staff_headers, inference, words, note):
    """Owner rulings of 2026-12-26: a man is never asked the pregnancy question or anything a pregnancy
    opens, for the rest of the visit; any words of a pregnancy, anyone's («eşim hamile»), go to the staff
    line «Gebelikten söz etti; kayıtlı cinsiyeti erkek, gebelik soruları sorulmadı» only, and only his own
    statement (C-MED F-b): «eşim hamile» writes nothing."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        inference.extract_facts = []
        state = await say(client, sid, text="adet gecikmesi", done=True)
        state = await _past_sex_and_age(client, sid, state, {**WOMAN, "sex": "erkek"})
        if state["screen"] != "question":
            pytest.skip("no question left after sex and age")
        q = state["question"]
        state = await reply(client, sid, q["item_id"], safe_value(q), words, "out")
        asked: list[str] = []
        n = 0
        while state["screen"] == "question" and n < 80:
            n += 1
            q = state["question"]
            asked.append(q["item_id"])
            body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"x{n}"}
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert not set(PREGNANCY_QUESTIONS) & set(asked), asked
        pending = state.get("pending_confirmations") or []
        assert not [f for f in pending if f["item_id"] in PREGNANCY_QUESTIONS]
        log = await events(app, sid)
        lines = [
            f["related"][0]["item_id"]
            for e in log
            if e.type == "facts_extracted"
            for f in e.payload.get("facts", [])
            if f.get("told_part") == "restated"
        ]
        assert lines == (["pregnancy_stated_outside"] if note else []), lines


async def test_a_girl_of_fifteen_tells_her_pregnancy_as_a_fact(make_app, staff_headers, inference):
    """Owner ruling of 2026-12-26: a woman's own statement opens the obstetric red flags at any age: outside
    the question's age gate it is a told fact (no re-ask, no men-only staff line), whose "yes" opens them."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        inference.extract_facts = []
        state = await say(client, sid, text="adet gecikmesi", done=True)
        state = await _past_sex_and_age(client, sid, state, {**WOMAN, "age_years": 15})
        if state["screen"] != "question":
            pytest.skip("no question left after sex and age")
        q = state["question"]
        state = await reply(client, sid, q["item_id"], safe_value(q), "hamileyim", "girl")
        log = await events(app, sid)
        told = [
            f
            for e in log
            if e.type == "facts_extracted" and e.payload.get("origin") == "reply"
            for f in e.payload.get("facts", [])
            if f.get("item_id") == "pregnancy"
        ]
        seen = [(f["value"], f.get("told_part"), f.get("related")) for f in told]
        assert seen == [("yes", None, None)], told


async def test_a_second_statement_after_red_keeps_red_and_its_staff_line(make_app, staff_headers, inference):
    """C-MED (pregnancy API tests on d69d20c81): RED reached after the re-ask (the restated pregnancy «Evet»,
    then the severe headache with vision change); a second statement in the RED core (the engine's
    ``restated_once`` branch, after RED) asks nothing, RED stays RED, and its words join the staff line
    («1. kez: "…"; 2. kez: "…"»)."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _at_lmp(client, staff_headers, inference)
        state = await reply(client, sid, "lmp_days_ago", 30, SAID, "lmp")
        assert state["question"]["item_id"] == "pregnancy"
        n = 0
        while state["screen"] == "question" and n < 80:
            n += 1
            q = state["question"]
            value = (
                "yes"
                if q["item_id"] in ("pregnancy", "obs_severe_headache_vision")
                else q["told"]["value"]
                if q.get("told")
                else safe_value(q)
            )
            body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"r{n}"}
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
            if state.get("red"):
                break
        red = (state.get("red") or {}).get("script_id")
        assert red, (state["screen"], n)
        again = "Aslında ikiz gebeyim"
        assert state["screen"] == "red_core", state["screen"]
        q = state["question"]  # the RED core's own question («Başka söylemek istediğiniz…»)
        state = await reply(client, sid, q["item_id"], safe_value(q), again, "after")
        assert (state.get("red") or {}).get("script_id") == red
        assert (state.get("question") or {}).get("item_id") != "pregnancy"
        log = await events(app, sid)
        lines = [
            f["related"][0]["value"]
            for e in log
            if e.type == "facts_extracted"
            for f in e.payload.get("facts", [])
            if f.get("told_part") == "restated"
        ]
        assert len(lines) == 2, lines
        services = app.state.services
        async with services.sessionmaker() as db:
            assert await services.vault.resolve_refs(db, lines[-1]) == f'1. kez: "{SAID}"; 2. kez: "{again}"'


async def test_a_first_statement_after_red_keeps_red_and_its_staff_line(make_app, staff_headers, inference):
    """C-MED (pregnancy API tests on d69d20c81, the engine's ``after_red`` branch): «Hayır» to the pregnancy,
    then RED from a red flag asked after it (ortopedi: a back pain's saddle or bladder flag, the one pack
    that asks a red flag after the pregnancy), then «Hamileyim…» in the RED core's reply: the fact is stored,
    RED stays the same RED, nothing is asked, and the staff line keeps the words."""
    flags = ("bladder_bowel_change", "saddle_anaesthesia")
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        inference.extract_facts = []
        state = await say(client, sid, text="Kontrole geldim", done=True)
        n, flagged, asked_pregnancy = 0, None, False
        while state["screen"] == "question" and n < 80:
            n += 1
            q = state["question"]
            if q["item_id"] == "pregnancy":
                value: Any = "no"
                asked_pregnancy = True
            elif q["item_id"] in flags and flagged is None and asked_pregnancy:
                flagged, value = q["item_id"], "yes"
            else:
                value = (
                    WOMAN.get(q["item_id"], safe_value(q))
                    if q["item_id"] in ("sex", "age_years")
                    else safe_value(q)
                )
            body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"a{n}"}
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
            if state.get("red"):
                break
        red = (state.get("red") or {}).get("script_id")
        assert flagged and red and state["screen"] == "red_core", (flagged, state["screen"], red)
        q = state["question"]
        state = await reply(client, sid, q["item_id"], safe_value(q), SAID, "first")
        assert (state.get("red") or {}).get("script_id") == red
        assert (state.get("question") or {}).get("item_id") != "pregnancy"
        log = await events(app, sid)
        assert [
            e.payload["value"]
            for e in log
            if e.type == "answer_recorded" and e.payload["item_id"] == "pregnancy"
        ] == ["no"]
        lines = [
            f["related"][0]
            for e in log
            if e.type == "facts_extracted"
            for f in e.payload.get("facts", [])
            if f.get("told_part") == "restated"
        ]
        assert [r["item_id"] for r in lines] == ["pregnancy_stated_later"], lines
        services = app.state.services
        async with services.sessionmaker() as db:
            assert await services.vault.resolve_refs(db, lines[0]["value"]) == SAID


async def test_the_re_ask_never_takes_a_pregnancy_statement(make_app, staff_headers, inference):
    """Trial merge with the v1.0.1 re-ask: a pregnancy «Hayır», then «Hamileyim, 26 haftalığım» and a
    second statement, go only through this restated path (the check put again once, the words joined on
    the staff line). The re-ask never reads them: no retold fact is written and nothing is kept in
    ``retold_flags`` (the pregnancy is a history item, never asked again from words)."""
    import uuid

    from onvizit_api import eventstore
    from tests.test_flag_retold_api import engine_state

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _at_lmp(client, staff_headers, inference)
        state = await reply(client, sid, "lmp_days_ago", 30, SAID, "lmp")
        q = state["question"]
        assert q["item_id"] == "pregnancy" and q["confirm_tr"] == RESTATED
        assert q["told"]["part"] == "restated"
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "pregnancy", "value": "no", "mode": "typed", "client_ts": "re"},
        )
        assert r.status_code == 200, r.text
        q = r.json()["question"]
        again = "Aslında ikiz gebeyim"
        state = await reply(client, sid, q["item_id"], safe_value(q), again, "again")
        assert (state.get("question") or {}).get("confirm_tr") != RESTATED
        log = await events(app, sid)
        facts = [f for e in log if e.type == "facts_extracted" for f in e.payload.get("facts", [])]
        assert [f["item_id"] for f in facts if f.get("retold")] == []
        assert [f["item_id"] for f in facts if f.get("told_part") == "restated"] == ["pregnancy", "pregnancy"]
        assert (await engine_state(app, sid)).retold_flags == []
        answers = [
            e.payload["value"]
            for e in log
            if e.type == "answer_recorded" and e.payload["item_id"] == "pregnancy"
        ]
        assert answers == ["no", "no"], answers
        services = app.state.services
        async with services.sessionmaker() as db:
            loaded = await eventstore.load(db, uuid.UUID(sid))
            lines = [
                f["related"][0]["value"]
                for e in loaded
                if e.type == "facts_extracted"
                for f in e.payload.get("facts", [])
                if f.get("told_part") == "restated"
            ]
            assert await services.vault.resolve_refs(db, lines[-1]) == f'1. kez: "{SAID}"; 2. kez: "{again}"'
