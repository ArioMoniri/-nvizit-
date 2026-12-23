"""Unit tests that need no database."""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import enum
import uuid
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from onvizit_obs import SafeError
from onvizit_obs.metrics_catalog import load_catalog, uncatalogued_metrics
from prometheus_client import REGISTRY
from pydantic import BaseModel, ValidationError

from onvizit_api import app as app_module
from onvizit_api.anonymise import anonymise
from onvizit_api.auth import TokenValidator, bearer_token
from onvizit_api.booth_service import anonymise_obj, deterministic_readback, transcript_match
from onvizit_api.canonical import canonical_json, chain_hash, hash_obj, iso
from onvizit_api.config import Settings
from onvizit_api.crypto import LocalKeyProvider, OpenBaoKeyProvider, open_sealed, seal
from onvizit_api.engine_adapter import departments_list, item_id_of, to_plain, triage_of
from onvizit_api.ids import uuid7
from onvizit_api.inference import InferenceClient
from onvizit_api.signing import LocalEd25519Signer, OpenBaoTransitSigner, verify_ed25519
from onvizit_api.storage import FilesystemStorage, S3Storage
from tests.stubs import ISSUER_BASE, InferenceDouble, IssuerDouble, network

API_DIR = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- canonical / ids


def test_canonical_json_sorted_compact_utf8():
    assert canonical_json({"b": 1, "a": ["ğ", 1.5]}) == '{"a":["ğ",1.5],"b":1}'.encode()
    assert hash_obj({"a": 1}) == hash_obj({"a": 1})
    with pytest.raises(ValueError):
        canonical_json({"a": float("nan")})
    with pytest.raises(ValueError):
        canonical_json({1: "x"})
    assert chain_hash("0" * 64, {"x": 1}) != chain_hash("1" * 64, {"x": 1})


def test_uuid7_monotonic_version():
    a, b = uuid7(), uuid7()
    assert a.version == 7 and b.version == 7 and a.variant == uuid.RFC_4122
    assert a.int >> 80 <= b.int >> 80


# ---------------------------------------------------------------- crypto / signing


class TransitDouble:
    """Imitates hvac's ``client.secrets.transit`` with real keys (tests only)."""

    def __init__(self) -> None:
        self.secrets = self
        self.transit = self
        self._kek = LocalKeyProvider(b"t" * 32)
        self._sign = Ed25519PrivateKey.generate()

    def generate_data_key(self, name, key_type, mount_point):
        dk = asyncio.run(self._kek.generate_data_key())
        return {
            "data": {
                "plaintext": base64.b64encode(dk.plaintext).decode(),
                "ciphertext": dk.wrapped,
                "key_version": 3,
            }
        }

    def decrypt_data(self, name, ciphertext, mount_point):
        pt = asyncio.run(self._kek.unwrap(ciphertext, self._kek.key_id))
        return {"data": {"plaintext": base64.b64encode(pt).decode()}}

    def sign_data(self, name, hash_input, mount_point):
        sig = self._sign.sign(base64.b64decode(hash_input))
        return {"data": {"signature": f"vault:v2:{base64.b64encode(sig).decode()}"}}

    def read_key(self, name, mount_point):
        raw = self._sign.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        return {"data": {"keys": {"2": {"public_key": base64.b64encode(raw).decode()}}}}


async def test_local_envelope_roundtrip_and_aad():
    provider = LocalKeyProvider(b"k" * 32)
    sealed = await seal(provider, b"secret", b"aad-1")
    assert await open_sealed(provider, sealed, b"aad-1") == b"secret"
    with pytest.raises(Exception):  # noqa: B017 - cryptography raises InvalidTag
        await open_sealed(provider, sealed, b"aad-2")
    with pytest.raises(ValueError):
        LocalKeyProvider(b"short")


async def test_openbao_providers():
    client = TransitDouble()
    provider = OpenBaoKeyProvider(client, "onvizit-pii")
    sealed = await seal(provider, "Ayşe".encode(), b"a")
    assert sealed.key_id == "openbao:onvizit-pii:v3"
    assert (await open_sealed(provider, sealed, b"a")).decode() == "Ayşe"
    signer = OpenBaoTransitSigner(client, "onvizit-signing")
    sig, key_id = await signer.sign(b"doc")
    assert key_id == "openbao:onvizit-signing:v2"
    assert verify_ed25519(await signer.public_key(key_id), b"doc", sig)
    assert not verify_ed25519(await signer.public_key(key_id), b"other", sig)
    with pytest.raises(KeyError):
        await signer.public_key("openbao:other:v2")


