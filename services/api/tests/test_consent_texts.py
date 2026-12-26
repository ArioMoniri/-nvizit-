"""A consent is recorded only against a text the booth shows (12-24 review, issue 2).

On 12-24 a scripted client renewed two patients' consent with its own placeholder hash (the same for both
scopes); the api took it because it only checked the hash was 64 hex characters. Now the hash must be the
sha256 of the text the booth shows for that scope (content/consent/text_sha256.json, made from the booth's
texts and kept in step by its unit test ``tests/unit/consentHashes.test.ts``).
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import consent_texts
from onvizit_api.consent import AI_CROSS_BORDER, BOOTH_SCOPES, HEALTH_DATA
from tests.pod import PACKS, case

SHIPPED = PACKS.parent / "consent" / "text_sha256.json"
#: The go-live check's old placeholder (sha256 of "onvizit-acceptance"), the hash seen on 12-24.
PLACEHOLDER = hashlib.sha256(b"onvizit-acceptance").hexdigest()


def settings(deployment: str = "onprem", packs: Path = PACKS) -> Any:
    return SimpleNamespace(deployment=deployment, packs_dir=str(packs))


def test_the_shipped_file_names_every_scope_in_every_language_and_deployment() -> None:
    doc = json.loads(SHIPPED.read_text(encoding="utf-8"))
    assert doc["terms_version"] == "kvkk-aydinlatma-v2"
    assert set(doc["texts"]) == {"cloud", "onprem"}
    for by_lang in doc["texts"].values():
        assert set(by_lang) == {"tr", "en", "ar", "ru"}
        for texts in by_lang.values():
            assert set(texts) == set(BOOTH_SCOPES)
            assert all(re.fullmatch(r"[0-9a-f]{64}", h) for h in texts.values())
            assert len(set(texts.values())) == len(texts)  # each scope its own text
    # The pod's Turkish texts, as recorded by the real visits of 12-24.
    onprem_tr = doc["texts"]["onprem"]["tr"]
    assert onprem_tr[HEALTH_DATA].startswith("5d1d4ac0")
    assert onprem_tr[AI_CROSS_BORDER].startswith("1b6e7a")


def test_shown_gives_the_booth_its_terms_version_and_hashes() -> None:
    tr = consent_texts.shown(settings(), "tr")
    assert tr["terms_version"] == "kvkk-aydinlatma-v2"
    assert set(tr["text_sha256"]) == set(BOOTH_SCOPES)
    assert consent_texts.shown(settings(), "ar")["terms_version"] == "kvkk-aydinlatma-v2:ar"
    assert consent_texts.shown(settings("cloud"), "tr")["text_sha256"] != tr["text_sha256"]


@pytest.mark.consent_texts_on
def test_unknown_names_every_scope_whose_hash_is_no_shown_text() -> None:
    real = consent_texts.shown(settings(), "tr")["text_sha256"]
    scopes = [HEALTH_DATA, AI_CROSS_BORDER]
    assert consent_texts.unknown(settings(), "tr", real, scopes) == []
    assert consent_texts.unknown(settings(), "tr", dict.fromkeys(scopes, PLACEHOLDER), scopes) == scopes
    # The right text of the other scope, of another language or of the other deployment is not this one.
    swapped = {HEALTH_DATA: real[AI_CROSS_BORDER], AI_CROSS_BORDER: real[HEALTH_DATA]}
    assert consent_texts.unknown(settings(), "tr", swapped, scopes) == scopes
    english = consent_texts.shown(settings(), "en")["text_sha256"]
    assert consent_texts.unknown(settings(), "tr", english, scopes) == scopes
    cloud = consent_texts.shown(settings("cloud"), "tr")["text_sha256"]
    assert consent_texts.unknown(settings(), "tr", cloud, scopes) == scopes
    # One hash for two scopes is the text of at most one of them.
    for one in (real[HEALTH_DATA], real[AI_CROSS_BORDER]):
        assert consent_texts.unknown(settings(), "tr", dict.fromkeys(scopes, one), scopes) != []


@pytest.mark.consent_texts_on
def test_an_earlier_version_or_text_is_refused_once_a_new_one_is_shown() -> None:
    real = consent_texts.shown(settings(), "tr")["text_sha256"]
    scopes = [HEALTH_DATA, AI_CROSS_BORDER]
    assert consent_texts.unknown(settings(), "tr", real, scopes, "kvkk-aydinlatma-v2") == []
    assert consent_texts.unknown(settings(), "tr", real, scopes, "kvkk-aydinlatma-v1") == scopes
    assert consent_texts.unknown(settings(), "en", real, scopes, "kvkk-aydinlatma-v2:en") == scopes
    # The hash of an earlier wording (any other text) is no shown text.
    older = {s: hashlib.sha256(f"eski metin {s}".encode()).hexdigest() for s in scopes}
    assert consent_texts.unknown(settings(), "tr", older, scopes, "kvkk-aydinlatma-v2") == scopes


@pytest.mark.consent_texts_on
def test_an_unreadable_file_refuses_every_scope(tmp_path: Path) -> None:
    (tmp_path / "packs").mkdir()
    scopes = [HEALTH_DATA]
    real = consent_texts.shown(settings(), "tr")["text_sha256"]
    # Refused, and said as such: the booth sends the patient to staff, not back to the consent screen.
    with pytest.raises(consent_texts.ConsentTextsUnavailable):
        consent_texts.unknown(settings(packs=tmp_path / "packs"), "tr", real, scopes)


def test_unreadable_texts_tell_every_patient_language_to_ask_staff() -> None:
    """C-MED on a5b30f7e7: an en/ar/ru patient sees the booth's own translated staff line (its kiosk refusal
    body, word for word), never the Turkish message or the generic "try again"."""
    from onvizit_api.languages import GENERIC_ERROR, patient_error

    web = PACKS.parents[1] / "apps" / "patient-web" / "src" / "i18n"
    for lang in ("en", "ar", "ru"):
        said = patient_error("consent_texts_unavailable", lang)
        assert said and said != GENERIC_ERROR[lang]
        kiosk = re.search(
            r'kiosk: \{ title: "[^"]*", body: "([^"]*)" \}', (web / f"{lang}.ts").read_text("utf-8")
        )
        assert kiosk and kiosk[1] == said, lang
    assert (
        patient_error("consent_texts_unavailable", "tr") is None
    )  # message_tr: «Lütfen görevliye başvurun.»


def test_an_api_without_the_texts_starts_and_logs_an_error(tmp_path: Path, caplog) -> None:
    """Owner decision 2026-12-26 (option B): the api starts (staff screens keep working), logs an error;
    the pod is reported degraded by `onvizitctl health` and every consent goes to staff."""
    (tmp_path / "packs").mkdir()
    for env in ("production", "test"):
        missing = SimpleNamespace(deployment="onprem", packs_dir=str(tmp_path / "packs"), env=env)
        caplog.clear()
        with caplog.at_level("ERROR", logger="onvizit.api.consent_texts"):
            assert consent_texts.check_startup(missing) is False
        assert "consent_texts_unreadable" in caplog.text and "patients are sent to staff" in caplog.text
    assert consent_texts.check_startup(SimpleNamespace(**{**vars(settings()), "env": "production"})) is True


async def _start(pod: Any, tc: str) -> str:
    found = await pod.lookup(tc)
    r = await pod.session(found["lookup_id"])
    assert r.status_code == 201, r.text
    return str(r.json()["session_id"])


@pytest.mark.integration
@pytest.mark.consent_texts_on
async def test_a_placeholder_hash_is_refused_and_the_shown_texts_are_taken(pod_factory) -> None:
    c = case(IdentityGenerator(seed=2412), "kardiyoloji")
    pod = pod_factory(c)
    sid = await _start(pod, c.person.tc)
    scopes = [HEALTH_DATA, AI_CROSS_BORDER]
    body = {"terms_version": "kvkk-aydinlatma-v2", "scopes": scopes}

    events = "SELECT count(*) AS n FROM events WHERE session_id = $1"
    before = (await pod.fetch(events, uuid.UUID(sid)))[0]["n"]
    shown = await pod.client.get("/api/v1/booth/consent-texts?lang=tr")
    assert shown.status_code == 200, shown.text
    assert shown.json()["terms_version"] == "kvkk-aydinlatma-v2"
    hashes = shown.json()["text_sha256"]
    refused = [
        {**body, "text_sha256": dict.fromkeys(scopes, PLACEHOLDER)},  # the 12-24 acceptance placeholder
        {**body, "text_sha256": {HEALTH_DATA: hashes[AI_CROSS_BORDER], AI_CROSS_BORDER: hashes[HEALTH_DATA]}},
        {**body, "text_sha256": dict.fromkeys(scopes, hashes[HEALTH_DATA])},  # one hash for two scopes
        {**body, "terms_version": "kvkk-aydinlatma-v1", "text_sha256": {s: hashes[s] for s in scopes}},
    ]
    for wrong in refused:
        r = await pod.client.post(f"/api/v1/sessions/{sid}/consent", json=wrong)
        assert r.status_code == 422 and r.json()["error"]["code"] == "consent_text_unknown", r.text
    # A refusal writes nothing to the session: no consent recorded or renewed.
    assert (await pod.fetch(events, uuid.UUID(sid)))[0]["n"] == before
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent", json={**body, "text_sha256": {s: hashes[s] for s in scopes}}
    )
    assert r.status_code == 200, r.text
    assert r.json()["screen"] == "narrative"


@pytest.mark.integration
@pytest.mark.consent_texts_on
async def test_unreadable_texts_send_the_patient_to_staff_never_back_to_consent(
    pod_factory, monkeypatch, tmp_path
) -> None:
    """The orchestrator's v1.0.1 condition: with the texts unreadable (at start or later on), the consent
    is refused with the staff message, not retryable (the booth offers no "Tekrar dene"), and nothing is
    recorded; never the consent screen again and again."""
    c = case(IdentityGenerator(seed=2413), "kardiyoloji")
    pod = pod_factory(c)
    sid = await _start(pod, c.person.tc)
    scopes = [HEALTH_DATA, AI_CROSS_BORDER]
    hashes = consent_texts.shown(settings(), "tr")["text_sha256"]
    monkeypatch.setattr(consent_texts, "path", lambda _settings: tmp_path / "gone" / "text_sha256.json")
    events = "SELECT count(*) AS n FROM events WHERE session_id = $1"
    before = (await pod.fetch(events, uuid.UUID(sid)))[0]["n"]
    body = {
        "terms_version": "kvkk-aydinlatma-v2",
        "scopes": scopes,
        "text_sha256": {s: hashes[s] for s in scopes},
    }
    r = await pod.client.post(f"/api/v1/sessions/{sid}/consent", json=body)
    assert r.status_code == 503, r.text
    error = r.json()["error"]
    assert error["code"] == "consent_texts_unavailable" and error["retryable"] is False
    assert error["message_tr"] == "Lütfen görevliye başvurun."
    assert (await pod.fetch(events, uuid.UUID(sid)))[0]["n"] == before


@pytest.mark.integration
async def test_consent_texts_refuses_a_language_not_offered(pod_factory) -> None:
    pod = pod_factory()
    r = await pod.client.get("/api/v1/booth/consent-texts?lang=xx")
    assert r.status_code == 422 and r.json()["error"]["code"] == "language_unavailable"
