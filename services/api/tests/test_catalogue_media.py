"""RB-45: regenerating the voice clip and the video of a catalogue wording.

Providers are behind one backend with closed results; here a fake stands in for the speech service. No
provider is called without a quote and the admin's confirm token, a paid provider is held to a daily
cap, every regeneration is one audit row without wording, and a job renders only wording that is still
the active text. Accounts are work aliases made up for the tests; no patient data is involved.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from contextlib import aclosing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator, FormatChecker
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.expression import EXPRESSIONS

from onvizit_api import media
from onvizit_api.inference import InferenceClient
from onvizit_api.media import ProviderStatus, Rendered, Selection, select_provider
from onvizit_api.models import MediaJob
from tests.test_catalogue import (
    BASE,
    DEPT,
    NEW_TEXT,
    approved_overlay,
    code_of,
    detail,
    first_question,
    make_pod,
    signed_in,
    text_of,
)
from tests.test_local_auth import _rows

pytestmark = pytest.mark.integration
SCHEMAS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "schemas"
CLOUD_VOICE = ProviderStatus(voice_cloud=True, voice_on_prem=True)
ON_PREM_ONLY = ProviderStatus(voice_on_prem=True, video_on_prem=True)


@dataclass
class FakeBackend:
    status: ProviderStatus = CLOUD_VOICE
    #: clip text → the closed reason its render fails with.
    fail: dict[str, str] = field(default_factory=dict)
    calls: list[tuple[str, str, str, str]] = field(default_factory=list)
    files: dict[tuple[str, str], tuple[bytes, str]] = field(default_factory=dict)
    expressions: list[str] = field(default_factory=list)
    #: What the providers say is left (owner decision 106); None: not exposed.
    balance: dict[str, Any] = field(default_factory=lambda: {"voice_characters": None, "video_credits": None})
    qualities: list[str | None] = field(default_factory=list)
    #: Which take of a voice the next render is (a new take: new audio), and each text's current audio.
    take: int = 1
    audio: dict[str, str] = field(default_factory=dict)

    async def providers(self) -> ProviderStatus:
        return self.status

    async def balances(self) -> dict[str, Any]:
        return dict(self.balance)

    async def render(
        self,
        kind: str,
        provider: str,
        *,
        text: str,
        language: str,
        expression: str,
        quality: str | None = None,
    ) -> Rendered:
        self.calls.append((kind, provider, text, language))
        self.expressions.append(expression)
        self.qualities.append(quality)
        if text in self.fail:
            return Rendered.failed(self.fail[text])
        # Owner decision 110: the quality reached, the master and the audio hash, as the service answers.
        audio = f"{self.take:064x}" if kind == "voice" else self.audio.get(text, "a" * 64)
        if kind == "voice":
            self.audio[text] = audio
        master = {"object_key": f"masters/{kind}.wav", "sha256": "b" * 64, "format": quality, "bytes": 9}
        return Rendered(True, None, "0123456789abcdef", 2048, 1500, quality, master, audio)

    async def fetch(self, kind: str, clip_sha256: str) -> tuple[bytes, str] | None:
        return self.files.get((kind, clip_sha256))


@pytest.fixture
async def pod(db_url, tmp_path, issuer, inference):
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    app.state.services.media.backend = FakeBackend()
    yield app, clock
    await app.state.services.media.wait()
    await app.state.services.db_engine.dispose()
    await net.aclose()


def backend(app) -> FakeBackend:
    return app.state.services.media.backend


async def ask_quote(c, h, **body: Any) -> httpx.Response:
    return await c.post(
        f"{BASE}/media/quote", json={"kind": "voice", "department": DEPT, "language": "tr", **body}, headers=h
    )


async def run(app, c, h, token: str) -> dict[str, Any]:
    r = await c.post(f"{BASE}/media/regenerate", json={"confirm_token": token}, headers=h)
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "queued"
    await app.state.services.media.wait()
    done = await c.get(f"{BASE}/media/jobs/{r.json()['id']}")
    assert done.status_code == 200
    return done.json()


async def set_setting(c, h, key: str, value: Any) -> None:
    version = (await c.get("/admin/v1/settings")).json()["version"]
    r = await c.put(
        f"/admin/v1/settings/{key}", json={"value": value}, headers={**h, "If-Match": str(version)}
    )
    assert r.status_code == 200, r.text


# --- selection (pure) -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "choice", "status", "mode", "paid"),
    [
        ("voice", "auto", ProviderStatus(voice_cloud=True, voice_on_prem=True), "cloud", True),
        ("voice", "auto", ProviderStatus(voice_on_prem=True), "on_prem", False),
        ("voice", "auto", ProviderStatus(), "unavailable", False),
        ("voice", "cloud", ProviderStatus(voice_on_prem=True), "unavailable", False),
        ("voice", "on_prem", ProviderStatus(voice_cloud=True, voice_on_prem=True), "on_prem", False),
        ("voice", "off", ProviderStatus(voice_cloud=True, voice_on_prem=True), "off", False),
        ("video", "auto", ProviderStatus(video_cloud=True, video_on_prem=True), "cloud", True),
        ("video", "auto", ProviderStatus(video_on_prem=True), "on_prem", False),
        ("video", "auto", ProviderStatus(voice_cloud=True, voice_on_prem=True), "voice_only", False),
        ("video", "cloud", ProviderStatus(video_on_prem=True), "voice_only", False),
        ("video", "on_prem", ProviderStatus(video_cloud=True), "voice_only", False),
        ("video", "off", ProviderStatus(video_cloud=True), "off", False),
    ],
)
def test_provider_selection_and_fallback(kind, choice, status, mode, paid):
    selection = select_provider(kind, choice, status)
    assert (selection.mode, selection.paid) == (mode, paid)
    assert selection.provider == (mode if mode in ("cloud", "on_prem") else None)


def test_selection_refuses_unknown_names_and_voice_only_is_never_a_provider():
    with pytest.raises(ValueError):
        select_provider("voice", "sometimes", ProviderStatus())
    with pytest.raises(ValueError):
        select_provider("picture", "auto", ProviderStatus())
    assert Selection("voice_only").provider is None and Selection("voice_only").paid is False


def test_results_from_the_speech_service_are_closed():
    done = media.parse_rendered({"status": "done", "fingerprint": "ab12", "bytes": 10, "duration_ms": 900})
    assert done == Rendered(True, None, "ab12", 10, 900)
    assert media.parse_rendered({"status": "failed", "reason": "quota"}) == Rendered(False, "quota")
    for odd in (
        None,
        [],
        {"status": "failed", "reason": "the vendor said something long"},
        {"status": "done", "fingerprint": "", "bytes": 10},
        {"status": "done", "fingerprint": "ab12", "bytes": 0},
        {"status": "done", "fingerprint": "ab12", "bytes": "10"},
    ):
        assert media.parse_rendered(odd) == Rendered(False, "bad_response")
    assert all(not r.ok and r.reason in media.FAILURES for r in map(Rendered.failed, [*media.FAILURES, "x"]))
    status = media.parse_status({"voice": {"cloud": True, "on_prem": "yes"}, "video": {"on_prem": True}})
    assert status == ProviderStatus(voice_cloud=True, video_on_prem=True)
    assert media.parse_status(None) == ProviderStatus(reachable=False)


async def test_the_speech_service_client_sends_wording_only_to_the_internal_route():
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/internal/media/providers":
            return httpx.Response(200, json={"voice": {"cloud": False, "on_prem": True}, "video": {}})
        if request.url.path == "/internal/media/render":
            return httpx.Response(200, json={"status": "done", "fingerprint": "ab", "bytes": 3})
        if request.url.path.endswith("a" * 64):
            return httpx.Response(200, content=b"ID3", headers={"Content-Type": "audio/mpeg"})
        return httpx.Response(404, json={"error": {"code": "not_found"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        remote = media.InferenceMedia(InferenceClient("http://inference.test", "inf", http))
        assert await remote.providers() == ProviderStatus(voice_on_prem=True)
        result = await remote.render("voice", "on_prem", text="Merhaba", language="tr", expression="warm")
        assert result == Rendered(True, None, "ab", 3, None)
        assert json.loads(seen[-1].content) == {
            "kind": "voice",
            "provider": "on_prem",
            "text": "Merhaba",
            "language": "tr",
            "expression": "warm",
        }
        assert await remote.fetch("voice", "a" * 64) == (b"ID3", "audio/mpeg")
        assert await remote.fetch("voice", "b" * 64) is None
        assert all(r.headers["authorization"] == "Bearer inf" for r in seen)

    async def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as http:
        remote = media.InferenceMedia(InferenceClient("http://inference.test", "inf", http))
        assert await remote.providers() == ProviderStatus(reachable=False)
        lost = await remote.render("voice", "cloud", text="Merhaba", language="tr", expression="neutral")
        assert lost == Rendered(False, "unreachable")


# --- provider status --------------------------------------------------------------------------------------


async def test_provider_status_shows_presence_choice_and_caps_and_no_key(pod):
    app, clock = pod
    c, _ = await signed_in(app, clock, "denetci-m", "auditor")
    async with aclosing(c):
        r = await c.get(f"{BASE}/media/providers")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        body = r.json()
        assert body["voice"] == {
            "choice": "auto",
            "selected": "cloud",
            "cloud": {"connected": True},
            "on_prem": {"configured": True},
            "cap": {"limit": 5000, "used": 0, "remaining": 5000},
        }
        assert body["video"]["selected"] == "voice_only"  # no video provider: voice only, not an error
        assert body["video"]["cloud"] == {"connected": False, "needs_vendor_details": True}
        assert body["video"]["cap"] == {"limit": 20, "used": 0, "remaining": 20}
        assert not [k for k in json.dumps(body).split('"') if "key" in k.lower() or "token" in k.lower()]


# --- quote and confirm ------------------------------------------------------------------------------------


async def test_a_quote_counts_characters_calls_no_provider_and_needs_its_role(pod):
    app, clock = pod
    item_id = first_question(app)["item_id"]
    key = f"item:{item_id}:text"
    auditor, xh = await signed_in(app, clock, "denetci-n", "auditor")
    author, ah = await signed_in(app, clock, "yazar-n", "content_author")
    async with aclosing(auditor), aclosing(author):
        assert code_of(await ask_quote(auditor, xh, keys=[key])) == (403, "forbidden")
        assert code_of(await ask_quote(author, ah)) == (422, "scope_required")
        assert code_of(await ask_quote(author, ah, keys=["item:yok:text"])) == (404, "unknown_text")
        r = await ask_quote(author, ah, keys=[key])
        assert r.status_code == 200, r.text
        quote = r.json()
        spoken = normalise_clip_text(first_question(app)["text_tr"])
        assert (quote["kind"], quote["provider"], quote["paid"]) == ("voice", "cloud", True)
        assert (quote["item_count"], quote["characters"]) == (1, len(spoken))
        assert quote["within_cap"] is True and quote["cap"]["remaining"] == 5000
        assert len(quote["confirm_token"]) >= 32 and quote["expires_at"]
        # Owner decisions 103, 104: a line with no clip of the host's cloud voice is Vela's while the
        # cloud stays off; the quote names it.
        assert quote["vela_lines"] == {"count": 1, "keys": [key]}
        assert backend(app).calls == []


async def test_regeneration_needs_the_token_once_from_the_admin_who_asked(pod, raw_dsn):
    app, clock = pod
    question = first_question(app)
    key = f"item:{question['item_id']}:text"
    author, ah = await signed_in(app, clock, "yazar-o", "content_author")
    operator, oh = await signed_in(app, clock, "operator-o", "platform_operator")
    async with aclosing(author), aclosing(operator):
        url = f"{BASE}/media/regenerate"
        assert code_of(await author.post(url, json={"confirm_token": "x" * 40}, headers=ah)) == (
            404,
            "quote_not_found",
        )
        token = (await ask_quote(author, ah, keys=[key])).json()["confirm_token"]
        assert code_of(await operator.post(url, json={"confirm_token": token}, headers=oh)) == (
            404,
            "quote_not_found",
        )
        assert backend(app).calls == []
        job = await run(app, author, ah, token)
        assert (job["status"], job["done_count"], job["failed_count"]) == ("done", 1, 0)
        assert (job["kind"], job["provider"], job["paid"]) == ("voice", "cloud", True)
        assert job["requested_role"] == "content_author" and job["started_at"] and job["finished_at"]
        assert job["items"] == [
            {
                "department": DEPT,
                "language": "tr",
                "key": key,
                "clip_sha256": question["clip_sha256"],
                "status": "done",
                "reason": None,
            }
        ]
        assert backend(app).calls == [("voice", "cloud", question["text_tr"], "tr")]
        assert code_of(await author.post(url, json={"confirm_token": token}, headers=ah)) == (
            409,
            "quote_used",
        )
        listed = (await author.get(f"{BASE}/media/jobs")).json()["jobs"]
        assert [j["id"] for j in listed] == [job["id"]]
        voice = text_of(await detail(author, question["item_id"]), key)["voice"]
        assert voice["state"] == "ready" and voice["source"] == "regenerated" and voice["speaker"] == "viva"
        assert (voice["provider"], voice["fingerprint"], voice["duration_ms"]) == (
            "cloud",
            "0123456789abcdef",
            1500,
        )
        assert question["clip_sha256"] in app.state.services.catalogue.rendered
        assert (await author.get(f"{BASE}/media/providers")).json()["voice"]["cap"]["used"] == job[
            "characters"
        ]
    audit = await _rows(
        raw_dsn, "SELECT details, target_id FROM audit_log WHERE action = 'catalogue.media_regenerate'"
    )
    assert len(audit) == 1 and audit[0]["target_id"] == job["id"]
    details = audit[0]["details"]
    details = json.loads(details) if isinstance(details, str) else details
    assert (details["provider"], details["kind"], details["role"]) == ("cloud", "voice", "content_author")
    assert details["characters"] == job["characters"] and details["item_count"] == 1
    assert details["items"] == [
        {"department": DEPT, "language": "tr", "key": key, "clip_sha256": question["clip_sha256"]}
    ]
    stored = json.dumps([dict(r) for r in await _rows(raw_dsn, "SELECT items::text FROM media_job")])
    stored += json.dumps([dict(r) for r in await _rows(raw_dsn, "SELECT items::text FROM media_quote")])
    assert question["text_tr"] not in stored + json.dumps(details, ensure_ascii=False)
    assert (
        token not in stored and await _rows(raw_dsn, "SELECT 1 FROM media_quote WHERE used_at IS NULL") == []
    )


async def test_an_expired_or_outdated_quote_is_refused(pod, raw_dsn):
    app, clock = pod
    key = f"item:{first_question(app)['item_id']}:text"
    author, ah = await signed_in(app, clock, "yazar-p", "content_author")
    async with aclosing(author):
        url = f"{BASE}/media/regenerate"
        token = (await ask_quote(author, ah, keys=[key])).json()["confirm_token"]
        backend(app).status = ProviderStatus(voice_on_prem=True)  # the cloud key was disconnected meanwhile
        assert code_of(await author.post(url, json={"confirm_token": token}, headers=ah)) == (
            409,
            "quote_outdated",
        )
        backend(app).status = CLOUD_VOICE
        await _rows(raw_dsn, "UPDATE media_quote SET expires_at = now() - interval '1 second'")
        assert code_of(await author.post(url, json={"confirm_token": token}, headers=ah)) == (
            410,
            "quote_expired",
        )
        assert backend(app).calls == [] and await _rows(raw_dsn, "SELECT 1 FROM media_job") == []


async def test_a_paid_provider_is_held_to_the_daily_cap_and_on_prem_is_not(pod):
    app, clock = pod
    question = first_question(app)
    key = f"item:{question['item_id']}:text"
    characters = len(normalise_clip_text(question["text_tr"]))
    operator, oh = await signed_in(app, clock, "operator-q", "platform_operator")
    async with aclosing(operator):
        await set_setting(operator, oh, "media.daily_cap.voice_chars", characters - 1)
        over = (await ask_quote(operator, oh, keys=[key])).json()
        assert over["within_cap"] is False and over["confirm_token"] is None and over["paid"] is True
        await set_setting(operator, oh, "media.daily_cap.voice_chars", characters)
        token = (await ask_quote(operator, oh, keys=[key])).json()["confirm_token"]
        second = (await ask_quote(operator, oh, keys=[key])).json()["confirm_token"]
        assert (await run(app, operator, oh, token))["status"] == "done"
        # The second quote was within the cap when asked; the first job has used the day up since.
        assert code_of(
            await operator.post(f"{BASE}/media/regenerate", json={"confirm_token": second}, headers=oh)
        ) == (409, "daily_cap_reached")
        assert (await ask_quote(operator, oh, keys=[key])).json()["within_cap"] is False
        await set_setting(operator, oh, "media.voice.provider", "on_prem")
        free = (await ask_quote(operator, oh, keys=[key])).json()
        assert (free["provider"], free["paid"], free["cap"], free["within_cap"]) == (
            "on_prem",
            False,
            None,
            True,
        )
        assert (await run(app, operator, oh, free["confirm_token"]))["provider"] == "on_prem"
        await set_setting(operator, oh, "media.voice.provider", "off")
        r = await ask_quote(operator, oh, keys=[key])
        assert code_of(r) == (409, "provider_unavailable") and r.json()["error"]["mode"] == "off"
    assert [c[1] for c in backend(app).calls] == ["cloud", "on_prem"]


async def test_the_pod_refuses_paid_media_by_default_and_still_renders_on_its_own_server(
    db_url, tmp_path, issuer, inference
):
    """On-site P0 (owner rule: the pod buys nothing): unless the install allows paid media on purpose, a quote
    or a job for a paid cloud provider is refused before anything is planned, kept or sent; a render on the
    pod's own speech server is still quoted and run."""
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference, paid_media=None)
    app.state.services.media.backend = FakeBackend()
    try:
        assert app.state.services.settings.paid_media_allowed is False
        key = f"item:{first_question(app)['item_id']}:text"
        operator, oh = await signed_in(app, clock, "operator-p0", "platform_operator")
        async with aclosing(operator):
            r = await ask_quote(operator, oh, keys=[key])
            assert code_of(r) == (403, "cloud_media_off")
            assert r.json()["error"]["message_tr"] == "Bulut üretimi bu kurulumda kapalıdır."
            r = await ask_quote(operator, oh, language="tr", upgrade=True)
            assert code_of(r) == (403, "cloud_media_off")
            await set_setting(operator, oh, "media.voice.provider", "on_prem")
            free = (await ask_quote(operator, oh, keys=[key])).json()
            assert (free["provider"], free["paid"]) == ("on_prem", False)
            assert (await run(app, operator, oh, free["confirm_token"]))["provider"] == "on_prem"
            # Chosen in the panel on purpose, the cloud is still refused.
            await set_setting(operator, oh, "media.voice.provider", "cloud")
            assert code_of(await ask_quote(operator, oh, keys=[key])) == (403, "cloud_media_off")
        assert [c[1] for c in backend(app).calls] == ["on_prem"]
    finally:
        await app.state.services.media.wait()
        await app.state.services.db_engine.dispose()
        await net.aclose()