async def test_local_signer():
    signer = LocalEd25519Signer(b"s" * 32)
    sig, key_id = await signer.sign(b"m")
    assert verify_ed25519(await signer.public_key(key_id), b"m", sig)
    assert len(base64.b64decode(signer.public_key_b64())) == 32
    with pytest.raises(KeyError):
        await signer.public_key("x")


# ---------------------------------------------------------------- storage


async def test_filesystem_storage(tmp_path):
    s = FilesystemStorage(tmp_path)
    await s.put("a/b.bin", b"x", "application/octet-stream")
    assert await s.get("a/b.bin") == b"x"
    await s.delete("a/b.bin")
    await s.delete("a/b.bin")  # missing is fine
    with pytest.raises(FileNotFoundError):
        await s.get("a/b.bin")
    for bad in ("../x", "/abs", "a//b", ""):
        with pytest.raises(ValueError):
            await s.put(bad, b"", "x")


class S3ClientDouble:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType, ServerSideEncryption):  # noqa: N803
        assert ServerSideEncryption == "AES256"
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):  # noqa: N803
        import io

        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def delete_object(self, Bucket, Key):  # noqa: N803
        self.objects.pop((Bucket, Key), None)


async def test_s3_storage():
    c = S3ClientDouble()
    s = S3Storage(c, "bucket")
    await s.put("k/1", b"data", "audio/webm")
    assert await s.get("k/1") == b"data"
    await s.delete("k/1")
    assert c.objects == {}


# ---------------------------------------------------------------- config / builders


PROD_DB = "postgresql+asyncpg://onvizit:generated@postgres:5432/onvizit"


def test_default_database_credentials_refused_outside_dev():
    """The built-in database URL (user and password ``onvizit``) is a dev convenience only."""
    for env in ("staging", "production"):
        with pytest.raises(ValidationError, match="ONVIZIT_DATABASE_URL"):
            Settings(env=env)
        assert Settings(env=env, database_url=PROD_DB).database_url == PROD_DB
    assert Settings(env="dev").database_url.endswith("@localhost:5432/onvizit")


def test_local_keys_refused_in_production():
    with pytest.raises(ValidationError):
        Settings(env="production", database_url=PROD_DB, vault_backend="local")
    with pytest.raises(ValidationError):
        Settings(env="production", database_url=PROD_DB, storage_backend="filesystem")
    s = Settings(env="production", database_url=PROD_DB)
    assert set(s.issuers) == {"booth", "ops", "staff"}
    assert s.research_available is False


def test_builders(tmp_path):
    s = Settings(
        env="test",
        vault_backend="local",
        local_kek_b64=base64.b64encode(b"k" * 32).decode(),
        local_signing_key_b64=base64.b64encode(b"s" * 32).decode(),
        storage_backend="filesystem",
        storage_root=str(tmp_path),
    )
    assert isinstance(app_module.build_key_provider(s), LocalKeyProvider)
    assert isinstance(app_module.build_signer(s), LocalEd25519Signer)
    assert isinstance(app_module.build_storage(s), FilesystemStorage)
    prod = Settings(
        env="production", database_url=PROD_DB, openbao_token="x", s3_endpoint_url="http://127.0.0.1:9"
    )
    assert isinstance(app_module.build_key_provider(prod), OpenBaoKeyProvider)
    assert isinstance(app_module.build_signer(prod), OpenBaoTransitSigner)
    assert isinstance(app_module.build_storage(prod), S3Storage)


# ---------------------------------------------------------------- anonymiser / text helpers


@pytest.mark.parametrize(
    "leak",
    [
        "Ayşe",
        "Yılmaz",
        "P-778899",
        "10000000146",
        "0532 123 45 67",
        "ayse@example.com",
        "12.03.1980",
        "1980-03-12",
        "12 Mart 1980",
        "Atatürk Mahallesi",
        "Gül Sokak No:5",
        "Doğum tarihim: 1980",
    ],
)
def test_anonymiser_removes_identifiers(leak):
    text = (
        "Benim adım Ayşe Yılmaz, protokol P-778899, TC 10000000146, tel 0532 123 45 67, "
        "ayse@example.com. 12.03.1980, 1980-03-12, 12 Mart 1980 doğumluyum. "
        "Atatürk Mahallesi Gül Sokak No:5. "
        "Doğum tarihim: 1980. İki gündür göğsümde ağrı var."
    )
    out = anonymise(text, ["Ayşe", "Yılmaz", "P-778899"])
    assert leak not in out
    assert "İki gündür göğsümde ağrı var" in out


