from __future__ import annotations

import httpx
import pytest
import respx
from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressDeniedError, EgressPolicy, guarded_client


def policy_for(**kw) -> EgressPolicy:
    return EgressPolicy.from_settings(Settings(**kw))


async def test_http_client_refuses_hosts_outside_allow_list():
    denied: list[int] = []
    policy = policy_for(llm_base_url="https://llm.example.org/v1")
    policy.on_deny = lambda: denied.append(1)
    async with guarded_client(policy) as client:
        with respx.mock(assert_all_called=False) as router:
            route = router.route().mock(return_value=httpx.Response(200))
            for url in (
                "https://evil.example.com/x",
                "http://169.254.169.254/latest/meta-data",
                "https://api.openai.com/v1",
            ):
                with pytest.raises(EgressDeniedError):
                    await client.get(url)
            assert route.call_count == 0
            assert (await client.get("https://llm.example.org/v1/models")).status_code == 200
            assert (await client.get("https://api.elevenlabs.io/v1/models")).status_code == 200
            assert (await client.get("http://api:8000/internal/models")).status_code == 200
    assert len(denied) == 3


async def test_redirects_are_not_followed_to_other_hosts():
    policy = policy_for()
    async with guarded_client(policy) as client:
        with respx.mock() as router:
            router.get("https://api.elevenlabs.io/v1/x").mock(
                return_value=httpx.Response(302, headers={"location": "https://evil.example.com/"})
            )
            resp = await client.get("https://api.elevenlabs.io/v1/x")
            assert resp.status_code == 302


def test_allow_list_contents_and_dynamic_hosts():
    p = policy_for(
        lambda_api_key="k",
        clip_store="s3",
        clip_bucket="onvizit-clips",
        llm_extra_allowed_hosts=("Backup.LLM.example",),
    )
    assert {
        "api",
        "api.elevenlabs.io",
        "cloud.lambdalabs.com",
        "onvizit-clips.s3.eu-central-1.amazonaws.com",
        "backup.llm.example",
    } <= p.hosts
    assert not p.is_allowed("1-2-3-4.sslip.io")
    p.allow_dynamic("1-2-3-4.sslip.io")
    assert p.is_allowed("1-2-3-4.SSLIP.io")
    p.revoke_dynamic("1-2-3-4.sslip.io")
    assert not p.is_allowed("1-2-3-4.sslip.io")
    assert not p.is_allowed("")
    assert "minio" in policy_for(clip_store="s3", s3_endpoint_url="http://minio:9000").hosts
    assert "cloud.lambdalabs.com" not in policy_for().hosts


def test_check_url_for_websockets():
    p = policy_for()
    p.check_url("wss://api.elevenlabs.io/v1/speech-to-text/realtime?model_id=x")
    with pytest.raises(EgressDeniedError):
        p.check_url("wss://stt.example.net/ws")
    with pytest.raises(EgressDeniedError):
        p.check_url("not a url")


def test_transport_routes_through_https_proxy_except_no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    from onvizit_inference.egress import EgressGuardTransport, EgressPolicy

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.internal:3128")
    monkeypatch.setenv("NO_PROXY", "localhost,.svc.cluster.local")
    t = EgressGuardTransport(EgressPolicy(["api.elevenlabs.io"]))
    assert t._proxied is not None
    assert not t._bypass_proxy("api.elevenlabs.io")
    assert t._bypass_proxy("localhost")
    assert t._bypass_proxy("openbao.svc.cluster.local")


def test_transport_without_proxy_env_goes_direct(monkeypatch: pytest.MonkeyPatch) -> None:
    from onvizit_inference.egress import EgressGuardTransport, EgressPolicy

    for k in ("HTTPS_PROXY", "https_proxy"):
        monkeypatch.delenv(k, raising=False)
    assert EgressGuardTransport(EgressPolicy(["api.elevenlabs.io"]))._proxied is None
