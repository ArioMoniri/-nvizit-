# ruff: noqa: F811 (the app_and_inference fixture is imported from test_interpret)
"""A complaint told without a body site, over the API (live bug 2026-12-12, real engine and packs).

"ağrım var", "kızarıklık var", "şişlik var", "uyuşma var": the booth never fills a site item from the
generic word (no "Göğüs" from "ağrım" read as "bağrım", no throbbing headache from "ağrıyor"); a site
named in the story, later or in a reply fills the site items as pending told facts (P2) and is checked
at the end; "dizim dedim" replaces the told site. The live dahiliye screenshot: "gotum agriyor" fills
"Ağrının yeri" with "Diğer" (no pack option yet, doctor panel 2.3) instead of leaving it pending, and
"dedim ya gotum agriyo diye basta" to the diabetes question is a restatement, never "Sizi tam
anlayamadım" and never an answer (P9). With ONVIZIT_SITE_ASK (default off, draft texts) the booth
asks where first and shows the site's neutral label."""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_interpret import app_and_inference, interpret  # noqa: F401 (fixture)
from tests.test_languages import ALL, _app
from tests.test_premise_denial import correct, events_of, to_item

#: Pack revision 43 (dahiliye 0.1.14): ``polyuria`` is asked only after a "yes" (or "don't know") to the
#: urine screen; the safe walk says "no" to it, so a walk to ``polyuria`` answers the screen "yes".
URINE_YES = {"urine_change_screen": "yes"}

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


@pytest.fixture
async def site_app(db_url, tmp_path, issuer, inference):
    app, net = await _app(
        db_url,
        tmp_path,
        issuer,
        inference,
        booth_languages=ALL,
        allow_unreviewed_translations=True,
        site_ask=True,
    )
    inference.rank_status = 500
    yield app, inference
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def story(client, staff_headers, dept: str, text: str) -> tuple[str, dict[str, Any]]:
    from tests.flows import start
    from tests.test_languages import consent

    sid = await start(client, staff_headers, language="tr")
    assert (await consent(client, sid, "kvkk-2026-01:tr")).status_code == 200
    assert (await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})).status_code == 200
    r = await client.post(
        f"/api/v1/sessions/{sid}/narrative", json={"text": text, "source": "typed", "done": True}
    )
    assert r.status_code == 200, r.text
    return sid, r.json()


def told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state["pending_confirmations"]}


SITE_ITEMS = {
    "pain_sites",
    "pain_location",
    "headache_present",
    "headache_features",
    "chest_pain_present",
    "abdominal_pain",
    "numbness_tingling",
    "leg_numbness",
}


@pytest.mark.parametrize(
    ("dept", "text"),
    [
        ("ortopedi", "ağrım var"),
        ("ortopedi", "agrim var"),
        ("dahiliye", "ağrım var"),
        ("noroloji", "agrim var"),
        ("beyin_cerrahisi", "ağrım var"),
        ("dermatoloji", "kızarıklık var"),
        ("ortopedi", "şişlik var"),
        ("noroloji", "uyuşma var"),
        ("beyin_cerrahisi", "uyuşma var"),
    ],
)
async def test_a_vague_complaint_fills_no_site_item(app_and_inference, staff_headers, dept, text):
    app, _ = app_and_inference
    async with client_for(app) as client:
        _, state = await story(client, staff_headers, dept, text)
        assert not SITE_ITEMS & set(told(state)), told(state)
        assert state["site_ask"] is None  # ONVIZIT_SITE_ASK is off by default


async def test_gotum_agriyor_fills_the_pain_site_as_other(app_and_inference, staff_headers):
    """The live screenshot: the site said in the complaint fills "Ağrının yeri" (no option yet: "Diğer",
    pending, checked at the end) and "Şu anda … ağrı var mı?" is told yes, so neither is asked."""
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, state = await story(client, staff_headers, "dahiliye", "gotum agriyor")
        facts = told(state)
        assert facts.get("pain_sites") == ["diger"] and facts.get("pain_present") == "yes", facts
        assert state["question"]["item_id"] not in {"pain_sites", "pain_present"}
        [event] = [p for p in await events_of(app, sid, "facts_extracted") if p.get("site")]
        assert event["site"]["localised"] == ["pain"] and event["site"]["pending"] == []
        site_fact = next(f for f in event["facts"] if f["item_id"] == "pain_sites")
        assert site_fact["site_label"] == "Makat bölgesi"  # the neutral label, never the patient's word
        shown = next(f for f in state["pending_confirmations"] if f["item_id"] == "pain_sites")
        assert "Makat" not in str(shown["value_tr"])  # the label is shown only with ONVIZIT_SITE_ASK


