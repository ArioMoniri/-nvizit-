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


# --- endpoint addresses by host name (onvizit_obs.onnet) ------------------------------------------------


class _Hello:
    """A loopback HTTP server that answers 200 and records the Host header it was sent."""

    def __init__(self) -> None:
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        hosts = self.hosts = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:
                return

            def do_GET(self) -> None:
                hosts.append(self.headers["host"])
                self.send_response(200)
                self.send_header("content-length", "0")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def _guard(answers: dict[str, list[str]]):
    from onvizit_obs.onnet import OnNetGuard

    return OnNetGuard(resolver=lambda host: answers[host])


async def test_a_panel_address_by_name_connects_to_its_checked_address_with_its_name_kept():
    hello = _Hello()
    guard = _guard({"stt.pod.test": ["127.0.0.1"]})
    policy = EgressPolicy(set(), guard=guard)
    policy.allow_on_net(f"http://stt.pod.test:{hello.port}/v1/audio/transcriptions")
    async with guarded_client(policy) as client:
        resp = await client.get(f"http://stt.pod.test:{hello.port}/x")
    assert resp.status_code == 200 and hello.hosts == [f"stt.pod.test:{hello.port}"]
    hello.server.shutdown()


@pytest.mark.parametrize(
    "addresses",
    [["203.0.113.7"], ["10.0.0.5", "8.8.8.8"], ["169.254.169.254"], ["2001:db8::1"], []],
    ids=["public", "one-public-of-two", "link-local", "public-v6", "no-answer"],
)
async def test_a_panel_name_that_resolves_off_the_pod_is_refused_when_connecting(addresses):
    """DNS can move a name after it was set: every connection resolves it again, and one public (or
    link-local) answer refuses it before a byte is sent."""
    hello = _Hello()
    denied: list[int] = []
    guard = _guard({"stt.pod.test": addresses})
    policy = EgressPolicy(set(), on_deny=lambda: denied.append(1), guard=guard)
    policy.allow_on_net(f"https://stt.pod.test:{hello.port}/v1")
    async with guarded_client(policy) as client:
        with pytest.raises(EgressDeniedError):
            await client.get(f"http://stt.pod.test:{hello.port}/x")
    with pytest.raises(EgressDeniedError):
        policy.check_url(f"wss://stt.pod.test:{hello.port}/v1/realtime")
    assert hello.hosts == [] and len(denied) == 2
    hello.server.shutdown()


async def test_a_listed_name_may_resolve_link_local_and_a_proxy_is_never_used_for_it(monkeypatch):
    from onvizit_obs.onnet import OnNetGuard

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.internal:3128")
    hello = _Hello()
    guard = OnNetGuard(resolver=lambda host: ["127.0.0.1"], allowed_hosts=["stt.pod.test"])
    policy = EgressPolicy(set(), guard=guard)
    policy.allow_on_net(f"http://stt.pod.test:{hello.port}")
    async with guarded_client(policy) as client:
        assert (await client.get(f"http://stt.pod.test:{hello.port}/x")).status_code == 200
    assert guard.url_on_net("https://stt.pod.test/v1") and not guard.url_on_net("https://other.pod.test/v1")
    linked = OnNetGuard(resolver=lambda host: ["169.254.10.10"], allowed_hosts=["stt.pod.test"])
    assert linked.url_on_net("https://stt.pod.test") and not OnNetGuard(
        resolver=lambda host: ["169.254.10.10"]
    ).url_on_net("https://stt.pod.test")
    hello.server.shutdown()


def test_on_the_pod_the_bootstrap_endpoints_are_checked_like_panel_addresses():
    from onvizit_obs.onnet import GUARD

    GUARD.forget()
    try:
        policy_for(
            deployment="onprem",
            llm_base_url="https://model.pod.test/v1",
            stt_adapter="http",
            stt_url="https://stt.pod.test/v1/audio/transcriptions",
        )
        assert GUARD.required("model.pod.test") and GUARD.required("stt.pod.test")
        GUARD.forget()
        policy_for(llm_base_url="https://llm.example.org/v1")  # the cloud profile: a public model is fine
        assert not GUARD.required("llm.example.org")
    finally:
        GUARD.forget()
