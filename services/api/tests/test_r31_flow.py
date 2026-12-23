"""The open simulation findings of ``docs/handoff/sim-review-r30.md`` (c) fixed in code (rules only, the real
engine and content/packs), replayed with the personas' own words:

- R7 (sim review r28, P34): "aşıları tam" to "Çocuğunuzun yaşına göre yapılması gereken aşıları tam mı?" is
  read as the signed "Evet, tam" for the parent's check (it was unread three times, then "Bilmiyorum"); a
  vaccine said missing is "Eksik aşısı var"; a negated reply stays unread. Only a reply no earlier rule read.
- N17 (sim review r27, P16): "biraz halsiz ama oynuyor" to the drowsy and floppy red flag is a "no" for the
  parent's check (it was unread three times, then ``unknown``); a child said to be very sleepy, hard to wake
  or floppy is never read so.
- M5 (sim review r25, P7, P8, P11): a bare "yok" to the RED core's open closing question is left out of the
  staff RED text ("Hastanın eklediği: “yok”" told the staff on the way nothing); a real addition stays
  word for word.

Signed revision 31 (owner decision 134, docs/review/signoff-r31.md): R3.1 a child's told belly ache asks the
four signed questions (RED on green vomit or a swollen belly, YELLOW on blood in the stool or a migrating
pain), R9 the relative's fever line in the RED core, N18 the FTR back red flags, M2 "evet merdivende"
abstains, L1 the split dehydration question, R6 and R10 the reader words, N6 no follow prompt 1 after a story
red flag, D6 the family counts optional and last, M4 the allergy reason.

D1 (premise loops) is covered by ``test_r27_flow.py`` (``test_d1_*``) and ``packages/protocols/tests/
test_r25_reader.py``; M3 (one return line after the off-topic redirect) by the booth's
``tests/unit/dialogue.test.tsx``.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import answer_text, interpret, replay
from tests.test_confirm_redflag import confirm, confirm_all, say
from tests.test_medicine_clarify_api import staff
from tests.test_r24_flow import P3, R3
from tests.test_r29_flow import _finish, _story, _told

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def _at(client, staff_headers, dept: str, turns: list[str], item: str) -> tuple[str, dict[str, Any]]:
    """The session with ``item`` the question on screen, every earlier question answered safely."""
    sid, state = await _story(client, staff_headers, dept, turns)
    if state["screen"] == "confirm":
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        state = r.json()
    state, asked = await replay(client, sid, state, {}, stop=item, limit=80)
    assert (state.get("question") or {}).get("item_id") == item, asked
    return sid, state


def _read(body: dict[str, Any]) -> list[tuple[Any, Any]]:
    return [(c.get("code") or c.get("value"), c.get("confidence")) for c in body.get("candidates") or []]


# ------------------------------------------------------------------ R7, the vaccines in the parent's words

CHILD_BELLY = ["kızımın karnı ağrıyor, bir kere kustu"]


@pytest.mark.parametrize(
    ("said", "read"),
    [
        ("aşıları tam", [("tam", "needs_check")]),
        ("tam, hepsi yapıldı", [("tam", "needs_check")]),
        ("evet hepsi yapıldı", [("tam", "needs_check")]),
        ("bir aşısı eksik", [("eksik", "needs_check")]),
        ("eksikleri var", [("eksik", "needs_check")]),
        ("tam değil", []),
        # Read by the earlier rules, unchanged: the patient's "Bilmiyorum", the signed option named.
        ("tam mı bilmiyorum", [("bilmiyorum", "confident")]),
        ("bazıları tam bazıları eksik", [("eksik", "needs_check")]),
    ],
)
async def test_r7_the_vaccines_said_complete_or_missing_are_read_for_the_check(
    make_app, staff_headers, inference, said, read
):
    async with client_for(make_app()) as client:
        sid, _ = await _at(client, staff_headers, "pediatri", CHILD_BELLY, "child_vaccines")
        assert _read(await interpret(client, sid, "child_vaccines", said)) == read


async def test_r7_p34_aşıları_tam_is_asked_once_and_recorded_as_the_signed_option(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, state = await _at(client, staff_headers, "pediatri", CHILD_BELLY, "child_vaccines")
        state, asked = await replay(client, sid, state, {"child_vaccines": "aşıları tam"}, limit=80)
        assert asked.count("child_vaccines") == 1, asked
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        rows = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        assert rows["child_vaccines"]["value_tr"] == "Evet, tam", rows["child_vaccines"]


# ------------------------------------------------------------------ N17, a drowsy child said to be playing

CHILD_FEVER = ["oğlumun iki gündür ateşi var"]


@pytest.mark.parametrize(
    ("said", "read"),
    [
        ("biraz halsiz ama oynuyor", [("no", "needs_check")]),
        ("halsiz ama yine de oynuyor", [("no", "needs_check")]),
        ("biraz halsiz fakat oyun oynayabiliyor", [("no", "needs_check")]),
        ("çok halsiz ama oynuyor arada", []),
        # A drowsy word the earlier rules read stays a checked yes (the safe side), as before.
        ("biraz uykulu fakat oyun oynayabiliyor", [("yes", "needs_check")]),
        ("uyuyor ama uyandırınca oynuyor", [("yes", "needs_check")]),
        ("biraz halsiz", []),
    ],
)
async def test_n17_a_child_said_to_be_playing_is_a_checked_no_never_when_drowsy_words_are_strong(
    make_app, staff_headers, inference, said, read
):
    async with client_for(make_app()) as client:
        sid, _ = await _at(client, staff_headers, "pediatri", CHILD_FEVER, "child_lethargy")
        assert _read(await interpret(client, sid, "child_lethargy", said)) == read


# ------------------------------------------------------------------ M5, a bare "yok" to the closing question


async def _closing(make_app, staff_headers, said: str) -> str:
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", P3)
        state, asked = await replay(client, sid, state, {**R3, "red_core_anything_else": said}, limit=40)
        assert asked[-1] == "red_core_anything_else" and state["red"] is not None, asked
        return str(state["red"]["staff_text_tr"])


@pytest.mark.parametrize("said", ["yok", "hayır", "yok yok", "Yok."])
async def test_m5_a_bare_no_to_the_closing_question_is_not_in_the_staff_red_text(
    make_app, staff_headers, inference, said
):
    text = await _closing(make_app, staff_headers, said)
    assert "Hastanın eklediği" not in text, text
    assert text.startswith("Kurtarıcı sprey kullanımı (haftada)"), text


async def test_m5_an_addition_stays_word_for_word(make_app, staff_headers, inference):
    text = await _closing(make_app, staff_headers, "yok başka, sadece göğsüm sıkışıyor")
    assert "Hastanın eklediği: “yok başka, sadece göğsüm sıkışıyor”" in text, text


# ================================================================== signed revision 31 (decision 134)

RED_CHILD = "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Lütfen çocuğunuzun yanından ayrılmayın."
BELLY = ["kızımın karnı sancılanıyor, bir kere kustu"]
# Revision 38 (decision 201): green vomit is asked once, by revision 33's always-asked `child_green_vomit`;
# revision 31's after-belly-ache `child_bilious_vomit` is retired.
BELLY_QUESTIONS = (
    "child_stool_blood",
    "child_belly_distension",
    "child_pain_migration",
)
YES_BELLY = {"child_belly_pain": "evet"}


async def test_r3_1_a_told_child_belly_ache_asks_the_four_questions_before_the_end_check(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "pediatri", BELLY)
        assert _told(state).get("child_belly_pain") == "yes", _told(state)  # recorded from the story
        state, asked = await replay(client, sid, state, YES_BELLY, limit=80)
        assert {*BELLY_QUESTIONS, "child_green_vomit"} <= set(asked), asked
        once = ("child_belly_pain", "child_green_vomit", *BELLY_QUESTIONS)
        assert all(asked.count(i) == 1 for i in once), asked
        flags = [asked.index(i) for i in BELLY_QUESTIONS[:2]]
        assert "severe_bleeding" not in asked[: min(flags)], asked  # before the bleeding screen
        assert state["screen"] == "confirm", state["screen"]  # all before the end check


async def test_r3_1_no_belly_question_without_a_belly_ache(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "pediatri", ["oğlumun iki gündür ateşi var"])
        state, asked = await replay(client, sid, state, {}, limit=80)
        assert not {"child_belly_pain", *BELLY_QUESTIONS} & set(asked), asked


@pytest.mark.parametrize(
    ("flag", "rule"),
    [
        ("child_green_vomit", "r_child_green_vomit"),
        ("child_belly_distension", "r_child_belly_distension"),
    ],
)
async def test_r3_1_green_vomit_or_a_swollen_belly_is_red(make_app, staff_headers, inference, flag, rule):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "pediatri", BELLY)
        state, asked = await replay(client, sid, state, YES_BELLY, stop=flag, limit=80)
        assert state["question"]["item_id"] == flag, asked
        state, value = await answer_text(client, sid, state["question"], "evet", "r31")
        assert value == "yes" and state["screen"] in ("red", "red_core"), state["screen"]
        assert state["red"]["text_tr"] == RED_CHILD, state["red"]
        summary = await staff(client, sid, staff_headers)
        assert summary["triage"]["level"] == "RED" and summary["triage"]["rules_fired"][0] == rule, summary[
            "triage"
        ]


@pytest.mark.parametrize(
    ("item", "rule"),
    [("child_stool_blood", "y_child_stool_blood"), ("child_pain_migration", "y_child_pain_migration")],
)
async def test_r3_1_blood_in_the_stool_or_a_migrating_pain_is_yellow(
    make_app, staff_headers, inference, item, rule
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "pediatri", BELLY)
        state, asked = await replay(client, sid, state, {**YES_BELLY, item: "evet"}, limit=80)
        assert item in asked and state.get("red") is None, asked
        summary = await _finish(client, sid, state, staff_headers)
        assert summary["triage"]["level"] == "YELLOW" and rule in summary["triage"]["rules_fired"], summary[
            "triage"
        ]


async def test_r3_1_a_belly_red_flag_left_unknown_is_yellow_with_the_staff_line(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "pediatri", BELLY)
        replies = {**YES_BELLY, "child_belly_distension": "bilmiyorum"}
        state, _ = await replay(client, sid, state, replies, limit=80)
        summary = await _finish(client, sid, state, staff_headers)
        assert "y_child_red_flag_unknown" in summary["triage"]["rules_fired"], summary["triage"]
        assert "Yanıtlanmadı: Karında belirgin şişlik (bilinmiyor)" in str(summary), summary["triage"]


# ------------------------------------------------------------------ R9, the relative's fever line

CONFUSED_RELATIVE = ["babam için yazıyorum. babam sabahtan beri çok uykulu ve kafası karışık, bizi tanımıyor"]
FEVER_PROXY = "Hastanın ateşi var mı, ya da son günlerde ateşlendi mi?"


async def test_r9_the_red_core_asks_a_relative_the_patients_fever(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", CONFUSED_RELATIVE)
        replies = {"drowsy_confused": "evet"}
        state, asked = await replay(client, sid, state, replies, stop="fever_present", limit=60)
        assert state["question"]["item_id"] == "fever_present", asked
        assert state["question"]["text_tr"] == FEVER_PROXY, state["question"]
        assert "Ateşiniz" not in str(state["question"]["text_tr"])


async def test_r9_the_patient_still_hears_the_signed_second_person_line(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "enfeksiyon_hastaliklari", ["üç gündür halsizim"])
        state, asked = await replay(client, sid, state, {}, stop="fever_present", limit=60)
        assert state["question"]["text_tr"] == "Ateşiniz var mı, ya da son günlerde ateşlendiniz mi?", asked


# ------------------------------------------------------------------ N18, the FTR back red flags

#: The told pain site confirmed at its check (the replay's safe value would pick another site).
BACK = {"pain_sites": "belim"}


async def test_n18_ftr_belim_agriyor_asks_the_back_red_flags(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "fiziksel_tip_rehabilitasyon", ["belim ağrıyor"])
        assert "bel" in (_told(state).get("pain_sites") or []), _told(state)  # the story's pain site
        state, asked = await replay(client, sid, state, BACK, limit=80)
        assert {"bladder_bowel_change", "saddle_anaesthesia"} <= set(asked), asked


async def test_n18_a_yes_to_a_back_red_flag_is_red_in_ftr(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "fiziksel_tip_rehabilitasyon", ["belim ağrıyor"])
        state, asked = await replay(client, sid, state, BACK, stop="saddle_anaesthesia", limit=80)
        assert state["question"]["item_id"] == "saddle_anaesthesia", asked
        state, value = await answer_text(client, sid, state["question"], "evet", "r31")
        assert value == "yes" and state["red"] is not None, state["screen"]
        summary = await staff(client, sid, staff_headers)
        assert summary["triage"]["rules_fired"][0] == "r_saddle_anaesthesia", summary["triage"]


# ------------------------------------------------------------------ M2, a contradicting activity word


async def test_m2_evet_merdivende_abstains_and_the_question_is_asked_again(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at(
            client, staff_headers, "gogus_hastaliklari", ["nefesim daralıyor"], "breathless_at_rest"
        )
        # No reading: the booth puts the same question again, with its buttons; nothing is recorded.
        assert _read(await interpret(client, sid, "breathless_at_rest", "evet merdivende")) == []
        assert _read(await interpret(client, sid, "breathless_at_rest", "evet")) == [("yes", "needs_check")]
        assert _read(await interpret(client, sid, "breathless_at_rest", "evet, otururken de")) == [
            ("yes", "needs_check")
        ]


# ------------------------------------------------------------------ L1, the split dehydration question

DIARRHOEA = ["oğlum dünden beri ishal, iki kere kustu"]


async def test_l1_the_urine_and_the_mouth_are_two_questions(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at(client, staff_headers, "pediatri", DIARRHOEA, "child_dehydration")
        assert state["question"]["text_tr"] == "Çocuğunuz her zamankinden çok daha az çiş yapıyor mu?"
        assert _read(await interpret(client, sid, "child_dehydration", "çişi normal, su içiyor")) == [
            ("no", "needs_check")
        ]
        state, asked = await replay(
            client, sid, state, {"child_dehydration": "çişi normal, su içiyor"}, limit=80
        )
        assert asked.count("child_dehydration") == 1 and "child_dry_mouth" in asked, asked


async def test_l1_a_dry_mouth_is_red(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at(client, staff_headers, "pediatri", DIARRHOEA, "child_dry_mouth")
        assert (
            state["question"]["text_tr"]
            == "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?"
        )
        state, value = await answer_text(client, sid, state["question"], "evet ağzı kupkuru", "r31")
        assert value == "yes" and state["red"] is not None, state["screen"]
        summary = await staff(client, sid, staff_headers)
        assert summary["triage"]["rules_fired"][0] == "r_child_dry_mouth", summary["triage"]


# ------------------------------------------------------------------ R6, R10, the signed reader words


@pytest.mark.parametrize("said", ["yok", "hayır", "kullanmıyorum"])
async def test_r6_a_bare_no_to_alcohol_is_never(make_app, staff_headers, inference, said):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await _at(client, staff_headers, "noroloji", ["başım dönüyor"], "alcohol_use")
        assert [code for code, _ in _read(await interpret(client, sid, "alcohol_use", said))] == ["hic"]


async def test_r10_kivraniyorum_to_the_0_10_question_is_the_told_verbal_severity(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at(client, staff_headers, "dahiliye", ["iki gündür karnım ağrıyor"], "severity")
        state, asked = await replay(client, sid, state, {"severity": "çok şiddetli, kıvranıyorum"}, limit=80)
        assert asked.count("severity") == 1 and "severity_verbal" not in asked, asked
        assert _told(state).get("severity_verbal") == "cok", _told(state)


# ------------------------------------------------------------------ N6, no prompt 1 after a story red flag


@pytest.mark.follow_prompts_on
async def test_n6_a_story_red_flag_skips_follow_prompt_1(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await redflag.at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="otururken bile nefes alamıyorum, çok zorlanıyorum")
        assert _told(state).get("breathless_at_rest") == "yes", _told(state)
        follow = (state.get("narrative") or {}).get("follow_prompt")
        assert follow is None or follow["n"] != 1, follow


@pytest.mark.follow_prompts_on
async def test_n6_without_a_red_flag_prompt_1_is_offered(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await redflag.at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="üç gündür öksürüğüm var")
        assert state["narrative"]["follow_prompt"]["n"] == 1, state["narrative"]


# ------------------------------------------------------------------ D6, M4


async def test_d6_the_family_counts_are_optional_and_last(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", ["ayak bileğimi burktum"])
        state, asked = await replay(client, sid, state, {}, limit=80)
        family = [i for i in ("siblings_sisters", "siblings_brothers", "children_any") if i in asked]
        assert all(asked.index(i) > asked.index("allergies") for i in family), asked
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        rows = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        for item in ("siblings_sisters", "siblings_brothers"):
            assert item not in rows or rows[item].get("tier") in (None, "T2"), rows[item]


async def test_m4_the_allergy_question_gives_its_own_reason(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at(client, staff_headers, "dahiliye", ["iki gündür karnım ağrıyor"], "allergies")
        assert (
            state["question"]["why_tr"]
            == "Size zarar verebilecek bir ilacın ya da yiyeceğin verilmemesi için soruyoruz."
        )