async def test_a_site_said_later_attaches_to_the_pending_pain(app_and_inference, staff_headers):
    """ "ağrım var" then, in the next story turn, "dizim": knee pain (pending, checked at the end)."""
    app, _ = app_and_inference
    async with client_for(app) as client:
        from tests.flows import start
        from tests.test_languages import consent

        sid = await start(client, staff_headers, language="tr")
        assert (await consent(client, sid, "kvkk-2026-01:tr")).status_code == 200
        r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "ortopedi"})
        assert r.status_code == 200
        url = f"/api/v1/sessions/{sid}/narrative"
        r = await client.post(url, json={"text": "ağrım var", "source": "typed", "done": False})
        assert r.status_code == 200, r.text
        r = await client.post(url, json={"text": "dizim", "source": "typed", "done": True})
        assert r.status_code == 200, r.text
        assert told(r.json()).get("pain_location") == "knee", told(r.json())
        notes = [p["site"] for p in await events_of(app, sid, "facts_extracted") if p.get("site")]
        assert notes[0]["pending"] == ["pain"] and notes[-1]["localised"] == ["pain"]


async def test_dizim_in_the_same_sentence_fills_knee_pain(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        _, state = await story(client, staff_headers, "ortopedi", "ağrım var, dizimde")
        assert told(state).get("pain_location") == "knee", told(state)


@pytest.mark.parametrize("item", ["polyuria", "polydipsia"])
async def test_the_restatement_to_the_diabetes_question_is_never_not_understood(
    app_and_inference, staff_headers, item
):
    """The screenshot's reply to a sugar question ("Sık idrara çıkma", here also the thirst question;
    the safe walk answers the conditions list first, which waives ``diabetes`` and, since pack revision
    11, ``hypertension`` in dahiliye)."""
    app, _ = app_and_inference
    async with client_for(app) as client:
        picks = URINE_YES if item == "polyuria" else None
        sid, _ = await to_item(client, staff_headers, "dahiliye", item, "gotum agriyor", picks)
        body = await interpret(client, sid, item, "dedim ya gotum agriyo diye basta")
        assert body["intent"] == "premise_denied" and body["candidates"] == []
        assert body["premise"]["skip"] is False and body["premise"]["restated"] is False
        r = await correct(client, sid, item, "dedim ya gotum agriyo diye basta")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["question"]["item_id"] == item  # asked again, never assumed (P9)
        recorded = [a for a in await events_of(app, sid, "answer_recorded") if a["item_id"] == item]
        assert all(a["value"] not in {"yes", "no"} for a in recorded)


async def test_a_correction_moves_the_told_site(app_and_inference, staff_headers):
    """ "belim değil karnım dedim" to another question: the told back pain is replaced by the belly,
    never kept beside it (``replaces``, P15); the question is asked again (never answered, P9)."""
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, state = await to_item(client, staff_headers, "dahiliye", "onset", "belim ağrıyor")
        assert told(state).get("pain_sites") == ["bel"], told(state)
        body = await interpret(client, sid, "onset", "belim değil karnım dedim")
        assert body["intent"] == "premise_denied", body
        state = (await correct(client, sid, "onset", "belim değil karnım dedim")).json()
        assert told(state).get("pain_sites") == ["karin"], told(state)
        assert state["question"]["item_id"] == "onset"
        replaced = [
            f
            for p in await events_of(app, sid, "facts_extracted")
            for f in p.get("facts") or []
            if f.get("replaces")
        ]
        assert replaced and replaced[0]["item_id"] == "pain_sites"


# --------------------------------------------------------------------------- sim round 10


NON_RED_WINDOW = 3


async def asked_until_site(app, client, sid: str, state: dict[str, Any], wanted: set[str]) -> list[str]:
    """The non-red-flag questions asked (safe answers) until one of ``wanted`` or the end."""
    from onvizit_api.engine_adapter import catalogue
    from tests.test_languages import answer, safe_value

    dept = state["department"]["code"]
    red = {c["item_id"] for c in catalogue(app.state.services.registry, dept, []) if c.get("red_flag")}
    seen: list[str] = []
    n = 0
    while state.get("question") and n < 40:
        q = state["question"]
        if q["item_id"] in wanted:
            seen.append(q["item_id"])
            break
        if q["item_id"] not in red:
            seen.append(q["item_id"])
        n += 1
        state = (await answer(client, sid, q, safe_value(q), n)).json()
    return seen


@pytest.mark.parametrize(
    ("dept", "text", "wanted"),
    [
        ("ortopedi", "ağrım var", {"pain_location", "pain_sites"}),
        ("dahiliye", "ağrım var", {"pain_sites"}),
        ("noroloji", "bir de ağrı var", {"pain_sites"}),
        ("beyin_cerrahisi", "agrim var", {"pain_sites"}),
        ("ortopedi", "şişlik var", {"pain_location"}),
    ],
)
async def test_r10_where_is_asked_within_the_first_non_red_flag_questions(
    app_and_inference, staff_headers, dept, text, wanted
):
    """Sim round 10 (C2): the signed location question comes first once no red flag is due (no flag
    needed: the text is the pack's)."""
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, state = await story(client, staff_headers, dept, text)
        seen = await asked_until_site(app, client, sid, state, wanted)
        assert seen and seen[-1] in wanted and len(seen) <= NON_RED_WINDOW, seen
        chosen = [
            p.get("chosen_by")
            for p in await events_of(app, sid, "question_presented")
            if p["item_id"] in wanted
        ]
        assert chosen and chosen[0] == "site_pending"


async def test_r10_a_site_and_biraz_to_the_belly_question_is_a_checked_yes(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "dahiliye", "abdominal_pain", "ağrım var")
        body = await interpret(client, sid, "abdominal_pain", "karin, biraz")
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("yes", "needs_check")]


