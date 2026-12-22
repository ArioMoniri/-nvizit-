"""Simulation round 30 (rules only) over the API with the real engine and content/packs: the booth-level
regressions of the round's code findings (``docs/handoff/sim-review-r30.md``), replayed with the personas' own
words (``scripts/ops/sim/personas30.py``, the RB-22 follow personas of ``personas.py``).

- T2: contact details in the forms speech-to-text gives them (a phone number said digit by digit, in groups
  with a lone digit or in number words; an e-mail address with spaces around "@" or said aloud with "at" /
  "et" and "nokta") are masked before anything is stored or traced (``anonymise.mask_contacts``,
  ``traces.deidentify``). Ages, durations, doses and temperatures are kept. Synthetic values only: the
  all-zero canary number, ``example.com`` addresses and numbers that are no one's.
- T3: the masked contact and a request to use it ("telefonum [KİMLİK], sonuçları oraya da
  yazabilirsiniz") are left out of the complaint; the medical words of the same sentence stay.
- T4: a verbal severity told earlier ("hafif": "Az") is replaced by the word confirmed at the 0-10 read-back
  ("orta"): last confirmed wins.
- T5: the staff story reads a 0-10 item answered with a word as the label with the patient's words
  ("Şikâyetin şiddeti: Hastanın sözleri: orta.", the signed "fact" template and staff label), never among
  the things the patient does not know.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator
from sqlalchemy import select

from onvizit_api import traces
from onvizit_api.anonymise import mask_contacts
from onvizit_api.models import VaultRecord
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.phi_canary import make_canary
from tests.pod import case
from tests.replay_r21 import answer_text, interpret, replay
from tests.test_medicine_clarify_api import staff
from tests.test_r29_flow import _finish, _rows, _story, _told
from tests.test_traces import _dump, _trace_rows

pytestmark = pytest.mark.integration
make_app = redflag.make_app

ID = "[KİMLİK]"
RED_SCRIPT = "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."


async def _vault_texts(client, sid: str) -> list[str]:
    svc = client._transport.app.state.services  # type: ignore[attr-defined]
    async with svc.sessionmaker() as db, db.begin():
        rows = (
            await db.execute(select(VaultRecord).where(VaultRecord.session_id == uuid.UUID(sid)))
        ).scalars()
        return [str(await svc.vault.get(db, r.id)) for r in rows]


# ------------------------------------------------------------------ T2, contacts as speech gives them

#: Synthetic canaries: the all-zero number of the round, a reserved domain, and number words of no one's
#: number. Every form must be gone from what is stored and traced; the digits alone are checked too.
DIGIT_BY_DIGIT = "0 5 0 0 0 0 0 0 0 0 0"
LONE_ZERO = "0 500 000 00 00"
SPACED_MAIL = "ornek.hasta @ example.com"
SPOKEN_MAIL = "ornek hasta at example nokta com"
SPOKEN_MAIL_ET = "ornekhasta et example nokta com nokta tr"
NUMBER_WORDS = "sıfır beş yüz sıfır sıfır sıfır sıfır sıfır sıfır sıfır"
NUMBER_WORDS_GROUPED = "sıfır beş yüz on iki yüz otuz dört elli altı yetmiş sekiz"


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        (f"telefonum {DIGIT_BY_DIGIT}", f"telefonum {ID}"),
        (f"numaram {LONE_ZERO}, arayın", f"numaram {ID}, arayın"),  # no lone "0 " left (r30 probe)
        (f"mailim {SPACED_MAIL} olur", f"mailim {ID} olur"),
        ("ornek@example . com", ID),
        (f"mailim {SPOKEN_MAIL}", f"mailim {ID}"),
        (f"e-postam {SPOKEN_MAIL_ET}", f"e-postam {ID}"),
        ("deniz et example nokta com yazın", f"{ID} yazın"),  # a local part that starts like "de"
        ("mail adresim ornek nokta hasta at example nokta com", f"mail adresim {ID}"),
        (f"numaram {NUMBER_WORDS}", f"numaram {ID}"),
        (f"telefonum {NUMBER_WORDS_GROUPED} ama", f"telefonum {ID} ama"),
        ("artı doksan beş yüz sıfır sıfır sıfır sıfır sıfır sıfır sıfır", f"artı {ID}"),
        ("tc 1 0 0 0 0 0 0 0 1 4 6", f"tc {ID}"),
    ],
)
def test_t2_spoken_contacts_are_masked_and_the_token_kept(said: str, kept: str) -> None:
    assert mask_contacts(said) == kept
    traced = traces.deidentify(said)
    assert ID in traced, traced
    assert not any(c.isdigit() for c in traced), traced
    for gone in ("example", "ornek", "beş yüz", "sıfır sıfır"):
        assert gone not in traced, traced


@pytest.mark.parametrize(
    "said",
    [
        "3 gündür ateşim var",
        "günde 2 kez 500 mg",
        "38,5 derece ateşim var",
        "ateşim 38 5, tansiyonum 120 80",
        "38 5 120 80 72",
        "beş yüz miligram içiyorum",
        "otuz sekiz buçuk derece ateş, iki üç gündür",
        "yirmi yaşındayım, on beş gündür öksürüyorum",
        "tansiyonum 140/90",
        "300000 ünite",
        "05.03.2021'den beri",
        "05.03.2021 14 30",
        "at gibi koşuyorum",
        "çöpe at nokta koy",
        "et yiyemiyorum",
        "example.com. Sonra",
    ],
)
def test_t2_ages_durations_doses_and_temperatures_are_kept(said: str) -> None:
    assert mask_contacts(said) == said


STORY_T2 = [
    "iki gündür boğazım ağrıyor, 38,5 derece ateşim var, günde 2 kez 500 mg parol içiyorum",
    f"telefonum {DIGIT_BY_DIGIT}, mailim {SPACED_MAIL}",
    f"ya da {SPOKEN_MAIL} adresine, numaram {NUMBER_WORDS_GROUPED}",
]
SECRETS_T2 = (
    DIGIT_BY_DIGIT,
    "05000000000",
    SPACED_MAIL,
    "example",
    "ornek",
    "beş yüz on iki",
    "yetmiş sekiz",
)


async def test_t2_spoken_contacts_never_reach_the_record_or_the_vault(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", STORY_T2)
        q = state["question"]
        await interpret(client, sid, q["item_id"], f"bilmiyorum, beni {LONE_ZERO} arayın")
        state, _ = await replay(client, sid, state, {}, limit=80)
        summary = await _finish(client, sid, state, staff_headers)
        texts = await _vault_texts(client, sid)
        dump = str(summary) + " ".join(texts)
        assert texts and not [s for s in SECRETS_T2 if s in dump], [s for s in SECRETS_T2 if s in dump]
        assert ID in " ".join(texts)
        # Clinical numbers are kept as said.
        assert "38,5 derece" in dump and "500 mg" in dump and "iki gündür" in dump


async def test_t2_spoken_contacts_never_reach_a_trace(pod_factory):
    one = case(IdentityGenerator(seed=make_canary().seed), "dahiliye", age=39, sex="M")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, " ".join(STORY_T2))
    assert state["screen"] == "question", state["screen"]
    item = state["question"]["item_id"]
    for text in (f"bilmiyorum, {SPOKEN_MAIL_ET} yazın", f"numaram {NUMBER_WORDS}", "hmm"):
        r = await pod.client.post(f"/api/v1/sessions/{sid}/answers/{item}/interpret", json={"text": text})
        assert r.status_code == 200, r.text
    state = await pod.drive(sid, state)
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    heads, events = await _trace_rows(pod)
    assert heads and events
    text = _dump(heads) + _dump(events)
    assert not [s for s in SECRETS_T2 if s in text], [s for s in SECRETS_T2 if s in text]
    assert ID in text and "38,5 derece" in text  # masked token kept, clinical words kept


# ------------------------------------------------------------------ T3, the complaint without contacts

#: P43 (``r29-story-contacts``): the cough story with the canary number and an ``example.com`` address.
P43 = [
    "üç gündür öksürüğüm var, balgam çıkarıyorum. telefonum 0500 000 00 00",
    "e-posta adresim ornek.hasta@example.com, sonuçları oraya da yazabilirsiniz",
]


async def test_t3_the_complaint_keeps_no_contact_clause(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P43)
        complaint = str(_told(state).get("chief_complaint"))
        assert complaint.startswith("üç gündür öksürüğüm var, balgam çıkarıyorum"), complaint
        for gone in ("telefon", "e-posta", ID, "oraya", "yazabilirsiniz"):
            assert gone not in complaint, complaint
        state, _ = await replay(client, sid, state, {}, limit=80)
        summary = await _finish(client, sid, state, staff_headers)
        shown = _rows(summary)["chief_complaint"]["value_tr"]
        assert "öksürüğüm" in shown and "telefon" not in shown and ID not in shown, shown
        assert "yazabilirsiniz" not in summary["story_text_tr"], summary["story_text_tr"]
        # The story itself is kept (vaulted, masked) as the evidence.
        texts = " ".join(await _vault_texts(client, sid))
        assert f"telefonum {ID}" in texts and "0500" not in texts


@pytest.mark.parametrize(
    ("story", "kept"),
    [
        ("telefonum 0500 000 00 00 öksürüğüm de var", "öksürüğüm de var"),
        ("öksürüğüm var, bana 0500 000 00 00 numarasından ulaşabilirsiniz, balgam da var", "balgam da var"),
    ],
)
async def test_t3_medical_words_in_the_contact_sentence_stay(make_app, staff_headers, inference, story, kept):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", [story])
        complaint = str(_told(state).get("chief_complaint"))
        assert kept in complaint, complaint
        assert "telefon" not in complaint and ID not in complaint and "ulaş" not in complaint, complaint


# ------------------------------------------------------------------ T4 / T5, a confirmed severity word

#: P18-P21 (RB-22): the story, then prompt 1 answered with the course and "hafif".
RB22 = ["son zamanlarda çok halsizim, yorgunum", "iki haftadır böyle, giderek arttı, hafif"]


async def _with_prompts(client, staff_headers, turns: list[str]) -> tuple[str, dict[str, Any]]:
    """The story turns (the last answers prompt 1), then prompt 2 closed with "done"."""
    sid, state = await redflag.at_narrative(client, staff_headers, "dahiliye")
    for text in turns[:-1]:
        state = await say(client, sid, text)
    state = await say(client, sid, turns[-1], done=True)
    return sid, state


async def say(client, sid: str, text: str | None = None, done: bool = False) -> dict[str, Any]:
    body: dict[str, Any] = {"done": done} if text is None else {"text": text, "done": done}
    return await redflag.say(client, sid, **body)


async def _until(
    client, sid: str, state: dict[str, Any], replies: dict[str, str], stop: str | None = None
) -> tuple[dict[str, Any], list[str]]:
    """The questions in order (``replay``), prompt 2 closed with "done"; stops before ``stop``."""
    asked: list[str] = []
    for _ in range(4):
        state, more = await replay(client, sid, state, replies, stop=stop, limit=80)
        asked += more
        if state["screen"] != "narrative":
            break
        state = await say(client, sid, done=True)  # prompt 2: nothing more
    return state, asked


@pytest.mark.follow_prompts_on
async def test_t4_a_confirmed_orta_replaces_a_told_hafif(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _with_prompts(client, staff_headers, RB22)
        assert _told(state).get("severity_verbal") == "az", _told(state)  # "hafif": the signed "Az"
        state, _ = await _until(client, sid, state, {}, stop="severity")
        assert state["question"]["item_id"] == "severity", state["question"]
        body = await interpret(client, sid, "severity", "orta")
        assert [(c.get("code"), c.get("label")) for c in body["candidates"]] == [("unknown", "Orta")], body
        replies = {"severity": "orta", "severity_worst": "orta"}
        state, asked = await _until(client, sid, state, replies)
        assert asked.count("severity") == 1, asked
        assert _told(state).get("severity_verbal") == "orta", _told(state)  # last confirmed wins
        rows = _rows(await _finish(client, sid, state, staff_headers))
        assert rows["severity_verbal"]["value_tr"] == "Orta", rows["severity_verbal"]


@pytest.mark.follow_prompts_on
async def test_t4_the_same_word_again_adds_nothing(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _with_prompts(client, staff_headers, RB22)
        state, asked = await _until(client, sid, state, {"severity": "hafif"})
        assert "severity" in asked, asked
        assert _told(state).get("severity_verbal") == "az", _told(state)
        rows = _rows(await _finish(client, sid, state, staff_headers))
        assert rows["severity_verbal"]["value_tr"] == "Az", rows["severity_verbal"]


#: P42 / P18 (``r29-pain-orta``, RB-22 internal): "orta" to every 0-10 question.
INTERNAL = ["son zamanlarda çok halsizim, yorgunum. iki haftadır böyle"]


async def test_t5_the_staff_story_reads_the_word_not_does_not_know(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        replies = {"severity": "orta", "severity_worst": "orta", "chronic_conditions": "bilmiyorum"}
        state, asked = await replay(client, sid, state, replies, limit=80)
        assert {"severity", "severity_worst"} <= set(asked), asked
        summary = await _finish(client, sid, state, staff_headers)
        story = summary["story_text_tr"]
        assert "Şikâyetin şiddeti: Hastanın sözleri: orta." in story, story
        unknown = next((s for s in story.split(". ") if s.startswith("Şu konularda bilmediğini")), "")
        assert "şikâyetin şiddeti" not in unknown and "en kötü" not in unknown, unknown
        rows = _rows(summary)
        # The staff row is unchanged: the signed "Bilmiyorum" with the words under the signed label.
        assert rows["severity"]["status"] == "unknown", rows["severity"]
        assert rows["severity"]["value_tr"] == "Bilmiyorum (Hastanın sözleri: orta)", rows["severity"]


async def test_t5_a_plain_unknown_is_still_listed_as_not_known(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        state, _ = await replay(client, sid, state, {"severity": "bilmiyorum"}, limit=80)
        story = (await _finish(client, sid, state, staff_headers))["story_text_tr"]
        assert "Hastanın sözleri: bilmiyorum" not in story, story
        assert "bilmediğini söylüyor: şikâyetin şiddeti" in story, story


# ------------------------------------------------------------------ T1, signed revision 30 (decision 131)

#: P43 without the contacts: the cough story of sim round 30 (``docs/review/signoff-r30.md`` T1).
COUGH = ["üç gündür öksürüğüm var, balgam çıkarıyorum"]
COUGH_FLAGS = ("breathless_at_rest", "chest_pain_present", "coughing_blood")
YES_COUGH = {"cough_present": "evet"}


async def _until_prompt_2(client, sid: str, state: dict[str, Any], replies: dict[str, str]) -> list[str]:
    """The story's prompt 1 closed with "done", then the questions up to prompt 2."""
    assert state["narrative"]["follow_prompt"]["n"] == 1, state["narrative"]
    state = await say(client, sid, done=True)
    state, asked = await replay(client, sid, state, replies, limit=80)
    assert state["screen"] == "narrative" and state["narrative"]["follow_prompt"]["n"] == 2, state["screen"]
    return asked