# --- staleness and jobs -----------------------------------------------------------------------------------


async def test_new_wording_makes_the_clip_stale_and_all_stale_items_are_regenerated(
    db_url, tmp_path, issuer, inference
):
    manifest = tmp_path / "manifest.json"
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference, clips_manifest=str(manifest))
    app.state.services.media.backend = FakeBackend(status=ON_PREM_ONLY)
    try:
        question = first_question(app)
        key = f"item:{question['item_id']}:text"
        manifest.write_text(json.dumps({question["clip_sha256"]: {"settings_sha": "aa11", "bytes": 900}}))
        operator, oh = await signed_in(app, clock, "operator-r", "platform_operator")
        async with aclosing(operator):
            shipped = text_of(await detail(operator, question["item_id"]), key)["voice"]
            assert (shipped["state"], shipped["source"], shipped["fingerprint"], shipped["speaker"]) == (
                "ready",
                "shipped",
                "aa11",
                "viva",
            )
            approval = await approved_overlay(app, clock, key)
            stale = text_of(await detail(operator, question["item_id"]), key)["voice"]
            assert stale == {"state": "stale", "speaker": "vela", "clip_sha256": approval["clip_sha256"]}
            url = f"{BASE}/departments/{DEPT}/questions"
            flagged = (await operator.get(url, params={"only": "stale_media"})).json()["items"]
            assert [r["item_id"] for r in flagged] == [question["item_id"]] and flagged[0]["voice"] == "stale"
            services = app.state.services
            # The booth is given no clip for the new wording until one is rendered: it is spoken live.
            assert services.catalogue.clip_offered(approval["clip_sha256"], shipped=False) is False
            quote = (await ask_quote(operator, oh, keys=[key], stale_only=True)).json()
            assert (quote["item_count"], quote["paid"], quote["cap"]) == (1, False, None)
            # Rendered on the pod, the new wording's clip is Vela's (never played as Viva's).
            assert quote["vela_lines"] == {"count": 1, "keys": [key]}
            job = await run(app, operator, oh, quote["confirm_token"])
            assert job["status"] == "done" and job["items"][0]["clip_sha256"] == approval["clip_sha256"]
            assert backend(app).calls == [("voice", "on_prem", NEW_TEXT, "tr")]
            ready = text_of(await detail(operator, question["item_id"]), key)["voice"]
            assert (ready["state"], ready["provider"], ready["speaker"]) == ("ready", "on_prem", "vela")
            assert services.catalogue.clip_offered(approval["clip_sha256"], shipped=False) is True
            assert (await operator.get(url, params={"only": "stale_media"})).json()["items"] == []
            assert code_of(await ask_quote(operator, oh, keys=[key], stale_only=True)) == (
                422,
                "nothing_to_render",
            )
    finally:
        await app.state.services.media.wait()
        await app.state.services.db_engine.dispose()
        await net.aclose()


