"""Site N7: a visit that ran without the model (the hospital's model service refused connections for 45
minutes). Its row says so (``_onvizit.degraded.model``) and keeps the patient's own words: in the complaint
field (as before: the signed template's Yakınma is the patient's account) and whole in
``_onvizit.narrative_verbatim``. A visit the model answered, or one without AI consent, carries no flag."""

from __future__ import annotations

import json

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols.previsit_html import DEGRADED_MODEL_NOTICE

from onvizit_api.consent import HEALTH_DATA
from tests.pod import PodInference, case

pytestmark = pytest.mark.integration
SAID = "Birkaç gündür göğsümde ağrı var."


def _extras(row) -> dict:
    return json.loads(row["content_json"])["_onvizit"]


async def test_a_visit_without_the_model_is_flagged_and_keeps_the_patient_s_own_words(pod_factory) -> None:
    one = case(IdentityGenerator(seed=7301), "dahiliye", age=52, sex="F")
    pod = pod_factory(one, inference=PodInference(texts="off"))  # the note and story lanes do not answer
    await pod.interview(one.person.tc)
    row = await pod.row(one.person.tc)
    extras = _extras(row)
    assert extras["degraded"] == {"model": True}
    assert extras["narrative_verbatim"] == [SAID]
    assert extras["note"]["mode"] == "template"
    # The raw complaint is kept today: in the complaint field of the form and in the patient's story.
    content = json.loads(row["content_json"])
    assert SAID.rstrip(".") in json.dumps(content, ensure_ascii=False).replace("\\n", " ")
    assert SAID in row["patient_story"]
    # The doctor's line, signed under owner decision 162: on the card, above the reason block.
    html = row["html"]
    assert html.count(f'<p class="inc" data-degraded="model">{DEGRADED_MODEL_NOTICE}</p>') == 1
    assert html.index('data-degraded="model"') < html.index('data-block="reason"')


async def test_a_visit_the_model_answered_carries_no_flag(pod_factory) -> None:
    one = case(IdentityGenerator(seed=7302), "dahiliye", age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(texts="lane"))
    await pod.interview(one.person.tc)
    row = await pod.row(one.person.tc)
    extras = _extras(row)
    assert "degraded" not in extras and extras["narrative_verbatim"] == []
    assert 'data-degraded="model"' not in row["html"]


async def test_a_visit_without_ai_consent_is_not_a_visit_without_the_model(pod_factory) -> None:
    one = case(IdentityGenerator(seed=7303), "dahiliye", age=33, sex="F")
    pod = pod_factory(one, inference=PodInference(texts="off"))
    await pod.interview(one.person.tc, scopes=[HEALTH_DATA])
    row = await pod.row(one.person.tc)
    assert "degraded" not in _extras(row)
    assert 'data-degraded="model"' not in row["html"]