async def test_r10_a_symptom_in_a_choice_reply_waits_for_its_site(app_and_inference, staff_headers):
    """ "hiçbiri. ama kızarıklık var": the reply's remainder is read like the story (the rash waits)."""
    from tests.test_languages import answer, safe_value

    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, state = await story(client, staff_headers, "dahiliye", "karnım ağrıyor")
        q = state["question"]
        n = 0
        while q["kind"] not in {"multi_choice", "yes_no"} and n < 20:
            n += 1
            state = (await answer(client, sid, q, safe_value(q), n)).json()
            q = state["question"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": q["item_id"],
                "value": "no" if q["kind"] == "yes_no" else [q["options"][-1]["code"]],
                "mode": "typed",
                "client_ts": "x",
                "skipped": False,
                "text": "hiçbiri. ama kızarıklık var",
            },
        )
        assert r.status_code == 200, r.text
        notes = [p["site"] for p in await events_of(app, sid, "facts_extracted") if p.get("site")]
        assert notes and "rash" in notes[-1]["pending"], notes


async def staff_site(client, staff_headers, sid: str) -> dict[str, Any] | None:
    r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    items = [i for sec in r.json()["sections"] for i in sec.get("items") or []]
    return next((i for i in items if i.get("item_id") == "pain_sites"), None)


async def test_r10_m1_staff_see_the_site_words_never_a_vulgar_form(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await story(client, staff_headers, "dahiliye", "karnımın üstü ağrıyor, kaburgaların altı")
        site = await staff_site(client, staff_headers, sid)
        assert site is not None and "kaburga" in site["site_words_tr"].lower(), site
        sid, _ = await story(client, staff_headers, "dahiliye", "gotum agriyor")
        site = await staff_site(client, staff_headers, sid)
        assert site is not None and site["site_words_tr"] == "Makat bölgesi", site
        assert "got" not in site["value_tr"].lower()


# --------------------------------------------------------------------------- ONVIZIT_SITE_ASK


async def test_with_the_flag_a_rash_with_no_location_item_gets_the_where_question(site_app, staff_headers):
    # Pack revision 12: dermatoloji has its own rash location item (`skin_sites`); genel has none.
    app, _ = site_app
    async with client_for(app) as client:
        sid, state = await story(client, staff_headers, "genel", "kızarıklık var")
        assert state["site_ask"] == {
            "ask": "where",
            "options": [
                "bas_yuz",
                "agiz_bogaz",
                "boyun",
                "gogus",
                "karin",
                "sirt_bel",
                "kol",
                "bacak",
                "kasik",
                "makat",
                "cinsel_idrar",
                "tum_vucut",
                "diger",
            ],
            "multiple": True,
        }
        r = await client.post(f"/api/v1/sessions/{sid}/site", json={"ask": "where", "keys": ["kol"]})
        assert r.status_code == 200, r.text
        assert r.json()["site_ask"] is None
        [note] = [
            p["site"] for p in await events_of(app, sid, "facts_extracted") if p.get("reply_to") == "site_ask"
        ]
        assert note["localised"] == ["rash"] and "where" in note["asked"]


async def test_the_site_endpoint_is_off_without_the_flag(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await story(client, staff_headers, "dermatoloji", "kızarıklık var")
        r = await client.post(f"/api/v1/sessions/{sid}/site", json={"ask": "where", "keys": ["kol"]})
        assert r.status_code == 404


async def test_with_the_flag_the_other_site_shows_its_neutral_label(site_app, staff_headers):
    app, _ = site_app
    async with client_for(app) as client:
        _, state = await story(client, staff_headers, "dahiliye", "gotum agriyor")
        shown = next(f for f in state["pending_confirmations"] if f["item_id"] == "pain_sites")
        assert shown["value_tr"].endswith("(Makat bölgesi)"), shown
        assert "got" not in shown["value_tr"].lower()


async def test_with_the_flag_the_restatement_carries_the_neutral_label(site_app, staff_headers):
    app, _ = site_app
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "dahiliye", "polyuria", "gotum agriyor", URINE_YES)
        body = await interpret(client, sid, "polyuria", "dedim ya gotum agriyo diye basta")
        assert body["premise"]["restated"] is True
        assert body["premise"]["site_label"] == "Makat bölgesi"