async def test_media_is_rendered_only_from_the_wording_that_is_active_when_the_job_runs(pod):
    app, clock = pod
    question = first_question(app)
    key = f"item:{question['item_id']}:text"
    operator, oh = await signed_in(app, clock, "operator-s", "platform_operator")
    async with aclosing(operator):
        token = (await ask_quote(operator, oh, keys=[key])).json()["confirm_token"]
        await approved_overlay(app, clock, key)  # the wording changes between the quote and the job
        job = await run(app, operator, oh, token)
        assert (job["status"], job["failure_reason"]) == ("failed", "text_changed")
        assert job["items"][0]["status"] == "failed" and job["items"][0]["reason"] == "text_changed"
        assert backend(app).calls == []
        # A job that failed as a whole took nothing from the day's cap.
        assert (await operator.get(f"{BASE}/media/providers")).json()["voice"]["cap"]["used"] == 0


async def test_a_job_reports_each_item_with_a_closed_reason(pod):
    app, clock = pod
    pack = app.state.services.registry.pack(DEPT)
    question = first_question(app)
    item = pack.items[question["item_id"]]
    other = next(i for i in pack.item_order if i != item.id and not pack.is_derived(i))
    keys = [f"item:{item.id}:text", f"item:{other}:text"]
    # The render is of the active wording (RB-22: the opening question's is the signed open prompt).
    active = app.state.services.registry.localized(DEPT, "tr").clips
    backend(app).fail[active[f"item:{other}:text"].text] = "quota"
    operator, oh = await signed_in(app, clock, "operator-t", "platform_operator")
    async with aclosing(operator):
        job = await run(app, operator, oh, (await ask_quote(operator, oh, keys=keys)).json()["confirm_token"])
        assert (job["status"], job["failure_reason"]) == ("done", None)
        assert (job["item_count"], job["done_count"], job["failed_count"]) == (2, 1, 1)
        assert [(i["status"], i["reason"]) for i in job["items"]] == [("done", None), ("failed", "quota")]
        backend(app).fail[item.text_tr] = "a long message from a vendor"
        failed = await run(
            app, operator, oh, (await ask_quote(operator, oh, keys=keys[:1])).json()["confirm_token"]
        )
        assert (failed["status"], failed["failure_reason"]) == ("failed", "bad_response")
        assert code_of(await operator.get(f"{BASE}/media/jobs/00000000-0000-7000-8000-000000000000")) == (
            404,
            "unknown_job",
        )


