"""Patient languages against the real engine and content/packs: listing, gate, phrases, an English
session end to end (localized questions, RED, summary, signed document), errors and interpretation."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select

from tests.conftest import client_for, make_settings
from tests.flows import ATTESTATIONS, PNG, TEXT_HASH, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
ALL = "tr,en,ar,ru"


async def _app(db_url, tmp_path, issuer, inference, **overrides: Any):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), **overrides),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    return app, net


@pytest.fixture
async def tr_app(db_url, tmp_path, issuer, inference):
    app, net = await _app(db_url, tmp_path, issuer, inference)
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


@pytest.fixture
async def ml_app(db_url, tmp_path, issuer, inference):
    app, net = await _app(
        db_url, tmp_path, issuer, inference, booth_languages=ALL, allow_unreviewed_translations=True
    )
    inference.rank_status = 500
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def consent(client, sid: str, terms_version: str) -> Any:
    from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, VOICE

    scopes = [HEALTH_DATA, AI_CROSS_BORDER, VOICE]
    return await client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": terms_version,
            "scopes": scopes,
            "text_sha256": {s: TEXT_HASH for s in scopes},
        },
    )


async def to_questions_in(client, staff_headers, language: str, dept: str = "kardiyoloji") -> tuple[str, Any]:
    sid = await start(client, staff_headers, language=language)
    r = await consent(client, sid, f"kvkk-2026-01:{language}")
    assert r.status_code == 200, r.text
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.status_code == 200, r.text
    r = await client.post(
        f"/api/v1/sessions/{sid}/narrative", json={"text": "It hurts.", "source": "typed", "done": True}
    )
    assert r.status_code == 200, r.text
    return sid, r.json()


def safe_value(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][0]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") if q.get("min") is not None else 1
    return "Nothing else."


async def answer(client, sid: str, q: dict[str, Any], value: Any, n: int) -> Any:
    return await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"t{n}"},
    )


async def test_turkish_only_by_default(tr_app, staff_headers):
    async with client_for(tr_app) as client:
        assert (await client.get("/api/v1/booth/languages")).json() == [
            {"code": "tr", "name": "Türkçe", "dir": "ltr", "reviewed": True}
        ]
        body = {"first_name": "A", "last_name": "B", "protocol_no": "P-1", "language": "en"}
        r = await client.post("/api/v1/booth/sessions", json=body, headers=staff_headers)
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "language_unavailable"
        assert r.json()["error"]["message_tr"] == "Bu dil şu anda kullanılamıyor."
        body["language"] = "fr"
        assert (
            await client.post("/api/v1/booth/sessions", json=body, headers=staff_headers)
        ).status_code == 422


async def test_languages_and_phrases(ml_app):
    async with client_for(ml_app) as client:
        langs = (await client.get("/api/v1/booth/languages")).json()
        assert [x["code"] for x in langs] == ["tr", "en", "ar", "ru"]
        assert {x["code"]: x["dir"] for x in langs}["ar"] == "rtl"
        assert [x["reviewed"] for x in langs] == [
            True,
            True,
            True,
            True,
        ]  # signed, SIGNOFF.md revisions 5 and 9
        r = await client.get("/api/v1/booth/phrases?lang=ar")
        assert r.status_code == 200
        body = r.json()
        assert body["lang"] == "ar"
        for key in ("greeting", "how_it_works", "confirm_prefix", "ack_short_1", "staff_coming", "closing"):
            assert body["phrases"][key], key
        assert (await client.get("/api/v1/booth/phrases?lang=tr")).json()["phrases"][
            "confirm_prefix"
        ] == "Yani"
        r = await client.get("/api/v1/booth/phrases?lang=xx")
        assert r.status_code == 422 and r.json()["error"]["code"] == "language_unavailable"
        depts = (await client.get("/api/v1/booth/departments")).json()
        assert depts[-1]["code"] == "genel"
        assert len(depts) == 26
        ped = next(d for d in depts if d["code"] == "pediatri")
        assert ped["names"] == {"en": "Paediatrics (Child Health)", "ar": "طب الأطفال", "ru": "Педиатрия"}


async def test_consent_terms_must_be_in_the_session_language(ml_app, staff_headers):
    async with client_for(ml_app) as client:
        sid = await start(client, staff_headers, language="ru")
        r = await consent(client, sid, "kvkk-2026-01")
        assert r.status_code == 422
        err = r.json()["error"]
        assert err["code"] == "consent_language_mismatch"
        assert err["language"] == "ru" and err["message"] != err["message_tr"]
        assert (await consent(client, sid, "kvkk-2026-01:en")).status_code == 422
        assert (await consent(client, sid, "kvkk-2026-01:ru")).status_code == 200


async def test_english_session_end_to_end(ml_app, staff_headers):
    services = ml_app.state.services
    async with client_for(ml_app) as client:
        sid, state = await to_questions_in(client, staff_headers, "en")
        assert state["language"] == "en"
        assert state["screen"] == "question"
        en = protocols.PackRegistry.load(PACKS).localized("kardiyoloji", "en")
        assert state["question"]["text_tr"] == en.clips[f"item:{state['question']['item_id']}:text"].text
        # Decision A (#481): the Turkish clip key of the same line, for the Turkish line video it borrows.
        tr = protocols.PackRegistry.load(PACKS).localized("kardiyoloji", "tr")
        assert (
            state["question"]["video_key_tr"] == tr.clips[f"item:{state['question']['item_id']}:text"].sha256
        )
        assert state["question"]["video_key_tr"] != state["question"]["clip_sha256"]
        n = 0
        while state["screen"] == "question":
            n += 1
            assert n < 80
            r = await answer(client, sid, state["question"], safe_value(state["question"]), n)
            assert r.status_code == 200, r.text
            state = r.json()
        # The single batched check at the end: the complaint in the patient's own words.
        assert state["screen"] == "confirm"
        # (A history answer may also have stated other items: pending "implied" facts, R2-M7.)
        [fact] = [f for f in state["pending_confirmations"] if f["origin"] != "implied"]
        assert fact["item_id"] == "chief_complaint" and fact["value_tr"] == "It hurts."
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        state = (
            await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        ).json()
        assert state["screen"] == "summary"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        assert summary["language"] == "en"
        assert "record_tr" not in summary  # no separate Turkish copy
        # Owner report 2026-12: the read-back is a brief history of today's visit: no negatives, never
        # the complaint's raw words (they are in the complaint's own row).
        assert summary["readback_text_tr"] and "You said you do not have: " not in summary["readback_text_tr"]
        assert "It hurts" not in summary["readback_text_tr"]
        answered = [i for s in summary["sections"] for i in s["items"] if i["status"] == "answered"]
        assert answered and all(i["confirmed"] is True for i in answered)
        # The complaint comes from the narrative in the patient's own words; the rest were asked.
        complaint = next(i for i in answered if i["item_id"] == "chief_complaint")
        assert complaint["source"] == "narrative" and complaint["value_tr"] == "It hurts."
        # r10 m3: a "no" implied by another answer (checked at the end) shows as implied.
        assert all(i["source"] in {"answer", "implied"} for i in answered if i is not complaint)
        assert summary["unconfirmed"] == []
        r = await client.post(
            f"/api/v1/sessions/{sid}/summary/approve",
            json={"section_ids": "all", "document_hash": summary["document_hash"]},
        )
        assert r.json()["screen"] == "readback"
        r = await client.post(
            f"/api/v1/sessions/{sid}/signature",
            json={
                "document_hash": summary["document_hash"],
                "attestations": ATTESTATIONS,
                "signature_png_b64": PNG,
                "signed_at_client": "2026-12-10T10:05:00Z",
            },
        )
        assert r.status_code == 200, r.text
        from onvizit_api.models import SignedDocument

        async with services.sessionmaker() as db:
            signed = (await db.execute(select(SignedDocument))).scalar_one()
            document = await services.vault.get(db, signed.document_ref)
        assert document["schema"] == "onvizit.signed_document.v2"
        assert document["language"] == "en"
        assert document["readback_text"] == summary["readback_text_tr"]
        assert "readback_text_tr" not in document
        assert document["summary"]["document_hash"] == summary["document_hash"]


async def test_red_in_arabic_keeps_turkish_staff_text(ml_app, staff_headers):
    async with client_for(ml_app) as client:
        sid, state = await to_questions_in(client, staff_headers, "ar")
        n = 0
        while state["screen"] == "question" and n < 40:
            n += 1
            q = state["question"]
            value = "yes" if q["kind"] == "yes_no" and q["tier"] == "T0" else safe_value(q)
            state = (await answer(client, sid, q, value, n)).json()
        assert state["screen"] == "red_core"
        red = state["red"]
        assert red["language"] == "ar"
        # Pack revision 13: every RED script opens with "the staff have been told".
        assert red["text"].startswith("تم إبلاغ أحد الموظفين.")
        # Sim review r10 m9: staff read the fired rule's items in Turkish, never the patient's script.
        trigger = red["staff_handoff"]["trigger"]["items"][0]
        assert red["staff_text_tr"].startswith(f"{trigger['label_tr']}: Evet")
        assert not any("\u0600" <= ch <= "\u06ff" for ch in red["staff_text_tr"])


async def test_patient_errors_carry_the_session_language(ml_app, staff_headers):
    async with client_for(ml_app) as client:
        sid, state = await to_questions_in(client, staff_headers, "en")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "not_the_question", "value": "no", "mode": "typed", "client_ts": "x"},
        )
        assert r.status_code in (409, 422)
        err = r.json()["error"]
        assert err["language"] == "en" and err["message"] and err["message"].isascii()


async def test_interpret_offers_candidates_and_never_answers(ml_app, staff_headers):
    async with client_for(ml_app) as client:
        sid, state = await to_questions_in(client, staff_headers, "en")
        n = 0
        red_flags = {
            "severe_bleeding",
            "cp_rest_20min",
            "cp_cold_sweat",
            "cp_breathless",
            "cp_crescendo",
            "syncope",
        }
        while state["question"]["item_id"] not in red_flags:
            n += 1
            assert n < 40 and state["screen"] == "question"
            state = (await answer(client, sid, state["question"], safe_value(state["question"]), n)).json()
        item_id = state["question"]["item_id"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": "yes, I do"}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["needs_confirmation"] is True and body["item_id"] == item_id and body["language"] == "en"
        assert body["source"] in ("llm", "rules")
        assert body["candidates"][0]["code"] == "yes", body
        assert body["candidates"][0]["confirm_explicitly"] is True  # red flags: explicit yes/no
        after = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert after["question"]["item_id"] == item_id and after["screen"] == "question"


def test_unreviewed_translations_are_refused_in_production():
    from onvizit_api.config import Settings

    with pytest.raises(ValueError, match="UNREVIEWED"):
        Settings(
            env="production",
            database_url="postgresql+asyncpg://onvizit:generated@postgres:5432/onvizit",
            allow_unreviewed_translations=True,
            storage_backend="s3",
        )
    with pytest.raises(ValueError, match="unknown language"):
        Settings(booth_languages="tr,fr")


def _gate_registry(complete: bool = True, reviewed: bool = False) -> Any:
    status = SimpleNamespace(complete=complete, reviewed=reviewed, problems=("en/x: stale",))
    return SimpleNamespace(
        language_status=lambda code: status, departments=lambda: ["genel"], pack_hash=lambda code: "0" * 64
    )


def test_startup_gate(tmp_path):
    from onvizit_api.languages import LanguageGateError, check_startup

    def settings(**kw: Any) -> Any:
        base = {"booth_languages": "tr,en", "allow_unreviewed_translations": False, "env": "staging"}
        return SimpleNamespace(packs_dir=str(tmp_path), **{**base, **kw})

    with pytest.raises(LanguageGateError, match="incomplete or stale"):
        check_startup(_gate_registry(complete=False), settings())
    with pytest.raises(LanguageGateError, match="unreviewed draft"):
        check_startup(_gate_registry(), settings())
    warnings = check_startup(_gate_registry(), settings(allow_unreviewed_translations=True))
    assert any("unreviewed draft" in w for w in warnings)
    assert any("not clinically signed" in w for w in warnings)  # staging starts with pending wording
    with pytest.raises(LanguageGateError, match="not clinically signed"):
        check_startup(_gate_registry(reviewed=True), settings(env="production"))
    assert check_startup(_gate_registry(), settings(booth_languages="tr")) == [
        "pack wording not clinically signed: genel=unsigned"
    ]


def test_production_overlay_never_serves_unreviewed_translations():
    root = Path(__file__).resolve().parents[3] / "infra"
    prod = (root / "k8s" / "overlays" / "prod" / "app.env").read_text(encoding="utf-8").splitlines()
    assert "ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS=false" in prod
    assert not [
        line for line in prod if line.startswith("ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS=") and "true" in line
    ]
    compose = (root / "compose" / "prod.yml").read_text(encoding="utf-8")
    assert "ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS: true" not in compose.replace('"', "")