@pytest.mark.follow_prompts_on
async def test_t1_a_told_cough_asks_the_three_questions_before_prompt_2(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await redflag.at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, COUGH[0])
        assert _told(state).get("cough_present") == "yes", _told(state)  # recorded from the story
        asked = await _until_prompt_2(client, sid, state, YES_COUGH)
        assert asked[0] == "cough_present", asked  # its told-check
        assert set(COUGH_FLAGS) <= set(asked), asked
        # Both red flags before the bleeding screen (no bleeding told), and asked once each.
        assert "severe_bleeding" not in asked[: asked.index("coughing_blood")], asked
        assert all(asked.count(i) == 1 for i in ("cough_present", *COUGH_FLAGS)), asked


@pytest.mark.parametrize(
    ("flag", "rule"), [("coughing_blood", "r_coughing_blood"), ("breathless_at_rest", "r_breathless_at_rest")]
)
async def test_t1_a_yes_to_a_cough_red_flag_is_red(make_app, staff_headers, inference, flag, rule):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", COUGH)
        state, asked = await replay(client, sid, state, YES_COUGH, stop=flag, limit=80)
        assert state["question"]["item_id"] == flag, asked
        state, value = await answer_text(client, sid, state["question"], "evet", "t1")
        assert value == "yes" and state["screen"] in ("red", "red_core"), state["screen"]
        assert state["red"]["text_tr"] == RED_SCRIPT, state["red"]
        summary = await staff(client, sid, staff_headers)
        assert summary["triage"]["level"] == "RED", summary["triage"]
        assert summary["triage"]["rules_fired"][0] == rule, summary["triage"]