async def test_a_job_left_unfinished_by_the_last_process_is_marked_failed(pod):
    app, clock = pod
    key = f"item:{first_question(app)['item_id']}:text"
    operator, oh = await signed_in(app, clock, "operator-u", "platform_operator")
    services = app.state.services
    async with aclosing(operator):
        token = (await ask_quote(operator, oh, keys=[key])).json()["confirm_token"]
        started = services.media.start
        services.media.start = lambda job_id: None  # the process dies before the task runs
        r = await operator.post(f"{BASE}/media/regenerate", json={"confirm_token": token}, headers=oh)
        services.media.start = started
        assert await services.media.recover() == 1
        job = (await operator.get(f"{BASE}/media/jobs/{r.json()['id']}")).json()
        assert (job["status"], job["failure_reason"]) == ("failed", "interrupted")
        assert await services.media.recover() == 0
    async with services.sessionmaker() as db:
        assert (await db.get(MediaJob, job["id"])).finished_at is not None


async def test_shutdown_cancels_a_running_job_and_the_next_start_marks_it(pod):
    app, clock = pod
    key = f"item:{first_question(app)['item_id']}:text"
    services = app.state.services
    entered, never = asyncio.Event(), asyncio.Event()

    async def hang(kind: str, provider: str, **_: Any) -> Rendered:
        entered.set()
        await never.wait()
        return Rendered.failed("internal")

    backend(app).render = hang  # a provider that does not answer before the service stops
    operator, oh = await signed_in(app, clock, "operator-y", "platform_operator")
    async with aclosing(operator):
        token = (await ask_quote(operator, oh, keys=[key])).json()["confirm_token"]
        r = await operator.post(f"{BASE}/media/regenerate", json={"confirm_token": token}, headers=oh)
        await asyncio.wait_for(entered.wait(), 5)
        running = (await operator.get(f"{BASE}/media/jobs/{r.json()['id']}")).json()
        assert running["status"] == "running" and running["started_at"]
        await asyncio.wait_for(services.media.stop(), 5)
        assert await services.media.recover() == 1
        job = (await operator.get(f"{BASE}/media/jobs/{r.json()['id']}")).json()
        assert (job["status"], job["failure_reason"]) == ("failed", "interrupted")


