"""RFC 3161 time-stamp client against a locally generated TSA (no network)."""

from __future__ import annotations

import base64
import hashlib

import httpx
import pytest
from asn1crypto import tsp

from onvizit_api import tsa
from tests.tsa_fixture import GEN_TIME, LocalTsa

DIGEST = hashlib.sha256(b"checkpoint").digest()
CONFIG = tsa.TsaConfig(url="https://tsa.test/tsp")


def test_request_is_a_der_timestamp_query_over_sha256():
    der = tsa.build_request(DIGEST, 12345)
    req = tsp.TimeStampReq.load(der)
    assert req["version"].native == "v1"
    assert req["message_imprint"]["hash_algorithm"]["algorithm"].native == "sha256"
    assert req["message_imprint"]["hashed_message"].native == DIGEST
    assert req["nonce"].native == 12345 and req["cert_req"].native is True
    with pytest.raises(ValueError):
        tsa.build_request(b"short", 1)


@pytest.mark.parametrize("key_type", ["rsa", "ec"])
async def test_stamp_posts_the_query_and_verifies_the_token(key_type):
    authority = LocalTsa(key_type)
    async with httpx.AsyncClient(transport=authority.transport()) as http:
        token = await tsa.stamp(http, CONFIG, DIGEST)
    (request,) = authority.requests
    assert request.headers["content-type"] == "application/timestamp-query"
    assert request.headers["accept"] == "application/timestamp-reply"
    assert "authorization" not in request.headers
    assert token.gen_time == GEN_TIME and token.serial == "1001"
    # the stored token verifies on its own later
    assert tsa.verify_token(token.token, DIGEST).gen_time == GEN_TIME
    with pytest.raises(tsa.TsaError, match="imprint_mismatch"):
        tsa.verify_token(token.token, hashlib.sha256(b"other").digest())


async def test_basic_auth_credentials_are_sent():
    authority = LocalTsa()
    config = tsa.TsaConfig(url="https://tsa.test/tsp", username="hastane", password="s3cret")
    async with httpx.AsyncClient(transport=authority.transport()) as http:
        await tsa.stamp(http, config, DIGEST)
    assert "s3cret" not in repr(config)
    expected = base64.b64encode(b"hastane:s3cret").decode()
    assert authority.requests[0].headers["authorization"] == f"Basic {expected}"


@pytest.mark.parametrize(
    ("options", "code"),
    [
        ({"status": "rejection"}, "status_rejection"),
        ({"http_status": 503}, "http_503"),
        ({"imprint": hashlib.sha256(b"x").digest()}, "imprint_mismatch"),
        ({"nonce": 7}, "nonce_mismatch"),
        ({"tamper_signature": True}, "bad_signature"),
        ({"imprint_algorithm": "sha1"}, "imprint_algorithm"),
    ],
)
async def test_bad_answers_are_refused(options, code):
    authority = LocalTsa()
    async with httpx.AsyncClient(transport=authority.transport(**options)) as http:
        with pytest.raises(tsa.TsaError, match=code):
            await tsa.stamp(http, CONFIG, DIGEST)


async def test_garbage_and_wrong_content_type_are_refused():
    def garbage(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"\x30\x03junk", headers={"Content-Type": "application/timestamp-reply"}
        )

    def html(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>", headers={"Content-Type": "text/html"})

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    for handler, code in ((garbage, "bad_response"), (html, "content_type"), (down, "unreachable")):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            with pytest.raises(tsa.TsaError, match=code):
                await tsa.stamp(http, CONFIG, DIGEST)
    with pytest.raises(tsa.TsaError, match="bad_token"):
        tsa.verify_token(b"\x30\x00", DIGEST)


def test_config_host():
    assert CONFIG.host == "tsa.test"