async def test_t1_coughing_blood_unknown_is_yellow_with_the_staff_line(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", COUGH)
        state, asked = await replay(
            client, sid, state, {**YES_COUGH, "coughing_blood": "bilmiyorum"}, limit=80
        )
        assert "coughing_blood" in asked, asked
        summary = await _finish(client, sid, state, staff_headers)
        assert summary["triage"]["level"] == "YELLOW", summary["triage"]
        assert "y_red_flag_unknown" in summary["triage"]["rules_fired"], summary["triage"]
        assert "Yanıtlanmadı: Öksürükle kan gelmesi (bilinmiyor)" in str(summary), summary["triage"]


async def test_t1_a_dahiliye_story_with_no_cough_asks_no_cough_question(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        state, asked = await replay(client, sid, state, {}, limit=80)
        assert not {"cough_present", "coughing_blood"} & set(asked), asked


async def test_t1_gogus_still_asks_coughing_blood_with_no_cough(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", ["yürürken nefesim daralıyor"])
        state, asked = await replay(client, sid, state, {"cough_present": "hayır"}, limit=80)
        assert "coughing_blood" in asked and "breathless_at_rest" in asked, asked
        summary = await _finish(client, sid, state, staff_headers)
        assert _rows(summary)["coughing_blood"]["status"] != "not_asked", _rows(summary)["coughing_blood"]
