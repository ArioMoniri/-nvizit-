"""RB-45 (owner decision 72): the question catalogue of the admin panel.

Signed wording is read, never written. A wording changed in the panel is a draft that no patient sees;
only an approval by the clinical-approver role makes it active, recorded write-once; a rollback is one
action. Accounts are work aliases made up for the tests; no patient data is involved anywhere here.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from contextlib import aclosing
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest
from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.overlay import text_sha256

from onvizit_api import catalogue as cat
from onvizit_api.app import create_app
from tests.conftest import client_for, make_settings
from tests.stubs import network
from tests.test_local_auth import NEW_PASSWORD, ORIGIN, Clock, _code, _login, _onprem_app, _provision, _rows

pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
DEPT = "kardiyoloji"
BASE = "/admin/v1/catalogue"
NEW_TEXT = "Bugün sizi buraya getiren şikâyeti kendi sözlerinizle anlatır mısınız?"
T0 = dt.datetime(2026, 12, 19, 9, 0, tzinfo=dt.UTC)
TABLES = {"question_overlay_draft", "question_overlay_signoff", "media_quote", "media_job", "media_asset"}


def make_pod(db_url, tmp_path, issuer, inference, **overrides: Any):
    # The cloud media flow (quotes, caps, paid jobs) is tested on a pod that allows paid media on purpose;
    # the default pod refuses it (test_catalogue_media: test_the_pod_refuses_paid_media_by_default).
    overrides.setdefault("paid_media", True)
    registry = PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(
            db_url,
            tmp_path,
            deployment="onprem",
            keycloak_admin_client_id="",
            packs_dir=str(PACKS),
            decision_model=False,
            **overrides,
        ),
        engine=SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    clock = Clock()
    app.state.services.local_auth.clock = clock
    app.state.services.local_auth.throttle.clock = clock
    return app, clock, net


@pytest.fixture
async def pod(db_url, tmp_path, issuer, inference):
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    yield app, clock
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def signed_in(app, clock, username: str, *roles: str) -> tuple[httpx.AsyncClient, dict[str, str]]:
    """An enrolled account with ``roles``, signed in: its client and the headers of a changing request."""
    one_time = await _provision(app, username, roles)
    c = client_for(app)
    r = await _login(c, username, one_time)
    h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
    secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
    done = await c.post(
        "/admin/v1/auth/first-login/complete",
        json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
        headers=h,
    )
    assert done.status_code == 200, done.text
    return c, {"Origin": ORIGIN, "X-CSRF": done.json()["csrf_token"]}


def code_of(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


def first_question(app) -> dict[str, Any]:
    """The first question a patient of the department is asked, through the engine."""
    events = [
        {"type": "session_started", "department_booked": DEPT, "language": "tr"},
        {"type": "consent_given", "scopes": ["care"], "terms_version": "v1"},
        {"type": "department_set", "code": DEPT},
        {"type": "narrative_submitted", "text_ref": "narr-1", "source": "typed"},
        {"type": "facts_extracted", "facts": [], "yellow_review": []},
    ]
    for seq, event in enumerate(events, start=1):
        event |= {"seq": seq, "at": (T0 + dt.timedelta(seconds=5 * seq)).isoformat().replace("+00:00", "Z")}
    question = app.state.services.engine.replay(events).question
    assert question is not None
    return question


async def detail(c: httpx.AsyncClient, item_id: str, language: str = "tr") -> dict[str, Any]:
    r = await c.get(f"{BASE}/departments/{DEPT}/questions/{item_id}", params={"language": language})
    assert r.status_code == 200, r.text
    return r.json()


def text_of(view: dict[str, Any], key: str) -> dict[str, Any]:
    return next(t for t in view["texts"] if t["key"] == key)


async def save_draft(c, h, key: str, text: str, base: str, language: str = "tr") -> httpx.Response:
    body = {"department": DEPT, "language": language, "key": key, "text": text, "base_sha256": base}
    return await c.put(f"{BASE}/drafts", json=body, headers=h)


async def approved_overlay(app, clock, key: str, text: str = NEW_TEXT) -> dict[str, Any]:
    """Draft by an author, approval by a clinical approver. Returns the approval answer."""
    item_id = key.split(":")[1]
    author, ah = await signed_in(app, clock, "yazar-a", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-a", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        base = text_of(await detail(author, item_id), key)["signed_sha256"]
        saved = await save_draft(author, ah, key, text, base)
        assert saved.status_code == 200, saved.text
        r = await approver.post(
            f"{BASE}/drafts/{saved.json()['id']}/approve",
            # The first question of the department is a red flag: its wording is signed with the warning read.
            json={"text_sha256": saved.json()["text_sha256"], "red_flag_acknowledged": True},
            headers=ph,
        )
        assert r.status_code == 200, r.text
        return r.json()


# --- where the catalogue exists ---------------------------------------------------------------------------


async def test_the_cloud_profile_has_no_catalogue_routes(app):
    async with client_for(app) as c:
        assert (await c.get(f"{BASE}/departments")).status_code == 404
        assert (await c.put(f"{BASE}/drafts", json={})).status_code == 404
    assert app.state.services.catalogue is None and app.state.services.media is None


async def test_without_a_real_pack_registry_the_catalogue_answers_unavailable(app_factory):
    app, clock = _onprem_app(app_factory)
    c, _ = await signed_in(app, clock, "operator-a", "platform_operator")
    async with aclosing(c):
        assert code_of(await c.get(f"{BASE}/departments")) == (503, "catalogue_unavailable")


async def test_migration_adds_the_five_tables_and_the_signoff_table_is_write_once(pod, raw_dsn):
    found = await _rows(raw_dsn, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    assert TABLES <= {r["tablename"] for r in found}
    app, clock = pod
    await approved_overlay(app, clock, f"item:{first_question(app)['item_id']}:text")
    for statement in (
        "UPDATE question_overlay_signoff SET text = 'x'",
        "DELETE FROM question_overlay_signoff",
        "TRUNCATE question_overlay_signoff",
    ):
        with pytest.raises(asyncpg.PostgresError):
            await _rows(raw_dsn, statement)


# --- reading ----------------------------------------------------------------------------------------------


async def test_reading_needs_a_session_and_lists_departments_and_questions(pod):
    app, clock = pod
    async with client_for(app) as anonymous:
        assert (await anonymous.get(f"{BASE}/departments")).status_code == 401
    c, _ = await signed_in(app, clock, "denetci-a", "auditor")
    async with aclosing(c):
        r = await c.get(f"{BASE}/departments")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        body = r.json()
        codes = {d["code"] for d in body["departments"]}
        assert {DEPT, "genel"} <= codes and "tr" in body["languages"]
        kardiyo = next(d for d in body["departments"] if d["code"] == DEPT)
        assert kardiyo["questions"] > 10 and kardiyo["drafts_pending"] == 0 and kardiyo["overlays"] == 0
        table = (await c.get(f"{BASE}/departments/{DEPT}/questions")).json()
        pack = app.state.services.registry.pack(DEPT)
        asked = [i for i in pack.item_order if not pack.is_derived(i)]
        assert [row["item_id"] for row in table["items"]] == asked
        assert table["department"]["pack_hash"] == pack.hash
        row = table["items"][0]
        # The active wording: the signed text, or the signed RB-22 open prompt for the opening question.
        active = app.state.services.registry.localized(DEPT, "tr").clips[f"item:{row['item_id']}:text"].text
        # A wording other than the pack's counts as an overlay of the row (the open prompt included).
        assert row["text"] == active and row["overlays"] == int(active != pack.items[row["item_id"]].text_tr)
        assert active in (
            pack.items[row["item_id"]].text_tr,
            app.state.services.registry.open_prompts.prompts.get(DEPT),
        )
        assert row["video"] == "plate" and row["voice"] in {"ready", "missing"}
        assert code_of(await c.get(f"{BASE}/departments/yok/questions")) == (404, "unknown_department")
        assert code_of(await c.get(f"{BASE}/departments/{DEPT}/questions?language=xx")) == (
            422,
            "language_unavailable",
        )


async def test_search_and_filters(pod):
    app, clock = pod
    key = f"item:{first_question(app)['item_id']}:text"
    await approved_overlay(app, clock, key)
    c, h = await signed_in(app, clock, "yazar-b", "content_author")
    async with aclosing(c):
        url = f"{BASE}/departments/{DEPT}/questions"
        everything = (await c.get(url)).json()["items"]
        found = (await c.get(url, params={"q": "kendi sözlerinizle ANLATIR"})).json()["items"]
        assert [r["item_id"] for r in found] == [key.split(":")[1]]
        assert (await c.get(url, params={"q": "böyle bir metin hiç yok"})).json()["items"] == []
        by_id = (await c.get(url, params={"q": everything[3]["item_id"]})).json()["items"]
        assert everything[3]["item_id"] in [r["item_id"] for r in by_id]
        assert (await c.get(url, params={"only": "drafts_pending"})).json()["items"] == []
        other = everything[5]["item_id"]
        base = text_of(await detail(c, other), f"item:{other}:text")["signed_sha256"]
        assert (
            await save_draft(c, h, f"item:{other}:text", "Bunu biraz anlatır mısınız?", base)
        ).status_code == 200
        pending_view = (await c.get(url, params={"only": "drafts_pending"})).json()
        pending = pending_view["items"]
        assert [r["item_id"] for r in pending] == [other] and pending[0]["drafts_pending"] == 1
        no_video = (await c.get(url, params={"only": "no_video"})).json()["items"]
        assert len(no_video) == len(everything)
        # The counts of every filter, among the searched rows and before the filter (the panel's segments).
        stale = sum(bool(r["stale_media"]) for r in everything)
        no_voice = [r for r in everything if r["voice"] == "missing"]
        red = [r for r in everything if r["red_flag"]]
        assert pending_view["counts"] == {
            "all": len(everything),
            "stale_media": stale,
            "drafts_pending": 1,
            "no_video": len(no_video),
            "no_voice": len(no_voice),
            "red_flag": len(red),
        }
        # On-site spec C3: "sesi eksik" and "kırmızı bayraklı" are filters of their own.
        assert [r["item_id"] for r in (await c.get(url, params={"only": "red_flag"})).json()["items"]] == [
            r["item_id"] for r in red
        ]
        assert red and all(r["red_flag"] for r in red)
        assert [r["item_id"] for r in (await c.get(url, params={"only": "no_voice"})).json()["items"]] == [
            r["item_id"] for r in no_voice
        ]
        searched = (await c.get(url, params={"q": "kendi sözlerinizle ANLATIR", "only": "no_video"})).json()
        assert searched["counts"]["all"] == 1 and searched["counts"]["drafts_pending"] == 0
        assert (await c.get(url, params={"only": "bilinmeyen"})).status_code == 422


async def test_item_detail_shows_structure_texts_and_signed_followups(pod):
    app, clock = pod
    c, _ = await signed_in(app, clock, "denetci-b", "auditor")
    pack = app.state.services.registry.pack(DEPT)
    async with aclosing(c):
        rows = (await c.get(f"{BASE}/departments/{DEPT}/questions")).json()["items"]
        with_followups = next(r for r in rows if r["followups"] and pack.items[r["item_id"]].options)
        view = await detail(c, with_followups["item_id"])
        item = pack.items[with_followups["item_id"]]
        assert view["item"]["options"] == [o.code for o in item.options]
        assert view["item"]["red_flag"] == item.red_flag and view["item"]["tier"] == item.tier
        fields = {(t["field"], t["part"]) for t in view["texts"]}
        assert ("text", "") in fields and {("option", o.code) for o in item.options} <= fields
        main = text_of(view, f"item:{item.id}:text")
        assert main["signed_text"] == main["text"] == item.text_tr and main["state"] == "signed"
        assert main["draft"] is None and main["signoff"] is None
        assert main["video"]["state"] == "plate" and main["video"]["plate"].startswith("speaking.")
        option = next(t for t in view["texts"] if t["field"] == "option")
        assert option["video"]["eligible"] is False  # an option label never gets a video
        signed = view["followups"]["signed"]
        assert signed and all(f["trigger_id"] and f["when"] for f in signed)
        triggers = {t.id: t for t in pack.triggers}
        for followup in signed:
            assert json.dumps(followup["when"]).count(item.id) >= 1
            assert followup["modules"] == list(triggers[followup["trigger_id"]].activate_modules)
            assert all(i["text"] == pack.items[i["item_id"]].text_tr for i in followup["items"])
        assert view["followups"]["live"] == {
            "enabled": False,
            "allowed": True,
            "recent": [],
            "records_available": False,
        }
        assert code_of(await c.get(f"{BASE}/departments/{DEPT}/questions/boyle_bir_soru_yok")) == (
            404,
            "unknown_item",
        )


# --- drafts -----------------------------------------------------------------------------------------------


async def test_a_draft_needs_its_role_the_panel_origin_and_a_valid_text(pod):
    app, clock = pod
    item_id = first_question(app)["item_id"]
    key = f"item:{item_id}:text"
    auditor, xh = await signed_in(app, clock, "denetci-c", "auditor")
    approver, ph = await signed_in(app, clock, "onayci-c", "clinical_approver")
    author, ah = await signed_in(app, clock, "yazar-c", "content_author")
    async with aclosing(auditor), aclosing(approver), aclosing(author):
        base = text_of(await detail(author, item_id), key)["signed_sha256"]
        assert code_of(await save_draft(auditor, xh, key, NEW_TEXT, base)) == (403, "forbidden")
        assert code_of(await save_draft(approver, ph, key, NEW_TEXT, base)) == (403, "forbidden")
        assert code_of(await save_draft(author, {"Origin": ORIGIN}, key, NEW_TEXT, base)) == (
            403,
            "csrf_failed",
        )
        assert code_of(await save_draft(author, {"X-CSRF": ah["X-CSRF"]}, key, NEW_TEXT, base)) == (
            403,
            "origin_mismatch",
        )
        for bad, reason in (
            ("Ağrınız var mı? Ateşiniz var mı?", "several_questions"),
            ("<b>Ağrınız</b> var mı?", "bad_characters"),
            ("   ", "empty"),
        ):
            r = await save_draft(author, ah, key, bad, base)
            assert code_of(r) == (422, "invalid_text") and r.json()["error"]["reason"] == reason
        signed_text = text_of(await detail(author, item_id), key)["signed_text"]
        assert code_of(await save_draft(author, ah, key, signed_text, base)) == (422, "no_change")
        assert code_of(await save_draft(author, ah, key, NEW_TEXT, "0" * 64)) == (409, "signed_text_changed")
        assert code_of(await save_draft(author, ah, "red:any", NEW_TEXT, base)) == (404, "unknown_text")
        assert code_of(await save_draft(author, ah, f"item:{item_id}:label", NEW_TEXT, base)) == (
            404,
            "unknown_text",
        )


async def test_a_draft_is_stored_updated_discarded_and_never_reaches_a_patient(pod, raw_dsn):
    app, clock = pod
    before = first_question(app)
    item_id = before["item_id"]
    key = f"item:{item_id}:text"
    author, ah = await signed_in(app, clock, "yazar-d", "content_author")
    async with aclosing(author):
        base = text_of(await detail(author, item_id), key)["signed_sha256"]
        first = await save_draft(author, ah, key, "İlk taslak metni nedir?", base)
        second = await save_draft(author, ah, key, NEW_TEXT, base)
        assert first.status_code == second.status_code == 200
        assert first.json()["id"] == second.json()["id"]  # one draft per wording
        rows = await _rows(raw_dsn, "SELECT * FROM question_overlay_draft")
        assert len(rows) == 1 and rows[0]["text"] == NEW_TEXT
        assert rows[0]["text_sha256"] == text_sha256(NEW_TEXT) == second.json()["text_sha256"]
        assert rows[0]["signed_text_sha256"] == base and rows[0]["author_role"] == "content_author"
        view = text_of(await detail(author, item_id), key)
        assert view["draft"]["text"] == NEW_TEXT and view["draft"]["stale"] is False
        assert view["text"] == view["signed_text"] and view["state"] == "signed"
        # Nothing a patient is shown or told changes, also after the service reloads its overlays.
        await app.state.services.catalogue.refresh()
        assert first_question(app) == before
        assert app.state.services.registry.overlays == ()
        gone = await author.delete(f"{BASE}/drafts/{second.json()['id']}", headers=ah)
        assert gone.status_code == 204
        assert await _rows(raw_dsn, "SELECT 1 FROM question_overlay_draft") == []
        assert code_of(await author.delete(f"{BASE}/drafts/{second.json()['id']}", headers=ah)) == (
            404,
            "unknown_draft",
        )
    actions = await _rows(
        raw_dsn, "SELECT action, details FROM audit_log WHERE action LIKE 'catalogue.%' ORDER BY id"
    )
    assert [a["action"] for a in actions] == [
        "catalogue.draft_saved",
        "catalogue.draft_saved",
        "catalogue.draft_discarded",
    ]
    assert NEW_TEXT not in json.dumps([a["details"] for a in actions], ensure_ascii=False)


# --- approval and rollback --------------------------------------------------------------------------------


async def test_only_the_clinical_approver_approves_and_only_the_text_they_read(pod, raw_dsn):
    app, clock = pod
    before = first_question(app)
    item_id = before["item_id"]
    key = f"item:{item_id}:text"
    pack_hash = app.state.services.registry.pack_hash(DEPT)
    author, ah = await signed_in(app, clock, "yazar-e", "content_author")
    operator, oh = await signed_in(app, clock, "operator-e", "platform_operator")
    approver, ph = await signed_in(app, clock, "onayci-e", "clinical_approver")
    async with aclosing(author), aclosing(operator), aclosing(approver):
        base = text_of(await detail(author, item_id), key)["signed_sha256"]
        draft = (await save_draft(author, ah, key, NEW_TEXT, base)).json()
        url = f"{BASE}/drafts/{draft['id']}/approve"
        seen = {"text_sha256": draft["text_sha256"], "red_flag_acknowledged": True}
        assert code_of(await author.post(url, json=seen, headers=ah)) == (403, "forbidden")
        assert code_of(await operator.post(url, json=seen, headers=oh)) == (403, "forbidden")
        assert code_of(await approver.post(url, json={"text_sha256": "0" * 64}, headers=ph)) == (
            409,
            "draft_changed",
        )
        assert first_question(app) == before  # still the signed wording
        r = await approver.post(url, json=seen, headers=ph)
        assert r.status_code == 200, r.text
        after = first_question(app)
        assert after["item_id"] == item_id and after["text_tr"] == NEW_TEXT
        assert after["clip_sha256"] == clip_sha256(normalise_clip_text(NEW_TEXT)) == r.json()["clip_sha256"]
        ignore = ("text_tr", "clip_sha256")
        assert {k: v for k, v in after.items() if k not in ignore} == {
            k: v for k, v in before.items() if k not in ignore
        }
        assert app.state.services.registry.pack_hash(DEPT) == pack_hash  # the signed pack is untouched
        view = text_of(await detail(author, item_id), key)
        assert view["state"] == "overlay" and view["text"] == NEW_TEXT and view["draft"] is None
        assert view["signed_sha256"] == base and view["signoff"]["action"] == "approve"
        assert view["signoff"]["approver_role"] == "clinical_approver"
        assert view["signoff"]["author_role"] == "content_author"
    rows = await _rows(raw_dsn, "SELECT * FROM question_overlay_signoff")
    assert len(rows) == 1
    row = rows[0]
    assert (row["action"], row["text"], row["text_sha256"]) == ("approve", NEW_TEXT, text_sha256(NEW_TEXT))
    assert row["signed_text_sha256"] == base and row["decided_at"] is not None
    assert (row["approver_role"], row["author_role"]) == ("clinical_approver", "content_author")
    assert await _rows(raw_dsn, "SELECT 1 FROM question_overlay_draft") == []
    audit = await _rows(raw_dsn, "SELECT details FROM audit_log WHERE action = 'catalogue.approved'")
    details = json.loads(audit[0]["details"]) if isinstance(audit[0]["details"], str) else audit[0]["details"]
    assert details["text_sha256"] == text_sha256(NEW_TEXT) and details["signed_text_sha256"] == base
    assert details["approver_role"] == "clinical_approver" and "text" not in details
    assert NEW_TEXT not in json.dumps(details, ensure_ascii=False)


async def test_an_approved_overlay_survives_a_restart_and_rollback_is_one_action(
    db_url, tmp_path, issuer, inference, raw_dsn
):
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    before = first_question(app)
    key = f"item:{before['item_id']}:text"
    await approved_overlay(app, clock, key)
    assert first_question(app)["text_tr"] == NEW_TEXT
    await app.state.services.db_engine.dispose()
    await net.aclose()

    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)  # a new process: signed packs only
    try:
        assert first_question(app) == before
        await app.state.services.catalogue.refresh()  # what the service does when it starts
        assert first_question(app)["text_tr"] == NEW_TEXT
        approver, ph = await signed_in(app, clock, "onayci-f", "clinical_approver")
        author, ah = await signed_in(app, clock, "yazar-f", "content_author")
        async with aclosing(approver), aclosing(author):
            body = {"department": DEPT, "language": "tr", "key": key}
            assert code_of(await author.post(f"{BASE}/rollback", json=body, headers=ah)) == (403, "forbidden")
            r = await approver.post(f"{BASE}/rollback", json=body, headers=ph)
            assert r.status_code == 200, r.text
            assert first_question(app) == before
            view = text_of(await detail(approver, before["item_id"]), key)
            assert view["state"] == "signed" and view["signoff"]["action"] == "rollback"
            assert code_of(await approver.post(f"{BASE}/rollback", json=body, headers=ph)) == (
                409,
                "no_overlay",
            )
        rows = await _rows(raw_dsn, "SELECT action, text FROM question_overlay_signoff ORDER BY id")
        assert [(r["action"], r["text"]) for r in rows] == [("approve", NEW_TEXT), ("rollback", None)]
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()


async def test_with_two_person_approval_the_author_cannot_approve_their_own_draft(
    db_url, tmp_path, issuer, inference
):
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference, two_person_approval=True)
    try:
        item_id = first_question(app)["item_id"]
        key = f"item:{item_id}:text"
        both, h = await signed_in(app, clock, "hekim-a", "content_author", "clinical_approver")
        other, oh = await signed_in(app, clock, "hekim-b", "clinical_approver")
        async with aclosing(both), aclosing(other):
            base = text_of(await detail(both, item_id), key)["signed_sha256"]
            draft = (await save_draft(both, h, key, NEW_TEXT, base)).json()
            url = f"{BASE}/drafts/{draft['id']}/approve"
            seen = {"text_sha256": draft["text_sha256"], "red_flag_acknowledged": True}
            assert code_of(await both.post(url, json=seen, headers=h)) == (403, "second_person_required")
            assert (await other.post(url, json=seen, headers=oh)).status_code == 200
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()


async def test_a_translation_is_edited_in_its_own_language(pod):
    app, clock = pod
    item_id = first_question(app)["item_id"]
    key = f"item:{item_id}:text"
    author, ah = await signed_in(app, clock, "yazar-g", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-g", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        english = text_of(await detail(author, item_id, "en"), key)
        draft = await save_draft(
            author, ah, key, "What brings you here today?", english["signed_sha256"], "en"
        )
        assert draft.status_code == 200, draft.text
        r = await approver.post(
            f"{BASE}/drafts/{draft.json()['id']}/approve",
            json={"text_sha256": draft.json()["text_sha256"], "red_flag_acknowledged": True},
            headers=ph,
        )
        assert r.json()["clip_sha256"] == clip_sha256("What brings you here today?", "en")
        assert text_of(await detail(author, item_id, "en"), key)["text"] == "What brings you here today?"
        assert text_of(await detail(author, item_id, "tr"), key)["state"] == "signed"


async def test_an_overlay_clip_is_offered_to_the_booth_only_once_rendered():
    wording = cat.Catalogue(object(), None, "")  # type: ignore[arg-type]
    wording.overlay_clips = frozenset({"a" * 64})
    assert wording.clip_offered("b" * 64, shipped=True) is True  # a signed text with a shipped clip
    assert wording.clip_offered("b" * 64, shipped=False) is False
    assert wording.clip_offered("a" * 64, shipped=True) is False  # new wording: live speech until rendered
    wording.rendered = frozenset({"a" * 64})
    assert wording.clip_offered("a" * 64, shipped=False) is True


async def test_the_service_loads_approved_overlays_when_it_starts(db_url, tmp_path, issuer, inference):
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    before = first_question(app)
    await approved_overlay(app, clock, f"item:{before['item_id']}:text")
    await app.state.services.db_engine.dispose()
    await net.aclose()
    app, _, net = make_pod(db_url, tmp_path, issuer, inference)
    try:
        assert first_question(app) == before
        async with app.router.lifespan_context(app):
            assert first_question(app)["text_tr"] == NEW_TEXT
    finally:
        await net.aclose()


async def test_another_process_picks_an_approval_up_on_its_timer(db_url, tmp_path, issuer, inference):
    first, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    second, _, net2 = make_pod(db_url, tmp_path, issuer, inference)  # its own registry, the same database
    try:
        before = first_question(second)
        await approved_overlay(first, clock, f"item:{before['item_id']}:text")
        assert first_question(first)["text_tr"] == NEW_TEXT and first_question(second) == before
        ticks: list[float] = []

        async def two_ticks(seconds: float) -> None:
            ticks.append(seconds)
            if len(ticks) > 2:
                raise asyncio.CancelledError

        with pytest.raises(asyncio.CancelledError):
            await second.state.services.catalogue.keep_fresh(15.0, two_ticks)
        assert ticks == [15.0, 15.0, 15.0]
        assert first_question(second)["text_tr"] == NEW_TEXT
    finally:
        for app, client in ((first, net), (second, net2)):
            await app.state.services.db_engine.dispose()
            await client.aclose()


# --- live follow-ups --------------------------------------------------------------------------------------


async def test_the_live_followup_switch_is_a_setting_with_history(pod, raw_dsn):
    app, clock = pod
    item_id = first_question(app)["item_id"]
    author, ah = await signed_in(app, clock, "yazar-h", "content_author")
    operator, oh = await signed_in(app, clock, "operator-h", "platform_operator")
    async with aclosing(author), aclosing(operator):
        body = {"department": DEPT, "item_id": item_id, "allowed": False}
        assert code_of(await author.put(f"{BASE}/followups", json=body, headers=ah)) == (403, "forbidden")
        assert (await operator.put(f"{BASE}/followups", json=body, headers=oh)).status_code == 200
        assert (await detail(operator, item_id))["followups"]["live"]["allowed"] is False
        row = next(
            r
            for r in (await operator.get(f"{BASE}/departments/{DEPT}/questions")).json()["items"]
            if r["item_id"] == item_id
        )
        assert row["live_followups"] is False
        values = (await operator.get("/admin/v1/settings")).json()["values"]
        assert values["followup.blocked_items"] == [f"{DEPT}/{item_id}"]
        assert (
            await operator.put(f"{BASE}/followups", json=body | {"allowed": True}, headers=oh)
        ).status_code == 200
        assert (await operator.get("/admin/v1/settings")).json()["values"]["followup.blocked_items"] == []
        unknown = body | {"item_id": "boyle_bir_soru_yok"}
        assert code_of(await operator.put(f"{BASE}/followups", json=unknown, headers=oh)) == (
            404,
            "unknown_item",
        )
    history = await _rows(raw_dsn, "SELECT key FROM runtime_settings_history ORDER BY version")
    assert [h["key"] for h in history] == ["followup.blocked_items"] * 2