def test_anonymise_obj_and_readback_helpers():
    assert anonymise_obj({"a": ["Ayşe"], "n": 1}, ["Ayşe"]) == {"a": ["[AD]"], "n": 1}
    summary = {
        "sections": [
            {
                "items": [
                    {"status": "answered", "label_tr": "Ağrı", "value_tr": "Var"},
                    {"status": "not_asked", "label_tr": "Ateş", "value_tr": None},
                ]
            }
        ]
    }
    assert deterministic_readback(summary) == "Ağrı: Var."
    assert transcript_match("Ağrı var", "ağrı VAR") == 1.0
    assert transcript_match("Ağrı var", "") == 0.0
    assert transcript_match("bir iki", "bir") == 0.5


# ---------------------------------------------------------------- engine adapter


class Color(enum.Enum):
    RED = "RED"


@dataclasses.dataclass
class Q:
    item_id: str
    tags: frozenset


class M(BaseModel):
    x: int


def test_to_plain_and_accessors():
    assert to_plain(
        {"c": Color.RED, "q": Q("a", frozenset({"b", "a"})), "m": M(x=1), "t": (1, 2), "o": object.__class__}
    ) == {
        "c": "RED",
        "q": {"item_id": "a", "tags": ["a", "b"]},
        "m": {"x": 1},
        "t": [1, 2],
        "o": "<class 'type'>",
    }
    assert item_id_of(None) is None and item_id_of("a") == "a" and item_id_of(Q("z", frozenset())) == "z"
    assert item_id_of({"item_id": None}) is None
    assert triage_of(None) == {"level": "GREEN", "rules_fired": [], "yellow_review": False}

    class Reg:
        def departments(self):
            return ["kbb", {"code": "kardiyoloji", "name_tr": "Kardiyoloji"}]

    assert departments_list(Reg()) == [
        {"code": "kardiyoloji", "name_tr": "Kardiyoloji", "names": {"en": None, "ar": None, "ru": None}},
        {"code": "kbb", "name_tr": "kbb", "names": {"en": None, "ar": None, "ru": None}},
    ]


# ---------------------------------------------------------------- auth


async def test_token_validation_paths():
    issuer = IssuerDouble()
    async with network(issuer, InferenceDouble()) as http:
        v = TokenValidator({"ops": f"{ISSUER_BASE}/ops"}, http)
        p = await v.validate(issuer.token("ops", "u1", ["platform_operator"], cred_id="k1"), "ops")
        assert p.sub == "u1" and "platform_operator" in p.roles and p.credential_id == "k1"
        assert p.assertion()["amr"] == ["pwd", "otp"]
        await v.validate(issuer.token("ops", "u1", ["platform_operator"]), "ops")
        assert issuer.jwks_hits == 1
        cases = [
            (issuer.token("ops", "u", [], exp_in=-120), "ops"),
            (issuer.token("ops", "u", [], issuer="https://evil/realms/ops"), "ops"),
            (issuer.token("ops", "u", []), "booth"),
            ("not-a-jwt", "ops"),
        ]
        for token, realm in cases:
            with pytest.raises(SafeError) as exc:
                await v.validate(token, realm)
            assert exc.value.status_code == 401
        with pytest.raises(SafeError):
            await v.validate(issuer.token("ops", "u", [], kid="unknown"), "ops")
        issuer.available = False
        v2 = TokenValidator({"ops": f"{ISSUER_BASE}/ops"}, http)
        with pytest.raises(SafeError) as exc:
            await v2.validate(issuer.token("ops", "u", []), "ops")
        assert exc.value.status_code == 503
    with pytest.raises(SafeError):
        bearer_token("Basic abc")
    assert bearer_token("Bearer  tok ") == "tok"


async def test_resource_access_roles_and_alg_none():
    import jwt as pyjwt

    issuer = IssuerDouble()
    async with network(issuer, InferenceDouble()) as http:
        v = TokenValidator({"ops": f"{ISSUER_BASE}/ops"}, http)
        none_token = pyjwt.encode({"sub": "u"}, key=None, algorithm="none")
        with pytest.raises(SafeError):
            await v.validate(none_token, "ops")
        import time

        claims = {
            "iss": f"{ISSUER_BASE}/ops",
            "sub": "s",
            "iat": int(time.time()),
            "exp": int(time.time()) + 60,
            "resource_access": {"onvizit": {"roles": ["auditor"]}},
            "amr": "pwd",
        }
        token = pyjwt.encode(claims, issuer.key, algorithm="RS256", headers={"kid": issuer.kid})
        p = await v.validate(token, "ops")
        assert "auditor" in p.roles and p.amr == ("pwd",)


# ---------------------------------------------------------------- inference client