# --- video ------------------------------------------------------------------------------------------------


async def test_video_falls_back_to_voice_only_and_renders_when_an_endpoint_is_configured(pod):
    app, clock = pod
    question = first_question(app)
    pack = app.state.services.registry.pack(DEPT)
    key = f"item:{question['item_id']}:text"
    with_options = next(i for i in pack.item_order if pack.items[i].options and not pack.is_derived(i))
    option_key = f"item:{with_options}:option:{pack.items[with_options].options[0].code}"
    operator, oh = await signed_in(app, clock, "operator-v", "platform_operator")
    async with aclosing(operator):
        r = await ask_quote(operator, oh, kind="video", keys=[key])
        assert code_of(r) == (409, "provider_unavailable") and r.json()["error"]["mode"] == "voice_only"
        plate = text_of(await detail(operator, question["item_id"]), key)["video"]["plate"]
        backend(app).status = ON_PREM_ONLY
        assert code_of(await ask_quote(operator, oh, kind="video", keys=[option_key])) == (
            422,
            "nothing_to_render",
        )
        quote = (await ask_quote(operator, oh, kind="video", keys=[key, option_key])).json()
        assert (quote["provider"], quote["paid"], quote["item_count"], quote["characters"]) == (
            "on_prem",
            False,
            1,
            0,
        )
        job = await run(app, operator, oh, quote["confirm_token"])
        assert job["status"] == "done" and backend(app).calls == [
            ("video", "on_prem", question["text_tr"], "tr")
        ]
        # The speech service is told which plate to use: the speaking pose of the line's expression.
        assert backend(app).expressions == [plate.removeprefix("speaking.")]
        assert backend(app).expressions[0] in EXPRESSIONS
        video = text_of(await detail(operator, question["item_id"]), key)["video"]
        assert (video["state"], video["provider"], video["duration_ms"]) == ("lip_sync", "on_prem", 1500)
        url = f"{BASE}/departments/{DEPT}/questions"
        no_video = [
            r["item_id"] for r in (await operator.get(url, params={"only": "no_video"})).json()["items"]
        ]
        assert question["item_id"] not in no_video and len(no_video) > 5
        backend(app).status = ProviderStatus(video_cloud=True)
        paid = (await ask_quote(operator, oh, kind="video", keys=[f"item:{no_video[0]}:text"])).json()
        assert (paid["provider"], paid["paid"], paid["cap"], paid["credits"]) == (
            "cloud",
            True,
            {"limit": 20, "used": 0, "remaining": 20},
            18.48,
        )
        assert quote["credits"] is None  # on-prem renders cost no credits
        missing = (await operator.get(f"{BASE}/media/missing")).json()
        row = next(r for r in missing["departments"] if r["department"] == DEPT)
        assert row["missing"] >= len(no_video) and missing["total"] >= row["missing"]
        assert missing["credits"] == round(missing["total"] * 18.48, 2)


