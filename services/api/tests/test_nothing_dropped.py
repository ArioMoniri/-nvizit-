"""Nothing the patient says is dropped (owner report 2026-12-12). Live bug: the booth asked "Neye alerjiniz
var?", the patient typed "yumos" (the Yumoş softener); the panel stored "Alerjiler: yumos" but the staff
handoff had no allergy at all: its ``lists`` came only from lexicon entries and the allergen lexicon read
none, and the handoff has no other allergy row. Now every answered list or free-text item has its handoff
row: the lexicon's name where it matched ("Yumuşatıcı (yumos)", allergen lexicon v1.1.0), anything no entry
names in the patient's words as typed ("hastanın sözleri (sözlükte yok)"). The words of an "other" choice
go with the answer, and a model read-back that leaves the patient's words out is not used."""

from __future__ import annotations

from typing import Any

import pytest

from onvizit_api import list_capture
from onvizit_api.booth_service import BRIEF_LISTS, keeps_patient_words, other_words
from onvizit_api.staff_view import free_text_answers
from tests import test_answer_integrity as integrity
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_answer_integrity import reply, to_question

make_app = redflag.make_app

#: (item, matched words, the lexicon line staff read, unmatched words): every free-text item genel asks.
CASES = [
    ("allergy_list", "yumos", "Yumuşatıcı (yumos) · temas / ev ürünü", "zırtapoz"),
    ("medicine_list", "parol", "Parol (parasetamol)", "zırtapozin"),
    ("chronic_illness_list", "şeker", "Diyabet", "zırtapoz hastalığı"),
    ("surgery_list", "apandisit ameliyatı", "apandisit ameliyatı", "zırtapoz"),
]
OPENERS = {"previous_surgery": "yes", "chronic_illness": "yes"}


async def outputs(client, sid: str, staff_headers, item_id: str) -> dict[str, Any]:
    summary = await patient_summary(client, sid)
    staff = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
    [row] = [i for s in summary["sections"] for i in s["items"] if i["item_id"] == item_id]
    [srow] = [i for s in staff["sections"] for i in s["items"] if i["item_id"] == item_id]
    lists = [x for x in staff["handoff"]["lists"] if x["item_id"] == item_id]
    return {
        "summary": row["value_tr"],
        "readback": summary["readback_text_tr"],
        "staff": srow["value_tr"],
        "handoff": [e["line_tr"] for x in lists for e in x["entries"]],
        "decisions": [e["decision"] for x in lists for e in x["entries"]],
    }


@pytest.mark.integration
async def test_the_live_yumos_allergy_reaches_the_summary_readback_and_handoff(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        # what the booth sends for a reply the lexicon reads: the entry as the patient confirmed it
        [entry] = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers/allergy_list/interpret", json={"text": "yumos"}
            )
        ).json()["entries"]
        assert (entry["code"], entry["display"]) == ("fabric_softener", "Yumuşatıcı (yumos)")
        body = {
            "item_id": "allergy_list",
            "value": "Yumuşatıcı (yumos)",
            "mode": "typed",
            "client_ts": "y1",
            "text": "yumos",
            "entries": [
                {**{k: entry[k] for k in ("said", "name", "code", "match", "score")}, "decision": "confirmed"}
            ],
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        got = await outputs(client, sid, staff_headers, "allergy_list")
        assert got["summary"] == got["staff"] == "Yumuşatıcı (yumos)"
        assert "Yumuşatıcı (yumos)." in got["readback"]
        assert got["handoff"] == ["Yumuşatıcı (yumos) · temas / ev ürünü"]


@pytest.mark.integration
@pytest.mark.parametrize("entries", [[], None])
async def test_an_unknown_allergy_without_entries_is_in_the_handoff_as_typed(
    make_app, staff_headers, inference, entries
):
    """The booth sends no entries when the lexicon reads nothing (the original "yumos" path); an older
    booth sends none at all (the server's own reading)."""
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        body: dict[str, Any] = {"item_id": "allergy_list", "value": "zırtapoz", "mode": "typed"}
        body |= {"client_ts": "z1", "text": "zırtapoz"}
        if entries is not None:
            body["entries"] = entries
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        got = await outputs(client, sid, staff_headers, "allergy_list")
        assert got["summary"] == got["staff"] == "zırtapoz"
        assert ": zırtapoz." in got["readback"]
        assert got["handoff"] == ["zırtapoz"] and got["decisions"] == ["as_told"]


@pytest.mark.integration
@pytest.mark.parametrize(("item_id", "matched", "line", "unmatched"), CASES)
async def test_every_free_text_item_reaches_all_three_outputs(
    make_app, staff_headers, inference, monkeypatch, item_id, matched, line, unmatched
):
    for k, v in OPENERS.items():
        monkeypatch.setitem(integrity.OPEN, k, v)
    for n, words in enumerate((matched, f"{matched} ve {unmatched}")):
        async with client_for(make_app()) as client:
            sid, _ = await to_question(client, staff_headers, inference, item_id)
            await reply(client, sid, item_id, words, words, f"f{n}")
            got = await outputs(client, sid, staff_headers, item_id)
            assert got["staff"] == words, got
            # Sim review r15 M3: the summary shows the lexicon's entries, anything else in the patient's
            # words as typed (never dropped).
            assert keeps_patient_words(got["summary"], [unmatched] if n else []), got
            assert line.split(" · ")[0].split(" (")[0] in got["summary"], got
            if item_id in BRIEF_LISTS:
                assert keeps_patient_words(got["readback"], [words]), got  # the text is kept
            else:
                # Owner report 2026-12: the patient's read-back is a brief history (medicines and
                # allergies); the other lists read in their own summary row (above) and the staff brief.
                assert words not in got["readback"], got
            assert line in got["handoff"], got
            if n:
                assert unmatched in got["handoff"], got  # the unmatched part, as typed
            else:
                assert len(got["handoff"]) == 1, got


@pytest.mark.integration
async def test_the_words_of_an_other_choice_go_with_the_answer(
    make_app, staff_headers, inference, monkeypatch
):
    monkeypatch.setitem(integrity.OPEN, "pain_present", "yes")
    # Pack revision 11 ("shorten the core"): pain_qualities is optional (T2) and the empty-story budget
    # ends genel before it; gastroenteroloji still asks it within the budget.
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "pain_qualities", "gastroenteroloji")
        await reply(client, sid, "pain_qualities", ["diger"], "karıncalanır gibi", "o1")
        got = await outputs(client, sid, staff_headers, "pain_qualities")
        assert got["summary"] == "Diğer (karıncalanır gibi)"
        # Owner report 2026-12: the brief history names no pain character; the words are in the row.
        assert "karıncalanır" not in got["readback"]
        assert "karıncalanır gibi" in got["staff"]


