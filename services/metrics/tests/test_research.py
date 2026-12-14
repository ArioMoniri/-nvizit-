"""/ops/v1/research: the research corpus monitor (counts and metadata for every ops role, transcript and
voice-converted clips for the admin role ``platform_operator`` only, every read forwarded with the user's
token). Owner decision 2026-12-14: research access is the admin role; there is no researcher role."""

import httpx
from doubles import API

RID = "0b7f6a1e-4c1d-4a8e-9f3e-2d6c5b4a3f21"


def test_corpus_is_readable_by_ops_roles(client, auth, upstreams):
    for roles in (("auditor",), ("platform_operator",), ("content_author",)):
        r = client.get("/ops/v1/research", headers=auth(roles=roles))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["source"] == "event_store"
        assert body["data"]["totals"]["records"] == 2 and len(body["data"]["items"]) == 2
    route = upstreams.router.routes["api_research"]
    assert route.calls.last.request.headers["authorization"].startswith("Bearer ")
    assert route.calls.last.request.headers["x-onvizit-internal-token"] == "internal-test-token"


def test_the_former_researcher_role_opens_nothing(client, auth):
    gone = auth(roles=("researcher",))
    for path in ("/ops/v1/research", f"/ops/v1/research/{RID}/transcript", "/ops/v1/packs", "/ops/v1/access"):
        assert client.get(path, headers=gone).status_code in (401, 403), path


def test_transcript_and_audio_for_the_admin_only(client, auth, upstreams):
    upstreams.router.get(f"{API}/internal/ops/research/{RID}/transcript").mock(
        return_value=httpx.Response(
            200,
            json={
                "research_id": RID,
                "language": "tr",
                "narrative": ["[AD] ağrı"],
                "free_text_answers": {},
                "summary_text": None,
            },
        )
    )
    audio = upstreams.router.get(f"{API}/internal/ops/research/{RID}/audio/1").mock(
        return_value=httpx.Response(200, content=b"ID3mp3", headers={"content-type": "audio/mpeg"})
    )
    admin = auth(roles=("platform_operator",))
    for roles in (("auditor",), ("content_author",), ("content_reviewer",)):
        assert client.get(f"/ops/v1/research/{RID}/transcript", headers=auth(roles=roles)).status_code == 403
        assert client.get(f"/ops/v1/research/{RID}/audio/1", headers=auth(roles=roles)).status_code == 403
    r = client.get(f"/ops/v1/research/{RID}/transcript", headers=admin)
    assert r.status_code == 200 and r.json()["narrative"] == ["[AD] ağrı"]
    r = client.get(f"/ops/v1/research/{RID}/audio/1", headers=admin)
    assert r.status_code == 200 and r.content == b"ID3mp3"
    assert r.headers["content-type"] == "audio/mpeg" and r.headers["cache-control"] == "no-store"
    assert audio.calls.last.request.headers["authorization"].startswith("Bearer ")
    assert client.get("/ops/v1/research/not-a-uuid/transcript", headers=admin).status_code == 422
    assert client.get(f"/ops/v1/research/{RID}/audio/x.webm", headers=admin).status_code == 422


def test_api_refusal_is_passed_on(client, auth, upstreams):
    upstreams.router.get(f"{API}/internal/ops/research/{RID}/transcript").mock(
        return_value=httpx.Response(
            409, json={"error": {"code": "research_consent_unverified", "message_tr": "Onay doğrulanamadı."}}
        )
    )
    r = client.get(f"/ops/v1/research/{RID}/transcript", headers=auth(roles=("platform_operator",)))
    assert r.status_code == 409 and r.json()["error"]["code"] == "research_consent_unverified"