async def test_the_panel_player_gets_a_file_only_for_a_known_clip_key(pod):
    app, clock = pod
    question = first_question(app)
    sha = question["clip_sha256"]
    assert sha == clip_sha256(normalise_clip_text(question["text_tr"]))
    backend(app).files[("voice", sha)] = (b"ID3-ses", "audio/mpeg")
    c, _ = await signed_in(app, clock, "denetci-w", "auditor")
    async with aclosing(c):
        r = await c.get(f"{BASE}/media/file/voice/{sha}")
        assert (r.status_code, r.content, r.headers["content-type"]) == (200, b"ID3-ses", "audio/mpeg")
        assert r.headers["cache-control"] == "private, no-store"
        assert code_of(await c.get(f"{BASE}/media/file/video/{sha}")) == (404, "no_media")
        assert code_of(await c.get(f"{BASE}/media/file/voice/not-a-hash")) == (404, "no_media")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://testserver"
    ) as anonymous:
        assert (await anonymous.get(f"{BASE}/media/file/voice/{sha}")).status_code == 401


async def test_answers_match_the_contract_schemas(pod):
    app, clock = pod
    question = first_question(app)
    key = f"item:{question['item_id']}:text"
    await approved_overlay(app, clock, key)
    operator, oh = await signed_in(app, clock, "operator-x", "platform_operator")
    async with aclosing(operator):
        await save_draft_for_schema(operator, oh, question["item_id"])
        quote = (await ask_quote(operator, oh, keys=[key])).json()
        job = await run(app, operator, oh, quote["confirm_token"])
        texts = (await detail(operator, question["item_id"]))["texts"]
    assert {t["state"] for t in texts} == {"signed", "overlay"} and any(t["draft"] for t in texts)
    for name, bodies in (("catalogue-text", texts), ("media-quote", [quote]), ("media-job", [job])):
        schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        for body in bodies:
            assert sorted(e.message for e in validator.iter_errors(body)) == [], name


async def save_draft_for_schema(c, h, item_id: str) -> None:
    view = await detail(c, item_id)
    other = next(t for t in view["texts"] if t["field"] != "text")
    body = {
        "department": DEPT,
        "language": "tr",
        "key": other["key"],
        "text": "Taslak metin",
        "base_sha256": other["signed_sha256"],
    }
    assert (await c.put(f"{BASE}/drafts", json=body, headers=h)).status_code == 200