async def test_inference_client_outcomes():
    inf = InferenceDouble()
    async with network(IssuerDouble(), inf) as http:
        c = InferenceClient("http://inference.test", "tok", http, rank_deadline_ms=300)
        ok = await c.rank(uuid.uuid4(), ["a", "b"], {})
        assert ok.ok and ok.body["item_id"] == "b" and ok.remote_run
        sent = inf.headers[-1]
        assert sent["x-onvizit-actor-role"] == "api" and sent["authorization"] == "Bearer tok"
        assert inf.calls[-1][1]["ai_processing_cross_border"] is True
        inf.rank_delay_s = 1.0
        slow = await c.rank(uuid.uuid4(), ["a"], {})
        assert not slow.ok and slow.outcome == "deadline" and slow.latency_ms < 900
        inf.rank_delay_s, inf.rank_status = 0.0, 504
        assert (await c.rank(uuid.uuid4(), ["a"], {})).outcome == "deadline"
        inf.rank_status = 503
        assert (await c.rank(uuid.uuid4(), ["a"], {})).outcome == "http_5xx"
        bad = await c.call("x", "/internal/unknown", {}, 300, {})
        assert bad.outcome == "http_4xx"

    async def raising(request):
        raise httpx.ConnectError("down")

    async def listy(request):
        return httpx.Response(200, json=["x"])

    async def bad_run(request):
        return httpx.Response(200, json={"run_id": "nope", "item_id": "a"})

    for handler, outcome in ((raising, "error"), (listy, "invalid_body"), (bad_run, "ok")):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            res = await InferenceClient("http://i", "t", http).rank(uuid.uuid4(), ["a"], {})
            assert res.outcome == outcome


# ---------------------------------------------------------------- metrics catalogue


def test_every_emitted_metric_is_listed_in_metrics_used():
    import onvizit_api.metrics  # noqa: F401

    assert uncatalogued_metrics(REGISTRY, load_catalog(API_DIR / "metrics_used.yaml")) == []


def test_metrics_listed_in_root_catalogue_when_present():
    root = API_DIR.parents[1] / "metrics_catalog.yaml"
    if not root.is_file():
        pytest.skip("root metrics_catalog.yaml not present yet (owned by infra)")
    missing = uncatalogued_metrics(REGISTRY, load_catalog(root))
    assert missing == [], f"merge services/api/metrics_used.yaml into the root catalogue: {missing}"


def test_iso_format():
    from datetime import UTC, datetime

    assert iso(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)) == "2026-01-02T03:04:05Z"


# ---------------------------------------------------------------- Keycloak admin credential lookup


