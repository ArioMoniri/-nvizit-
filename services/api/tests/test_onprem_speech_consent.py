"""On the pod the booth's voice is the hospital's own (issue #271, PR #322): speech needs no AI / cross-border
consent there, while the cloud keeps it (tests/test_readback_tts.py). The model lanes keep the AI consent in
every profile, as the on-prem consent text says."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import consent
from onvizit_api.booth_service import BoothService
from onvizit_api.consent import HEALTH_DATA
from tests.pod import case

FREE_TEXT = "Anlattıklarınızı şöyle not aldım: üç gündür başım ağrıyor."


def test_speech_needs_the_ai_consent_only_in_the_cloud() -> None:
    assert consent.speech_needs_ai(SimpleNamespace(deployment="cloud")) is True
    assert consent.speech_needs_ai(SimpleNamespace(deployment="onprem")) is False
    assert consent.speech_needs_ai(SimpleNamespace()) is True  # unknown: the stricter rule


async def test_pod_speaks_session_text_without_the_ai_consent(pod_factory) -> None:
    one = case(IdentityGenerator(seed=322), "dahiliye", age=45, sex="F")
    pod = pod_factory(one)
    sid, _ = await pod.begin(one.person.tc, scopes=[HEALTH_DATA])
    r = await pod.client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": FREE_TEXT, "language": "tr"})
    assert r.status_code == 200, r.text
    assert any(b.get("text_tr") == FREE_TEXT for b in pod.inference.tts_requests)
    # The model lanes still wait for the AI consent on the pod.
    async with pod.services.sessionmaker() as db:
        assert await BoothService(pod.services).ai_allowed(db, uuid.UUID(sid), "extraction") is False