def test_every_free_text_item_of_every_pack_gets_its_handoff_row(make_app) -> None:
    """Generic, every pack: a free-text item's answer, matched or not, is a handoff row with the lexicon
    name for what matched and the patient's words for the rest (``free_text_answers`` +
    ``as_told_entries``; the stored entries are the server's own reading)."""
    from onvizit_protocols import PackRegistry
    from onvizit_protocols.medicines import list_kind, load_lexicons

    lex = load_lexicons()
    registry = PackRegistry.load(redflag.PACKS)
    seen = set()
    for dept in (d.code for d in registry.departments()):
        pack = registry.pack(dept)
        free = {i for i in pack.item_order if pack.items[i].kind == "free_text"}
        for item_id in free - {"chief_complaint"}:
            seen.add(item_id)
            kind = list_kind(item_id)
            matched = {"allergies": "yumos", "medicines": "parol", "conditions": "şeker"}.get(kind or "")
            for words in [w for w in (matched, "zırtapoz", f"{matched} ve zırtapoz") if w and w != "None"]:
                items = {item_id: {"item_id": item_id, "status": "answered", "value_tr": words}}
                answered = free_text_answers(items, free)
                assert answered == {item_id: words}
                stored = list_capture.unconfirmed_entries(lex, item_id, "tr", words)
                lines = list_capture.staff_lines(stored + list_capture.as_told_entries(words, stored))
                text = " | ".join(x["line_tr"] for x in lines)
                if matched and matched in words:
                    assert stored and stored[0]["name"], (dept, item_id, words)
                if "zırtapoz" in words:
                    assert "zırtapoz" in text, (dept, item_id, words)
                assert lines, (dept, item_id, words)
    assert seen >= {"allergy_list", "medicine_list", "chronic_illness_list", "surgery_list"}


def test_as_told_is_never_accepted_from_the_booth() -> None:
    with pytest.raises(ValueError):
        list_capture.confirmed_entries(None, "allergy_list", [{"name": "x", "decision": "as_told"}])


def test_keeps_patient_words() -> None:
    assert keeps_patient_words("Alerjiniz: yumoş.", ["yumos"])
    assert not keeps_patient_words("Alerjiniz var.", ["yumos"])
    assert keeps_patient_words("Bir şey yok.", [])


def test_other_words() -> None:
    q = {
        "kind": "multi_choice",
        "options": [{"code": "diger", "text_tr": "Diğer"}, {"code": "kunt", "text_tr": "Künt"}],
    }
    assert other_words(q, ["diger"], "karıncalanır gibi")
    assert not other_words(q, ["diger"], "diğer")
    assert not other_words(q, ["kunt"], "künt bir ağrı")
    assert not other_words({**q, "kind": "free_text"}, "x", "y")