def test_the_day_starts_at_midnight_in_istanbul():
    late = dt.datetime(2026, 12, 19, 22, 30, tzinfo=dt.UTC)  # 01:30 on the 20th in Istanbul
    assert media.day_start(late).astimezone(dt.UTC) == dt.datetime(2026, 12, 19, 21, 0, tzinfo=dt.UTC)


async def test_the_banner_counts_missing_voices_and_videos_with_the_quote_and_the_balance(pod):
    """Owner decision 106: any line meant for Viva without her cloud clip (questions and the booth's own
    signed lines) or without its lip-sync video is counted, with the characters and credits to complete it,
    the provider balance where one is known, and whether that balance covers the quote."""
    app, clock = pod
    operator, oh = await signed_in(app, clock, "operator-b", "platform_operator")
    async with aclosing(operator):
        body = (await operator.get(f"{BASE}/media/missing")).json()
        voice = body["voice"]
        assert voice["lines"] > 0 and voice["characters"] > 0
        assert voice["booth_lines"] >= 1  # the booth's signed phrases and Viva's own lines have no clip here
        row = next(r for r in body["departments"] if r["department"] == DEPT)
        assert row["voice_missing"] >= 1
        assert body["lines"] >= max(body["total"], voice["lines"])
        assert body["balance"] == {"voice_characters": None, "video_credits": None}
        assert body["affordable"] == {"voice": None, "video": None}
        backend(app).balance = {"voice_characters": 10, "video_credits": 1_000_000.0}
        body = (await operator.get(f"{BASE}/media/missing")).json()
        assert body["balance"] == {"voice_characters": 10, "video_credits": 1_000_000.0}
        assert body["affordable"] == {"voice": False, "video": True}


# --- quality (owner decision 110) -------------------------------------------------------------------------


def test_the_quality_reached_the_master_and_the_audio_hash_are_read_closed():
    master = {"object_key": "masters/x.wav", "sha256": "b" * 64, "format": "pcm_44100", "sample_rate": 44100}
    done = media.parse_rendered(
        {
            "status": "done",
            "fingerprint": "ab12",
            "bytes": 10,
            "quality": "studio",
            "master": {**master, "note": "dropped"},
            "audio_sha256": "c" * 64,
        }
    )
    assert (done.quality, done.audio_sha256) == ("studio", "c" * 64)
    assert done.master == {**master, "bitrate": None, "bytes": None}
    odd = media.parse_rendered(
        {"status": "done", "fingerprint": "ab12", "bytes": 10, "quality": "8k", "master": {"sha256": "x"}}
    )
    assert (odd.quality, odd.master, odd.audio_sha256) == (None, None, None)
    assert media.below("voice", None, "high") and not media.below("voice", "studio", "high")
    assert media.below("video", "720", "original") and not media.below("video", "1080", "1080")


async def test_a_line_is_regenerated_at_a_higher_quality_and_its_video_is_flagged_for_redo(pod):
    app, clock = pod
    question = first_question(app)
    key = f"item:{question['item_id']}:text"
    operator, oh = await signed_in(app, clock, "operator-q", "platform_operator")
    async with aclosing(operator):
        await set_setting(operator, oh, "media.voice.quality", "standard")
        assert code_of(await ask_quote(operator, oh, keys=[key], upgrade=True)) == (422, "nothing_to_render")
        await run(app, operator, oh, (await ask_quote(operator, oh, keys=[key])).json()["confirm_token"])
        backend(app).status = ProviderStatus(voice_cloud=True, video_on_prem=True)
        video = (await ask_quote(operator, oh, kind="video", keys=[key])).json()
        assert video["quality"] == "original"  # the default: the provider's own download
        await run(app, operator, oh, video["confirm_token"])
        entry = text_of(await detail(operator, question["item_id"]), key)
        assert entry["voice"]["quality"] == "standard" and entry["video"]["state"] == "lip_sync"
        assert entry["voice"]["master"]["object_key"] == "masters/voice.wav"
        # At the same quality there is nothing to upgrade; at a higher one the line is quoted first.
        assert code_of(await ask_quote(operator, oh, keys=[key], upgrade=True)) == (422, "nothing_to_render")
        await set_setting(operator, oh, "media.voice.quality", "studio")
        up = (await ask_quote(operator, oh, keys=[key], upgrade=True)).json()
        assert (up["upgrade"], up["quality"], up["item_count"], up["other_speaker"]) == (True, "studio", 1, 0)
        assert up["characters"] > 0 and up["confirm_token"]
        # A quote is for the quality it names: changed in between, it must be asked again.
        await set_setting(operator, oh, "media.voice.quality", "high")
        r = await operator.post(
            f"{BASE}/media/regenerate", json={"confirm_token": up["confirm_token"]}, headers=oh
        )
        assert code_of(r) == (409, "quote_outdated")
        await set_setting(operator, oh, "media.voice.quality", "studio")
        up = (await ask_quote(operator, oh, keys=[key], upgrade=True)).json()
        backend(app).take = 2  # a new take: new audio, so the lip-sync video no longer matches
        job = await run(app, operator, oh, up["confirm_token"])
        assert (job["status"], job["quality"], job["upgrade"]) == ("done", "studio", True)
        assert backend(app).qualities[-1] == "studio"
        assert backend(app).calls[-1] == (
            "voice",
            "cloud",
            question["text_tr"],
            "tr",
        )  # same text, same voice
        entry = text_of(await detail(operator, question["item_id"]), key)
        assert (entry["voice"]["quality"], entry["voice"]["speaker"]) == ("studio", "viva")
        assert entry["video"]["state"] == "redo"
        missing = (await operator.get(f"{BASE}/media/missing")).json()
        assert missing["video_redo"] == 1
        assert next(r for r in missing["departments"] if r["department"] == DEPT)["video_redo"] == 1
        redo = (await ask_quote(operator, oh, kind="video", keys=[key], stale_only=True)).json()
        assert redo["item_count"] == 1
        # A voice keeps its speaker: with only the pod's voice connected, Viva's clip is not re-rendered.
        await set_setting(operator, oh, "media.voice.quality", "studio")
        backend(app).status = ON_PREM_ONLY
        await set_setting(operator, oh, "media.voice.quality", "standard")
        assert code_of(await ask_quote(operator, oh, keys=[key], upgrade=True)) == (422, "nothing_to_render")


