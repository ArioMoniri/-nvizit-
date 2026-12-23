"""Question management in the admin panel: the tree, structure revisions signed by a clinician, the red-flag
lock, the "siz" check, the protocol checks on a draft, rollback to the previous signed revision, the audit
and the alerts. Accounts are work aliases made up for the tests; no patient data is involved anywhere here.
"""

from __future__ import annotations

import json
from contextlib import aclosing
from typing import Any

import asyncpg
import pytest
from onvizit_protocols.revision import StructureChanges, revision_sha256

from onvizit_api import department_routes
from tests.test_catalogue import (
    BASE,
    DEPT,
    approved_overlay,
    code_of,
    detail,
    first_question,
    pod,  # noqa: F401 - the fixture
    save_draft,
    signed_in,
    text_of,
)
from tests.test_local_auth import _rows

pytestmark = pytest.mark.integration
SMOKING_OFF = {"deactivate_items": ["smoking"]}


def _details(row: Any) -> dict[str, Any]:
    raw = row["details"]
    return json.loads(raw) if isinstance(raw, str) else raw


async def tree(c, department: str = DEPT, **params: str) -> dict[str, Any]:
    r = await c.get(f"{BASE}/departments/{department}/tree", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


def _events(department: str) -> list[dict[str, Any]]:
    events = [
        {"type": "session_started", "department_booked": department, "language": "tr"},
        {"type": "consent_given", "scopes": ["care"], "terms_version": "v1"},
        {"type": "department_set", "code": department},
        {"type": "narrative_submitted", "text_ref": "narr-1", "source": "typed"},
        {"type": "facts_extracted", "facts": [], "yellow_review": []},
    ]
    return [e | {"seq": n, "at": f"2026-12-19T09:00:{5 * n:02d}Z"} for n, e in enumerate(events, start=1)]


def active_items(app, department: str = DEPT) -> list[str]:
    return list(app.state.services.engine.replay(_events(department)).active_items)


# --- P1: the tree ---------------------------------------------------------------------------------------


async def test_the_tree_shows_every_question_red_flags_rules_hashes_and_clip_status(pod):  # noqa: F811
    app, clock = pod
    registry = app.state.services.registry
    pack = registry.pack(DEPT)
    c, _ = await signed_in(app, clock, "denetci-q", "auditor")
    async with aclosing(c):
        view = await tree(c)
        dept = view["department"]
        assert dept["pack_hash"] == dept["signed_pack_hash"] == pack.hash
        assert dept["signed_status"] == "signed" and dept["revision_sha256"] is None
        assert [i["item_id"] for i in view["items"]] == [i for i in pack.item_order if not pack.is_derived(i)]
        items = {i["item_id"]: i for i in view["items"]}
        red = [i for i in items.values() if i["red_flag"]]
        assert red and all(i["lock"] == "red_flag_locked" for i in red)
        assert items["smoking"]["lock"] is None and not items["smoking"]["deactivated"]
        assert items["chief_complaint"]["lock"] == "core_item_locked"
        # The follow-up graph: which rules read a question and which open it.
        assert "t_smoking_detail" in items["smoking"]["reads"]
        triggers = {t["trigger_id"]: t for t in view["triggers"]}
        assert triggers["t_chest_pain"]["lock"] == "red_flag_trigger_locked"
        assert (
            triggers["t_smoking_detail"]["lock"] is None and triggers["t_smoking_detail"]["state"] == "signed"
        )
        assert set(triggers["t_chest_pain"]["opens"]) & {i["item_id"] for i in red}
        # Decision rules and RED scripts, read-only, with the script's words.
        assert view["rules"]["red"] and all(r["locked"] and r["script_text"] for r in view["rules"]["red"])
        assert view["rules"]["non_red"] and "yellow" not in view["rules"]
        assert not any(r["name"].startswith("y_") for r in view["rules"]["non_red"])
        # Every line: signed and active wording with hashes, sign-off and clip status.
        line = items["smoking"]["lines"][0]
        assert line["state"] == "signed" and line["text_sha256"] == line["signed_sha256"]
        assert line["clip"]["state"] in ("current", "missing") and line["approved_sha256"] is None
        assert view["counts"]["outdated_clips"] == 0 and view["counts"]["matches"] == len(items)
        found = await tree(c, q="SİGARA")
        assert items["smoking"]["item_id"] in [i["item_id"] for i in found["items"] if i["match"]]
        assert found["counts"]["matches"] < len(items)
        assert code_of(await c.get(f"{BASE}/departments/yok/tree")) == (404, "unknown_department")


async def test_a_changed_line_is_marked_outdated_and_spoken_live(pod):  # noqa: F811
    app, clock = pod
    item_id = first_question(app)["item_id"]
    key = f"item:{item_id}:text"
    approval = await approved_overlay(app, clock, key)
    c, _ = await signed_in(app, clock, "denetci-r", "auditor")
    async with aclosing(c):
        view = await tree(c)
        line = next(x for i in view["items"] for x in i["lines"] if x["key"] == key)
        assert line["state"] == "overlay" and line["approved_sha256"] == line["text_sha256"]
        assert line["clip"]["state"] == "outdated" and line["clip"]["live_tts"] is True
        assert line["clip"]["clip_sha256"] == approval["clip_sha256"]
        assert view["counts"]["outdated_clips"] == 1
    # The booth gets no clip URL for it: the line goes to live speech.
    booth = app.state.services.catalogue
    assert not booth.clip_offered(approval["clip_sha256"], shipped=True)


# --- P2: wording checks and the sign step ---------------------------------------------------------------


async def test_a_wording_draft_must_say_siz_and_must_not_diagnose(pod):  # noqa: F811
    app, clock = pod
    c, h = await signed_in(app, clock, "yazar-q", "content_author")
    async with aclosing(c):
        key = "item:smoking:text"
        base = text_of(await detail(c, "smoking"), key)["signed_sha256"]
        r = await save_draft(c, h, key, "Sigara içiyor musun?", base)
        assert code_of(r) == (422, "invalid_text") and r.json()["error"]["reason"] == "sen_form"
        r = await save_draft(c, h, key, "Sigara tedavi gerektirir mi?", base)
        assert r.json()["error"]["reason"] == "diagnosis_language"
        assert (
            await save_draft(c, h, key, "Sigara ya da tütün kullanıyor musunuz?", base)
        ).status_code == 200


async def test_a_red_flag_wording_is_signed_only_with_the_warning_read(pod, raw_dsn):  # noqa: F811
    app, clock = pod
    item_id = first_question(app)["item_id"]
    assert app.state.services.registry.pack(DEPT).items[item_id].red_flag
    key = f"item:{item_id}:text"
    author, ah = await signed_in(app, clock, "yazar-s", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-s", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        base = text_of(await detail(author, item_id), key)["signed_sha256"]
        draft = (await save_draft(author, ah, key, "Son zamanlarda hiç bayıldınız mı?", base)).json()
        url = f"{BASE}/drafts/{draft['id']}/approve"
        seen = {"text_sha256": draft["text_sha256"]}
        assert code_of(await approver.post(url, json=seen, headers=ph)) == (409, "red_flag_ack_required")
        r = await approver.post(url, json={**seen, "red_flag_acknowledged": True}, headers=ph)
        assert r.status_code == 200, r.text
    rows = await _rows(raw_dsn, "SELECT details FROM audit_log WHERE action = 'catalogue.approved'")
    assert _details(rows[-1])["red_flag"] is True


async def test_wording_rollback_goes_back_to_the_previous_signed_wording(pod, raw_dsn):  # noqa: F811
    app, clock = pod
    key = "item:smoking:text"
    loc = lambda: app.state.services.registry.localized(DEPT, "tr").clips[key].text  # noqa: E731
    signed = loc()
    first, second = (
        "Sigara ya da tütün kullanıyor musunuz?",
        "Sigara, nargile ya da tütün kullanıyor musunuz?",
    )
    author, ah = await signed_in(app, clock, "yazar-t", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-t", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        for text in (first, second):
            base = text_of(await detail(author, "smoking"), key)["signed_sha256"]
            draft = (await save_draft(author, ah, key, text, base)).json()
            seen = {"text_sha256": draft["text_sha256"]}
            r = await approver.post(f"{BASE}/drafts/{draft['id']}/approve", json=seen, headers=ph)
            assert r.status_code == 200, r.text
        assert loc() == second
        body = {"department": DEPT, "language": "tr", "key": key}
        assert (await approver.post(f"{BASE}/rollback", json=body, headers=ph)).status_code == 200
        assert loc() == first
        assert (await approver.post(f"{BASE}/rollback", json=body, headers=ph)).status_code == 200
        assert loc() == signed
        assert code_of(await approver.post(f"{BASE}/rollback", json=body, headers=ph)) == (409, "no_overlay")
    audit = await _rows(
        raw_dsn, "SELECT details FROM audit_log WHERE action = 'catalogue.rolled_back' ORDER BY id"
    )
    assert [d["restored_text_sha256"] is not None for d in map(_details, audit)] == [True, False]


# --- P2: structure revisions ----------------------------------------------------------------------------


async def test_a_structure_change_is_a_draft_until_a_clinician_signs_exactly_it(pod, raw_dsn):  # noqa: F811
    app, clock = pod
    registry = app.state.services.registry
    signed_hash = registry.pack_hash(DEPT)
    assert "smoking" in active_items(app)
    author, ah = await signed_in(app, clock, "yazar-u", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-u", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        url = f"{BASE}/departments/{DEPT}/structure"
        r = await author.put(f"{url}/draft", json={"changes": SMOKING_OFF}, headers=ah)
        assert r.status_code == 200, r.text
        draft = r.json()["structure"]["draft"]
        expected = revision_sha256(DEPT, signed_hash, StructureChanges(**SMOKING_OFF))
        assert draft["revision_sha256"] == r.json()["revision_sha256"] == expected
        assert draft["problems"] == [] and draft["signable"]
        assert draft["diff"] == [{"change": "item_off", "id": "smoking", "label": "Sigara"}]
        # A draft reaches no patient.
        assert "smoking" in active_items(app) and registry.pack_hash(DEPT) == signed_hash
        sign = {"revision_sha256": expected}
        assert code_of(await author.post(f"{url}/sign", json=sign, headers=ah)) == (403, "forbidden")
        assert code_of(
            await approver.post(f"{url}/sign", json={"revision_sha256": "0" * 64}, headers=ph)
        ) == (
            409,
            "draft_changed",
        )
        r = await approver.post(f"{url}/sign", json=sign, headers=ph)
        assert r.status_code == 200, r.text
        assert r.json()["approved_sha256"] == expected and r.json()["pack_hash"] == registry.pack_hash(DEPT)
        assert registry.pack_hash(DEPT) != signed_hash and registry.signed_pack_hash(DEPT) == signed_hash
        assert "smoking" not in active_items(app)
        view = await tree(approver)
        smoking = next(i for i in view["items"] if i["item_id"] == "smoking")
        assert smoking["deactivated"] and view["department"]["revision_sha256"] == expected

        # A second revision on top, then rollback twice: previous revision, then the signed pack.
        both = {"deactivate_items": ["smoking", "alcohol_use"], "deactivate_triggers": ["t_smoking_detail"]}
        r = await author.put(f"{url}/draft", json={"changes": both}, headers=ah)
        second = r.json()["structure"]["draft"]
        assert {d["change"] for d in second["diff"]} == {"item_off", "followup_off"}
        r = await approver.post(
            f"{url}/sign", json={"revision_sha256": second["revision_sha256"]}, headers=ph
        )
        assert r.status_code == 200, r.text
        assert "alcohol_use" not in active_items(app)
        assert (await approver.post(f"{url}/rollback", headers=ph)).status_code == 200
        assert "alcohol_use" in active_items(app) and "smoking" not in active_items(app)
        assert (await approver.post(f"{url}/rollback", headers=ph)).status_code == 200
        assert registry.pack_hash(DEPT) == signed_hash and "smoking" in active_items(app)
        assert code_of(await approver.post(f"{url}/rollback", headers=ph)) == (409, "no_revision")
        assert code_of(await author.post(f"{url}/rollback", headers=ah)) == (403, "forbidden")

    rows = await _rows(raw_dsn, "SELECT action FROM structure_signoff ORDER BY id")
    assert [r["action"] for r in rows] == ["sign", "sign", "rollback", "rollback"]
    with pytest.raises(asyncpg.PostgresError):
        await _rows(raw_dsn, "UPDATE structure_signoff SET changes = '{}'")
    audit = await _rows(
        raw_dsn, "SELECT action, details FROM audit_log WHERE action LIKE 'question_admin.%' ORDER BY id"
    )
    assert [a["action"] for a in audit] == [
        "question_admin.structure_draft_saved",
        "question_admin.structure_signed",
        "question_admin.structure_draft_saved",
        "question_admin.structure_signed",
        "question_admin.structure_rolled_back",
        "question_admin.structure_rolled_back",
    ]
    signed_row = _details(audit[1])
    assert signed_row["approved_sha256"] == expected and signed_row["signer_role"] == "clinical_approver"
    assert signed_row["deactivate_items"] == 1 and "Sigara" not in json.dumps(signed_row, ensure_ascii=False)


async def test_a_signed_revision_survives_a_restart(db_url, tmp_path, issuer, inference):
    from tests.test_catalogue import make_pod

    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    try:
        author, ah = await signed_in(app, clock, "yazar-v", "content_author")
        approver, ph = await signed_in(app, clock, "onayci-v", "clinical_approver")
        async with aclosing(author), aclosing(approver):
            url = f"{BASE}/departments/{DEPT}/structure"
            sha = (await author.put(f"{url}/draft", json={"changes": SMOKING_OFF}, headers=ah)).json()
            assert (await approver.post(f"{url}/sign", json=sha, headers=ph)).status_code == 200
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    try:
        assert "smoking" in active_items(app)  # a new process: the signed packs only
        await app.state.services.catalogue.refresh()  # what the service does when it starts
        assert "smoking" not in active_items(app)
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()


async def test_red_flags_red_rules_and_their_follow_ups_cannot_be_switched_off(pod):  # noqa: F811
    app, clock = pod
    pack = app.state.services.registry.pack(DEPT)
    red = next(i for i in pack.item_order if pack.items[i].red_flag)
    author, ah = await signed_in(app, clock, "yazar-w", "content_author")
    async with aclosing(author):
        url = f"{BASE}/departments/{DEPT}/structure/draft"
        for changes, reason in (
            ({"deactivate_items": [red]}, "red_flag_locked"),
            ({"deactivate_items": ["chief_complaint"]}, "core_item_locked"),
            ({"deactivate_triggers": ["t_chest_pain"]}, "red_flag_trigger_locked"),
            ({"trigger_edits": {"t_chest_pain": {"activate_items": []}}}, "red_flag_trigger_locked"),
        ):
            r = await author.put(url, json={"changes": changes}, headers=ah)
            assert code_of(r) == (422, "locked") and r.json()["error"]["reason"] == reason, changes
        r = await author.put(url, json={"changes": {"deactivate_items": ["x" * 80]}}, headers=ah)
        assert code_of(r) == (422, "invalid_changes")
        r = await author.put(url, json={"changes": {"rename": ["smoking"]}}, headers=ah)
        assert code_of(r) == (422, "invalid_changes")


async def test_a_draft_that_fails_p10_can_never_be_signed(pod):  # noqa: F811
    """In dahiliye a told cough opens the coughing-blood red flag (revision 30): switching the cough question
    off would hide it. The draft is kept with its failing check; signing it is refused."""
    app, clock = pod
    author, ah = await signed_in(app, clock, "yazar-x", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-x", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        url = f"{BASE}/departments/dahiliye/structure"
        r = await author.put(
            f"{url}/draft", json={"changes": {"deactivate_items": ["cough_present"]}}, headers=ah
        )
        draft = r.json()["structure"]["draft"]
        assert "red_flag_unreachable:coughing_blood" in draft["problems"] and not draft["signable"]
        r = await approver.post(f"{url}/sign", json={"revision_sha256": draft["revision_sha256"]}, headers=ph)
        assert code_of(r) == (422, "checks_failed")
        assert "red_flag_unreachable:coughing_blood" in r.json()["error"]["problems"]
        assert "cough_present" in app.state.services.registry.pack("dahiliye").items
        assert not app.state.services.registry.pack("dahiliye").items["cough_present"].doctor_completes
        alerts = (await approver.get(f"{BASE}/alerts")).json()
        assert alerts["counts"]["check_failures"] == 1
        assert alerts["check_failures"][0]["department"] == "dahiliye"
        assert (await author.delete(f"{url}/draft", headers=ah)).status_code == 204
        assert (await approver.get(f"{BASE}/alerts")).json()["counts"]["check_failures"] == 0


# --- P4: alerts -----------------------------------------------------------------------------------------


async def test_alerts_track_drafts_signed_changes_outdated_clips_switched_off_and_unrouted(pod):  # noqa: F811
    app, clock = pod
    key = f"item:{first_question(app)['item_id']}:text"
    await approved_overlay(app, clock, key)
    author, ah = await signed_in(app, clock, "yazar-y", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-y", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        url = f"{BASE}/departments/{DEPT}/structure"
        sha = (await author.put(f"{url}/draft", json={"changes": SMOKING_OFF}, headers=ah)).json()
        assert (await approver.post(f"{url}/sign", json=sha, headers=ph)).status_code == 200
        base = text_of(await detail(author, "alcohol_use"), "item:alcohol_use:text")["signed_sha256"]
        alcohol = "Alkollü içki kullanıyor musunuz?"
        draft = await save_draft(author, ah, "item:alcohol_use:text", alcohol, base)
        assert draft.status_code == 200, draft.text
        async with app.state.services.sessionmaker() as db, db.begin():
            await department_routes.record_miss(db, "9999", "Yeni Poliklinik")
        alerts = (await author.get(f"{BASE}/alerts")).json()
    counts = alerts["counts"]
    assert counts == {
        "drafts": 1,
        "signed_since_kit": 2,
        "outdated_clips": 1,
        "deactivated": 1,
        "check_failures": 0,
        "unrouted": 1,
    }
    assert alerts["total"] == 6 and alerts["last_kit"] is None
    assert alerts["drafts"][0]["key"] == "item:alcohol_use:text"
    assert alerts["outdated_clips"][0]["key"] == key
    assert alerts["deactivated"] == [{"kind": "item", "department": DEPT, "id": "smoking", "label": "Sigara"}]
    assert {s["kind"] for s in alerts["signed_since_kit"]} == {"wording", "structure"}
    assert alerts["unrouted"][0]["name"] == "Yeni Poliklinik"


def test_a_revised_and_overlaid_department_still_masks_contacts_in_the_previsit_output():
    """Privacy: a department running on a signed panel revision, with a medicine question reworded in the
    panel, writes its pre-visit output through the same masking: no identity or phone number is kept."""
    from onvizit_protocols import PackRegistry
    from onvizit_protocols.overlay import Overlay, text_sha256
    from onvizit_protocols.revision import SignedRevision

    from tests import test_previsit_output as po

    registry = PackRegistry.load(po.ROOT / "content" / "packs")
    changes = StructureChanges(deactivate_items=["alcohol_use"])
    base = registry.signed_pack_hash(DEPT)
    registry.set_revisions([SignedRevision(DEPT, base, changes, revision_sha256(DEPT, base, changes))])
    key = "item:medicine_list:text"
    signed = registry.signed_localized(DEPT, "tr").clips[key].text
    registry.set_overlays(
        [Overlay(DEPT, "tr", key, text_sha256(signed), "Kullandığınız ilaçları yazar mısınız?")]
    )
    assert registry.revision(DEPT) is not None
    said = "kumadin 5 mg, kimliğim 10000000146, tel 0532 000 00 00"
    out, _ = po.made(pack=registry.pack(DEPT), answers={"medicine_list": said})
    assert all("10000000146" not in text and "0532" not in text for text in po.shown(out))
    assert "kumadin 5 mg, kimliğim [KİMLİK], tel [KİMLİK]" in out.content["frmnewcomplaint"]["9900_TC"]