async def test_keycloak_resolver_edges():
    from onvizit_api.keycloak_admin import CredentialLookupError, KeycloakCredentialResolver, split_issuer

    assert split_issuer("https://kc.test/realms/ops/") == ("https://kc.test", "ops")
    with pytest.raises(ValueError):
        split_issuer("https://kc.test/ops")
    issuer = IssuerDouble()
    async with network(issuer, InferenceDouble()) as http:
        r = KeycloakCredentialResolver(f"{ISSUER_BASE}/ops", "", "", http)
        assert not r.configured
        r = KeycloakCredentialResolver(f"{ISSUER_BASE}/ops", "c", "wrong", http)
        with pytest.raises(CredentialLookupError):
            await r.resolve("u", None)
        r = KeycloakCredentialResolver(f"{ISSUER_BASE}/ops", "c", "kc-secret", http)
        assert await r.resolve("u", None) is None
        issuer.webauthn["u"] = ["k1"]
        found = await r.resolve("u", None)
        assert found is not None and (found.credential_id, found.source) == ("k1", "only_credential")
        sid = issuer.login("u", "k2")
        found = await r.resolve("u", sid)
        assert found is not None and (found.credential_id, found.source) == ("k2", "login_event")
        r._token = "stale"  # expired admin token: one retry with a fresh token
        assert (await r.resolve("u", sid)).credential_id == "k2"

    calls = {"n": 0}

    async def odd(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        if request.url.path.endswith("/credentials"):
            return httpx.Response(
                200, json=[{"type": "webauthn", "credentialData": "{not json"}, {"type": "webauthn"}]
            )
        return httpx.Response(401)

    async with httpx.AsyncClient(transport=httpx.MockTransport(odd)) as http:
        r = KeycloakCredentialResolver("https://kc.test/realms/ops", "c", "s", http)
        assert await r.resolve("u", None) is None
        with pytest.raises(CredentialLookupError):
            await r.resolve("u", "sid")

    async def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as http:
        with pytest.raises(CredentialLookupError):
            await KeycloakCredentialResolver("https://kc.test/realms/ops", "c", "s", http).resolve("u", "x")


def test_anonymise_folds_turkish_diacritics_and_respects_word_boundaries():
    """Review finding 8."""
    from onvizit_api.anonymise import anonymise, fold_tr

    assert fold_tr("İĞNE ılık ŞÇÖÜ") == "igne ilik scou"
    assert len(fold_tr("İstanbul")) == len("İstanbul")
    out = anonymise("adim ayse celik, AYŞE ÇELİK geldi", ["Ayşe", "Çelik", "P-1"])
    assert "ayse" not in out.lower() and "celik" not in out.lower() and "AYŞE" not in out
    assert out.count("[AD]") == 4
    # short identifiers never corrupt clinical words
    text = "Alışkanlık yok, kalbim çarpıyor, Ali geldi; canım yanıyor."
    out = anonymise(text, ["Ali", "Can", "Al"])
    assert out == "Alışkanlık yok, kalbim çarpıyor, [AD] geldi; canım yanıyor."


def test_departments_sorted_by_turkish_name_with_genel_last() -> None:
    from onvizit_api.engine_adapter import departments_list

    class Reg:
        def departments(self):
            names = {
                "genel": "Genel", "uroloji": "Üroloji", "goz": "Göz Hastalıkları", "cocuk": "Çocuk Sağlığı",
                "dis": "Diş Hekimliği", "ic": "İç", "gogus": "Göğüs Hastalıkları", "cerrahi": "Cerrahi",
                "genel_cerrahi": "Genel Cerrahi",
            }  # fmt: skip
            return [{"code": c, "name_tr": n} for c, n in names.items()]

    assert [d["name_tr"] for d in departments_list(Reg())] == [
        "Cerrahi", "Çocuk Sağlığı", "Diş Hekimliği", "Genel Cerrahi", "Göğüs Hastalıkları",
        "Göz Hastalıkları", "İç", "Üroloji", "Genel",
    ]  # fmt: skip


# ---------------------------------------------------------------- R4-M1: a not_understood keeps the question


def _loaded(*events: tuple[str, dict]) -> object:
    from datetime import UTC, datetime

    from onvizit_api.booth_service import Loaded
    from onvizit_api.eventstore import StoredEvent

    sid = uuid.uuid4()
    at = datetime(2026, 12, 11, tzinfo=UTC)
    stored = [StoredEvent(sid, n, t, p, at, "", "") for n, (t, p) in enumerate(events, 1)]
    return Loaded(sid, stored, {"eligible": ["current_medicines", "allergies"]})


def test_a_not_understood_answer_keeps_the_presented_question_outstanding():
    """Sim review r4 (R4-M1): ``not_understood`` is no answer; the item stays presented, so the next
    state asks it again with its signed clarify text (never a new pick by the ranker)."""
    shown = ("question_presented", {"item_id": "current_medicines"})
    nu = ("answer_recorded", {"item_id": "current_medicines", "value": "not_understood"})
    no = ("answer_recorded", {"item_id": "current_medicines", "value": "no"})
    assert _loaded(shown).outstanding_question() == "current_medicines"
    assert _loaded(shown, nu).outstanding_question() == "current_medicines"
    assert _loaded(shown, nu, nu).outstanding_question() == "current_medicines"
    assert _loaded(shown, nu, no).outstanding_question() is None


def test_a_short_numbered_identifier_never_masks_a_clinical_number() -> None:
    """Kit 3e (T1-VERIFY): every field of the appointment service's answer is a known identifier, so a short
    one ("2", "B1", "14": a queue, room or slot number) masked the patient's "2 gündür" in the row's öykü. A
    numbered identifier of fewer than four characters identifies no one and is masked nowhere; a protocol
    number still is, and a phone number and an e-mail address are masked by their shape."""
    from onvizit_api.anonymise import MIN_NUMBERED_ID, PLACEHOLDERS, scrub_for_record

    assert MIN_NUMBERED_ID == 4
    note = (
        "Şikâyeti 2 gündür var. Günde 14 kez. B1 vitamini. Protokol 4815162, randevu DK1234."
        " Tel 0532 123 45 67, ornek@example.com."
    )
    out = scrub_for_record(note, ["Ayşe", "2", "14", "B1", "4815162", "DK1234"])
    assert "Şikâyeti 2 gündür" in out and "Günde 14 kez" in out and "B1 vitamini" in out
    assert "4815162" not in out and "DK1234" not in out
    assert "0532" not in out and "example.com" not in out
    assert out.count(PLACEHOLDERS["id"]) >= 4