async def test_every_department_can_be_upgraded_at_once_and_only_with_upgrade(pod):
    app, clock = pod
    question = first_question(app)
    operator, oh = await signed_in(app, clock, "operator-all", "platform_operator")
    async with aclosing(operator):
        await set_setting(operator, oh, "media.voice.quality", "standard")
        made = await ask_quote(operator, oh, keys=[f"item:{question['item_id']}:text"])
        await run(app, operator, oh, made.json()["confirm_token"])
        await set_setting(operator, oh, "media.voice.quality", "studio")
        body = {"kind": "voice", "language": "tr", "stale_only": True}
        assert code_of(await operator.post(f"{BASE}/media/quote", json=body, headers=oh)) == (
            422,
            "scope_required",
        )
        # Every department: the clip made at standard (and any shipped clip without a master) is below.
        r = await operator.post(
            f"{BASE}/media/quote", json={**body, "stale_only": False, "upgrade": True}, headers=oh
        )
        quote = r.json()
        assert r.status_code == 200, r.text
        assert quote["upgrade"] and quote["quality"] == "studio" and quote["item_count"] >= 1
        assert quote["item_count"] <= media.MAX_ITEMS and quote["more"] >= 0


def test_the_banner_never_counts_vela_s_phrases_as_viva_s_missing_clips():
    """Owner decisions 103-105: Vela's phrases are said live in her voice and never get a clip of Viva's,
    so the banner must not list them as missing (it never could be cleared: P11 refuses such a clip)."""
    from onvizit_protocols.dialogue import LINES_TR, VELA_PHRASES
    from onvizit_protocols.registry import PackRegistry

    from onvizit_api.catalogue import Catalogue

    root = Path(__file__).resolve().parents[3]
    cat = Catalogue(PackRegistry.load(root / "content" / "packs"), None, "")
    lines = set(media.booth_lines(cat, {}))
    vela = {LINES_TR[p].strip() for p in VELA_PHRASES if p in LINES_TR}
    assert vela and lines and not (lines & vela)


async def test_with_both_paid_providers_off_there_is_no_credit_prompt_and_cloud_renders_are_refused(pod):
    """P0 (on-site review): on the pod both paid providers are off (no cloud provider connected, or the
    panel's choice leaves the cloud out). The banner's answer says so and asks no balance; "every
    department at a higher quality" is refused with 403 and a reason, a paid quote's confirm once the
    cloud is off is refused as outdated, and on-prem work for one line stays possible."""
    app, clock = pod
    question = first_question(app)
    key = f"item:{question['item_id']}:text"
    operator, oh = await signed_in(app, clock, "operator-off", "platform_operator")
    async with aclosing(operator):
        assert (await operator.get(f"{BASE}/media/missing")).json()["cloud_generation"] == "on"
        paid = (await ask_quote(operator, oh, keys=[key])).json()
        assert paid["paid"] and paid["confirm_token"]
        backend(app).status = ON_PREM_ONLY
        backend(app).balance = {"voice_characters": 10, "video_credits": 5.0}
        body = (await operator.get(f"{BASE}/media/missing")).json()
        assert body["cloud_generation"] == "off"
        assert body["balance"] == {"voice_characters": None, "video_credits": None}  # no provider asked
        upgrade_all = {"kind": "voice", "language": "tr", "stale_only": False, "upgrade": True}
        r = await operator.post(f"{BASE}/media/quote", json=upgrade_all, headers=oh)
        assert code_of(r) == (403, "cloud_generation_off")
        assert "Bulut üretimi bu kurulumda kapalıdır" in r.text
        r = await operator.post(
            f"{BASE}/media/regenerate", json={"confirm_token": paid["confirm_token"]}, headers=oh
        )
        assert code_of(r) == (409, "quote_outdated")
        on_prem = (await ask_quote(operator, oh, keys=[key])).json()  # Vela's voice on the pod: allowed
        assert on_prem["provider"] == "on_prem" and not on_prem["paid"]
        # The panel's choice alone also switches the cloud off, with a cloud provider connected.
        backend(app).status = CLOUD_VOICE
        await set_setting(operator, oh, "media.voice.provider", "on_prem")
        assert (await operator.get(f"{BASE}/media/missing")).json()["cloud_generation"] == "off"
        r = await operator.post(f"{BASE}/media/quote", json=upgrade_all, headers=oh)
        assert code_of(r) == (403, "cloud_generation_off")
    assert backend(app).calls == []  # nothing was rendered
