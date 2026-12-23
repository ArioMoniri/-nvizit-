"""Kit 3f gate: the end-to-end pod smoke.

The pod as the hospital runs it, in one process: the booth's static export served by the booth gateway
(``services/gateway``), which hands every ``/api/v1/**`` call to the api in the on-prem profile (real engine,
signed packs, Postgres), which calls the real inference service (``services/inference``) for every model
lane and for speech. Only the edges are fakes: the model server answers every request after
``ONVIZIT_SMOKE_LANE_S`` seconds (20 s by default: a model that thinks too long) and the hospital's
text-to-speech endpoint answers with a short MP3.

Seven visits walk the booth's own routes, through the gateway, as a patient would:

1. chest pain told in the story, with a cold sweat (kardiyoloji): red;
2. bleeding in pregnancy, the only red flag (kadın doğum): red;
3. a toddler who is dry (pediatri, a parent answers): red;
4. an elderly fall, unable to bear weight on the hip (ortopedi): red once revision 33's rule is signed on
   the line, non-red before; the signed fracture line for staff in the row either way;
5. back pain with leg numbness (ortopedi): non-red, the cauda equina red flags asked;
6. a penicillin allergy told in the story, Largopen (amoxicillin) taken (dahiliye): the medicine question is
   asked and the staff-only penicillin-group check is in the row;
7. a sore throat (dahiliye): non-red.

Checks, each named with the kit item that owns it (the message of a failure lists them):

- the red outcome of each visit is right in the pre-visit row and the session projection (on the pod red is
  recorded, not shown: flow 2, onprem-v1 section 3.1; kit 3e safety);
- no fact is confirmed twice: a told check, an inline "Yani …, doğru mu?" and the end check together
  confirm one fact at most once (K3F-ONECONF, owner decision 203);
- every line the patient is shown has its voice: a clip, or a live line of the pod's speech service that
  the booth can fetch (K3F-VOICE / K3F-VIDA); a told confirmation is spoken by Vida (decision 202);
- an answer sent for a question no longer on screen is refused, never applied (K3F-VOICEKEY / K3F-FLOW);
- no question is asked twice in a visit (K3F-FLOW);
- every patient wait (one booth request, or the story's wait) is under 4 s with the slow model (K3E-CAP,
  the 3.5 s cap); the end check under 7 s (decision 207); the reading of the opening story is logged only
  (decision 159);
- the signed "Doktor dikkatine" lines are in the row the hospital reads (K3E-STAFFLINES, Medical
  Directorate ruling).

The static export: ``scripts/ci/pod_smoke.sh`` builds it and points ``ONVIZIT_SMOKE_WEB`` at it; without
it the checks of the export are skipped and the visits are served next to a stand-in page. Every identity
is generated at run time.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import Pod, PodInference, case, safe_value

#: The kit 3f gate runs it (scripts/ci/pod_smoke.sh sets ONVIZIT_POD_SMOKE=1): with the 20 s model it takes
#: several minutes, too long for every api shard.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("ONVIZIT_POD_SMOKE"), reason="kit 3f gate: scripts/ci/pod_smoke.sh"
    ),
]

REPO = Path(__file__).resolve().parents[3]
LANE_S = float(os.environ.get("ONVIZIT_SMOKE_LANE_S", "20"))
WAIT_CAP_S = float(os.environ.get("ONVIZIT_SMOKE_WAIT_CAP_S", "4.0"))
#: Waits with their own bar. The end check (decision 207): a 6 s cap before the story screen, the template
#: text as the fallback, so under 7 s; the same for an answer that ends the questions on the story
#: screen. The story reading after the opening story (decision 159: the booth
#: waits for it) has none here: it is logged (``narrative_s`` in the report; 2-4 s on the pod with thinking
#: off).
CAPS = {"POST confirmations": 7.0, "POST narrative": None, "answers (to the story)": 7.0}


def cap_of(label: str) -> float | None:
    return CAPS.get(label, WAIT_CAP_S)


def over_cap(waits: list[tuple[str, float]]) -> list[tuple[str, float]]:
    return [(label, round(t, 2)) for label, t in waits if (c := cap_of(label)) is not None and t >= c]


STORY_WAIT_LIMIT_S = 90.0
WEB = os.environ.get("ONVIZIT_SMOKE_WEB", "")
MODEL_URL = "http://model.pod.test/v1"
TTS_URL = "http://tts.pod.test/v1/audio/speech"
API_STUB = "http://api.pod.test:8000"
VOICES = {"voices": [{"name": "kadin-1", "gender": "female"}, {"name": "erkek-1", "gender": "male"}]}
MP3 = b"ID3\x04\x00" + b"\x00" * 128
TOKEN = "inf"  # what tests.conftest.make_settings gives the api to present to the inference service
STAND_IN_MODEL = "pod-smoke-model"
#: Inference paths the api calls that the real inference service answers in this smoke.
REAL_PATHS = ("/internal/", "/tts", "/clips/")


# ── the edges: a slow model server and the hospital's speech endpoint ───────────────────────────────────


def minimal(schema: Any, defs: dict[str, Any] | None = None) -> Any:
    """The smallest value a JSON schema accepts (what a model that has little to say answers)."""
    if not isinstance(schema, dict):
        return None
    defs = defs if defs is not None else schema.get("$defs") or schema.get("definitions") or {}
    if "$ref" in schema:
        return minimal(defs.get(schema["$ref"].rsplit("/", 1)[-1], {}), defs)
    for key in ("anyOf", "oneOf"):
        if schema.get(key):
            options = schema[key]
            plain = [o for o in options if isinstance(o, dict) and o.get("type") == "null"]
            return None if plain else minimal(options[0], defs)
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = "null" if "null" in kind else kind[0]
    if kind == "object" or "properties" in schema:
        props = schema.get("properties") or {}
        return {k: minimal(props.get(k, {}), defs) for k in schema.get("required") or []}
    if kind == "array":
        n = int(schema.get("minItems") or 0)
        return [minimal(schema.get("items") or {}, defs) for _ in range(n)]
    if kind == "string":
        return "x" * int(schema.get("minLength") or 0)
    if kind in ("integer", "number"):
        return schema.get("minimum", 0)
    if kind == "boolean":
        return False
    return None


@dataclass
class SlowModel:
    """An OpenAI-compatible model server that answers every request after ``delay_s``."""

    delay_s: float
    requests: int = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        await asyncio.sleep(self.delay_s)
        body = json.loads(request.content or b"{}")
        fmt = body.get("response_format") or {}
        schema = (fmt.get("json_schema") or {}).get("schema") or {}
        content = json.dumps(minimal(schema) if schema else {})
        choice = {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
        return httpx.Response(200, json={"id": "c", "model": STAND_IN_MODEL, "choices": [choice]})


CTL_SECRETS = {
    "ONVIZIT_DATABASE_PASSWORD": "db-pass-smoke",
    "ONVIZIT_INTERNAL_TOKEN_API": TOKEN,
    "ONVIZIT_INTERNAL_TOKEN_INFERENCE": "out",
}


def fake_audio(key: str) -> bytes:
    return b"ID3\x04\x00" + bytes.fromhex(key) * 4


@dataclass
class Installed:
    """A pod tree as ``onvizitctl`` leaves it: the release's clips imported as a media pack, then an
    upgrade to a release built for the same clip manifest, run without ``--media``."""

    api_env: dict[str, str]
    inference_env: dict[str, str]
    clips: dict[str, bytes]


def installed_pod(tmp_path: Path) -> Installed:
    import hashlib
    import io
    import tarfile

    from onvizit_ctl import config as ctl_config
    from onvizit_ctl import media

    def sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    prefix = tmp_path / "pod"
    text = (REPO / "config" / "onvizit.example.toml").read_text(encoding="utf-8")
    path = prefix / "etc" / "onvizit.toml"
    path.parent.mkdir(parents=True)
    path.write_text(text.replace('prefix = "/opt/onvizit"', f'prefix = "{prefix}"'), encoding="utf-8")
    for folder in ("var/run", "var/log", "var/objects", "web/patient", "web/admin", "media"):
        (prefix / folder).mkdir(parents=True, exist_ok=True)
    cfg = ctl_config.load(path)
    shipped = json.loads((REPO / "content" / "clips" / "manifest.json").read_text(encoding="utf-8"))
    clips = {key: fake_audio(key) for key in shipped}
    manifest = {
        key: {
            **entry,
            "object_key": f"{key}.mp3",
            "bytes": len(clips[key]),
            "audio_sha256": sha(clips[key]),
            "master": None,
        }
        for key, entry in shipped.items()
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True).encode()
    files = {"clips-manifest.json": manifest_bytes, **{f"clips/{k}.mp3": v for k, v in clips.items()}}
    info = {"schema": 1, "clip_manifest_sha256": sha(manifest_bytes), "line_videos_sha256": ""}
    files["MEDIA.json"] = json.dumps({**info, "clips": len(clips), "videos": 0, "masters": 0}).encode()
    files["SHA256SUMS"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as archive:
        for name, body in files.items():
            member = tarfile.TarInfo(f"onvizit-media-{sha(manifest_bytes)[:12]}/{name}")
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))

    def release(name: str) -> None:
        folder = prefix / "releases" / name
        folder.mkdir(parents=True)
        (folder / "BUNDLE.json").write_text(json.dumps({"clip_manifest_sha256": sha(manifest_bytes)}))
        current = prefix / "current"
        if current.is_symlink() or current.exists():
            current.unlink()
        current.symlink_to(folder)

    release("1")
    media.import_pack(cfg, io.BytesIO(out.getvalue()))
    release("2")  # the upgrade, without --media: the imported pack stays in place
    assert media.active(cfg) is not None, "the imported media is not active after the upgrade"
    return Installed(
        ctl_config.render_env(cfg, "api", CTL_SECRETS),
        ctl_config.render_env(cfg, "inference", CTL_SECRETS),
        clips,
    )


def inference_service(tmp_path: Path, env: dict[str, str], monkeypatch: Any) -> Any:
    """The inference service with the settings ``onvizitctl`` gives it; only the model server, the speech
    endpoint and the address of the api are the smoke's."""
    import dataclasses

    from onvizit_inference.app import create_app as inference_app
    from onvizit_inference.config import load_settings

    with monkeypatch.context() as m:
        for key in [k for k in os.environ if k.startswith("ONVIZIT_")]:
            m.delenv(key)
        for key, value in env.items():
            m.setenv(key, value)
        loaded = load_settings()
    settings = dataclasses.replace(
        loaded,
        api_base_url=API_STUB,
        internal_token="out",
        internal_tokens={"api": TOKEN},
        llm_base_url=MODEL_URL,
        llm_api_key="",
        llm_model=STAND_IN_MODEL,
        llm_provider="openai_compatible",
        llm_retries=0,
        elevenlabs_api_key="",
        tts_adapter="http",
        tts_url=TTS_URL,
        tts_wire="audio_speech",
        gpu_state_path=str(tmp_path / "gpu-state.json"),
    )
    return inference_app(settings, run_gpu_loop=False)  # the real spoken-Turkish normaliser


class PodLanes(PodInference):
    """The api's inference client goes to the real inference service for every lane and for speech."""

    service: Any = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if self.service is not None and path.startswith(REAL_PATHS):
            if path.startswith("/internal/"):
                self.calls.append((path, json.loads(request.content or b"{}") if request.content else {}))
            transport = httpx.ASGITransport(app=self.service)
            async with httpx.AsyncClient(transport=transport, base_url="http://inference.test") as c:
                return await c.request(
                    request.method,
                    request.url.path,
                    params=request.url.params,
                    content=request.content,
                    headers={k: v for k, v in request.headers.items() if k.lower() != "host"},
                    timeout=None,
                )
        return await super().handle(request)


# ── the booth gateway in front of the api ─────────────────────────────────────────────────────────────────


def stand_in_web(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.html").write_text("<!doctype html><title>kabin</title>", encoding="utf-8")
    (root / "runtime-config.json").write_text('{"api_base": "", "api_port": null}', encoding="utf-8")
    (root / "csp.json").write_text('{"script-src": [], "style-src": []}', encoding="utf-8")
    return root


@asynccontextmanager
async def booth_gateway(pod: Pod, web_root: Path) -> AsyncIterator[httpx.AsyncClient]:
    from onvizit_gateway.app import create_app as gateway_app
    from onvizit_gateway.config import GatewaySettings

    from tests.conftest import DrainingTransport

    settings = GatewaySettings(panel="booth", scheme="https", port=8443, web_root=web_root)
    upstream = DrainingTransport(pod.app, pod.inference)
    gateway = gateway_app(settings, upstream_transport=upstream)
    inner = gateway.app  # the Starlette app inside the envelope: its lifespan opens the api client
    async with inner.router.lifespan_context(inner):
        transport = httpx.ASGITransport(app=gateway, client=("127.0.0.1", 50000))
        async with httpx.AsyncClient(transport=transport, base_url="https://booth.pod.test") as client:
            yield client


# ── the six visits ───────────────────────────────────────────────────────────────────────────────────────


def _signed_red_rule(department: str, rule_id: str) -> bool:
    from onvizit_protocols import PackRegistry

    from tests.pod import PACKS

    return any(r.id == rule_id for r in PackRegistry.load(PACKS).pack(department).red_rules)


def _signed_staff_line(department: str, line_id: str | None) -> str | None:
    """The signed text of a pack staff line (``line_tr``)."""
    from onvizit_protocols import PackRegistry

    from tests.pod import PACKS

    lines = PackRegistry.load(PACKS).pack(department).staff_lines
    return next((x.line_tr for x in lines if x.id == line_id), None)


HIP_FALL_RED = _signed_red_rule("ortopedi", "r_fall_hip_cannot_bear")


@dataclass(frozen=True)
class Visit:
    name: str
    department: str
    age: int
    sex: str
    story: str
    red: bool
    #: Items the patient says "Evet" to, typed (read by the booth's reader).
    yes: frozenset[str] = frozenset()
    #: Items the patient taps a given value for.
    values: dict[str, Any] = field(default_factory=dict)
    #: Items that must be asked (red flags of the complaint).
    must_ask: frozenset[str] = frozenset()
    #: List answers the patient confirms: item -> (words, entries as the booth sends them).
    lists: dict[str, tuple[str, list[dict[str, Any]]]] = field(default_factory=dict)
    #: A staff-only text the row must carry (a medicine check of the signed lexicon).
    row_text: str | None = None
    #: A signed staff line (its rule id, or its text) the row's ``_onvizit.staff_lines`` must carry.
    staff_line: str | None = None


ALL_VISITS = [
    Visit(
        "chest_pain_told",
        "kardiyoloji",
        58,
        "M",
        "Yarım saattir göğsümde baskı tarzında bir ağrı var, sol koluma yayılıyor, soğuk soğuk terliyorum.",
        red=True,
        yes=frozenset({"cp_cold_sweat", "chest_pain_present", "pain_present"}),
    ),
    Visit(
        "pregnancy_bleeding",
        "kadin_dogum",
        29,
        "F",
        "Sekiz haftalık hamileyim, sabahtan beri kanamam var.",
        red=True,
        yes=frozenset({"preg_vaginal_bleeding"}),
        values={"pregnancy": "yes", "pregnancy_confirmed": "yes", "gestation_weeks": 8},
    ),
    Visit(
        "child_dehydration",
        "pediatri",
        2,
        "M",
        "İki gündür kusuyor ve ishali var, hiç su içmiyor, ağlayınca gözyaşı gelmiyor, çok az çiş yapıyor.",
        red=True,
        yes=frozenset({"child_dehydration", "child_dry_mouth"}),
    ),
    Visit(
        "elderly_fall_no_weight",
        "ortopedi",
        82,
        "F",
        "Dün evde düştüm, sağ kalçam çok ağrıyor, üstüne hiç basamıyorum.",
        # Revision 33 (decision 160, ported with revision 38): a fall with hip pain and no weight bearing is
        # RED by its own signed rule; before the port it is non-red with the staff line.
        red=HIP_FALL_RED,
        values={"recent_injury": "yes", "pain_location": "hip", "cannot_bear_weight": "hic"},
        staff_line="d_fall_hip_no_weight",
    ),
    Visit(
        "back_pain_leg_numbness",
        "ortopedi",
        45,
        "M",
        "Bir haftadır belim ağrıyor, sol bacağımda uyuşma var.",
        red=False,
        values={"leg_numbness": "yes"},
        must_ask=frozenset({"saddle_anaesthesia", "bladder_bowel_change"}),
    ),
    Visit(
        "drug_allergy_penicillin",
        "dahiliye",
        41,
        "F",
        "Üç gündür boğazım ağrıyor, penisilin alerjim var.",
        red=False,
        values={"current_medicines": "yes", "allergies": "yes"},
        lists={
            "medicine_list": (
                "Largopen",
                [
                    {
                        "said": "Largopen",
                        "name": "Largopen",
                        "ingredient": "amoksisilin",
                        "decision": "confirmed",
                    }
                ],
            ),
            "allergy_list": (
                "penisilin",
                [
                    {
                        "said": "penisilin",
                        "name": "penisilin",
                        "ingredient": "penisilin",
                        "decision": "confirmed",
                    }
                ],
            ),
        },
        # The allergen named in the story never fills the medicine list (kit 3e P0, K3E-ALLERGEN).
        # The penicillin-group clash (signed staff_checks) opens the current-reaction red flag.
        must_ask=frozenset({"current_medicines", "medicine_list", "allergy_drug_reaction"}),
        row_text="penisilin grubu alerjisi bildirildi",
    ),
    Visit(
        "sore_throat_non_red",
        "dahiliye",
        34,
        "F",
        "Üç gündür boğazım ağrıyor, biraz da öksürüğüm var.",
        red=False,
    ),
]


#: ``ONVIZIT_SMOKE_VISITS=name,name``: walk only these (to look into one failure); the gate walks all six.
_ONLY = {n for n in os.environ.get("ONVIZIT_SMOKE_VISITS", "").split(",") if n}
VISITS = [v for v in ALL_VISITS if not _ONLY or v.name in _ONLY]


@dataclass
class Walk:
    """What one visit showed and how long each wait took."""

    visit: Visit
    sid: str | None = None
    asked: list[str] = field(default_factory=list)
    #: Each confirmation of a fact the patient was shown: (item id, how).
    confirmations: list[tuple[str, str]] = field(default_factory=list)
    #: Every line shown (text, clip address or None, told confirmation).
    lines: list[tuple[str, str | None, bool]] = field(default_factory=list)
    waits: list[tuple[str, float]] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    red_seen: bool = False
    #: The screens shown, in order (``*`` marks a screen that carried the RED script).
    screens: list[str] = field(default_factory=list)
    #: Each "Evet" the patient typed: (item, value sent, status, screen after, RED in that state).
    said_yes: list[tuple[str, Any, int, str, bool]] = field(default_factory=list)
    end: str = ""
    errors: list[str] = field(default_factory=list)


class Booth:
    """The booth's calls, through the gateway, each timed."""

    def __init__(self, client: httpx.AsyncClient, walk: Walk) -> None:
        self.client, self.walk = client, walk

    async def call(
        self, method: str, path: str, body: Any = None, label: str | None = None
    ) -> httpx.Response:
        t0 = time.monotonic()
        r = await self.client.request(method, "/api/v1" + path, json=body)
        self.walk.waits.append((label or f"{method} {path.split('/')[-1] or path}", time.monotonic() - t0))
        return r


def _line(state: dict[str, Any], walk: Walk) -> None:
    q = state.get("question")
    if isinstance(q, dict) and state.get("screen") in ("question", "red_core"):
        told = bool(q.get("told")) and bool(str(q.get("confirm_tr") or "").strip())
        text = q.get("confirm_tr") if told else q.get("text_tr")
        if isinstance(text, str) and text:
            walk.lines.append((text, None if told else q.get("clip_url"), told))
    red = state.get("red")
    if isinstance(red, dict):
        walk.red_seen = True
        text = red.get("text") or red.get("text_tr")
        if isinstance(text, str) and text:
            walk.lines.append((text, None, False))
    narrative = state.get("narrative") or {}
    follow = (narrative.get("follow_prompt") or {}).get("text_tr")
    if isinstance(follow, str) and follow:
        walk.lines.append((follow, None, False))
    utterance = state.get("utterance") or {}
    said = utterance.get("text_tr") or utterance.get("text")
    if isinstance(said, str) and said:
        walk.lines.append((said, None, False))


async def _reply(booth: Booth, sid: str, q: dict[str, Any], walk: Walk, n: int) -> dict[str, Any]:
    visit = walk.visit
    item = q["item_id"]
    body: dict[str, Any] = {"item_id": item, "mode": "typed", "client_ts": f"t{n}"}
    if item in visit.lists:
        words, entries = visit.lists[item]
        body |= {"value": words, "text": words, "entries": entries}
    elif item in visit.values:
        body["value"] = visit.values[item]
    elif item in visit.yes:
        check = bool(q.get("told")) and bool(str(q.get("confirm_tr") or "").strip())
        r = await booth.call(
            "POST",
            f"/sessions/{sid}/answers/{item}/interpret",
            {"text": "Evet", "check_shown": check},
            "interpret",
        )
        assert r.status_code == 200, r.text
        cands = r.json().get("candidates") or []
        first = cands[0] if cands else {"code": "yes"}
        if first.get("confirm_explicitly"):
            walk.confirmations.append((item, "readback"))  # the booth asks "Yani …, doğru mu?"
        body |= {"value": first.get("code") if first.get("value") is None else first["value"], "text": "Evet"}
    else:
        body["value"] = safe_value(q)
    return body


async def walk_visit(client: httpx.AsyncClient, pod: Pod, tc: str, visit: Visit) -> Walk:
    walk = Walk(visit)
    booth = Booth(client, walk)
    r = await booth.call("POST", "/booth/lookup", {"tc": tc})
    assert r.status_code == 200, r.text
    found = r.json()
    start = {
        "lookup_id": found["lookup_id"],
        "choice_id": found["appointments"][0]["choice_id"],
        "confirmed": True,
        "language": "tr",
        "mode": "typed",
    }
    r = await booth.call("POST", "/booth/sessions", start)
    assert r.status_code == 201, r.text
    sid = walk.sid = r.json()["session_id"]
    state: dict[str, Any] = r.json()["state"]
    s = f"/sessions/{sid}"
    told = False
    probed = False
    for n in range(300):
        _line(state, walk)
        screen = state.get("screen")
        mark = f"{screen}{'*' if isinstance(state.get('red'), dict) else ''}"
        if not walk.screens or walk.screens[-1] != mark:
            walk.screens.append(mark)
        if (state.get("answerer") or {}).get("required"):
            r = await booth.call("POST", f"{s}/answerer", {"answerer": "parent", "reason": "start"})
        elif screen == "consent":
            scopes = ["health_data_processing", "ai_processing_cross_border"]
            body = {
                "terms_version": "kvkk-2026-01",
                "scopes": scopes,
                "text_sha256": dict.fromkeys(scopes, "a" * 64),
            }
            r = await booth.call("POST", f"{s}/consent", body)
        elif screen == "narrative":
            body = {"done": True, "source": "typed"} if told else {"text": visit.story, "source": "typed"}
            told = True
            r = await booth.call("POST", f"{s}/narrative", body)
        elif screen == "confirm":
            pending = state.get("pending_confirmations") or []
            walk.confirmations += [(str(f.get("item_id") or f.get("fact_id")), "end_check") for f in pending]
            decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in pending]
            r = await booth.call("POST", f"{s}/confirmations", {"decisions": decisions})
        elif screen in ("question", "red_core") and isinstance(state.get("question"), dict):
            q = state["question"]
            if q.get("told") and str(q.get("confirm_tr") or "").strip():
                walk.confirmations.append((q["item_id"], "told_check"))
            walk.asked.append(q["item_id"])
            body = await _reply(booth, sid, q, walk, n)
            r = await booth.call("POST", f"{s}/answers", body, "answers")
            after = r.json() if r.status_code == 200 else {}
            if after.get("screen") == "story" or (after.get("question") or {}).get("item_id") == "dq-1":
                # Decision 207: the request that ends the questions (to the story read-back, where the
                # closing question "dq-1" is shown) waits for the note and story at most
                # model.summary_budget_ms, whichever route it is (an answer after the end check's extra
                # questions, as the allergy clash's), so it has the end check's bar.
                label, took = booth.walk.waits[-1]
                booth.walk.waits[-1] = ("answers (to the story)", took)
            if q["item_id"] in visit.yes:
                after_state = r.json() if r.status_code == 200 else {}
                walk.said_yes.append(
                    (
                        q["item_id"],
                        body.get("value"),
                        r.status_code,
                        str(after_state.get("screen")),
                        isinstance(after_state.get("red"), dict),
                    )
                )
            if r.status_code == 200 and not probed:
                after = r.json().get("question") or {}
                if after.get("item_id") and after["item_id"] != q["item_id"]:
                    probed = True
                    # A late reply (a slow speech final, a key press) for the question just answered.
                    other = "yes" if body.get("value") == "no" else "no"
                    late = {**body, "value": other, "client_ts": f"late{n}"}
                    stale = await booth.call("POST", f"{s}/answers", late, "answers(stale)")
                    if stale.status_code < 400:
                        walk.stale.append(f"{q['item_id']} applied after {after['item_id']} showed")
                        r = stale
        elif screen == "story":
            t0 = time.monotonic()
            while True:
                r = await booth.call("GET", f"{s}/story", label="story")
                if r.status_code == 200 or time.monotonic() - t0 > STORY_WAIT_LIMIT_S:
                    break
                await asyncio.sleep(0.5)
            walk.waits.append(("story (total)", time.monotonic() - t0))
            if r.status_code != 200:
                walk.end = f"story:{r.status_code}"
                break
            story = r.json()
            r = await booth.call(
                "POST", f"{s}/story/decision", {"decision": "approved", "story_sha256": story["story_sha256"]}
            )
        elif screen == "research":
            r = await booth.call("POST", f"{s}/research", {"consent": False})
        elif screen in ("red", "done"):
            walk.end = screen
            break
        else:
            r = await booth.call("GET", f"{s}/state")
        if r.status_code not in (200, 201):
            walk.end = f"{screen}:{r.status_code}:{r.text[:160]}"
            break
        state = r.json()
    else:
        walk.end = "too_many_steps"
    return walk


async def speak_every_line(
    client: httpx.AsyncClient, walk: Walk, clips: dict[str, bytes]
) -> tuple[list[tuple[str, str]], int]:
    """Each line's voice as the booth gets it: its pre-rendered clip, else a live line of the pod's speech
    service. ``(owner, problem)`` of each line without sound, and how many lines played a shipped clip."""
    problems: list[tuple[str, str]] = []
    shipped = 0
    for text, clip, told in dict.fromkeys(walk.lines):
        speaker = None
        owner = "K3E-MEDIA" if clip else "K3F-VOICE/K3F-VIDA"
        if not clip:
            r = await client.post("/api/v1/tts", json={"text_tr": text})
            if r.status_code != 200:
                problems.append((owner, f"{walk.visit.name}: no voice ({r.status_code}) for {text[:60]!r}"))
                continue
            clip, speaker = r.json()["clip_url"], r.json().get("speaker")
        got = await client.get(clip)
        sound = got.status_code == 200 and got.headers.get("content-type", "").startswith("audio/mpeg")
        if not sound or not got.content:
            problems.append((owner, f"{walk.visit.name}: clip {got.status_code} for {text[:60]!r} ({clip})"))
        elif owner == "K3E-MEDIA":
            key = clip.rsplit("/", 1)[-1].split(".mp3", 1)[0]
            if got.content != clips.get(key):
                problems.append(
                    (owner, f"{walk.visit.name}: the clip played is not the installed one ({key[:12]})")
                )
            else:
                shipped += 1
        if told and speaker not in (None, "vida"):
            problems.append(
                (
                    "K3F-VIDA",
                    f"{walk.visit.name}: told confirmation spoken by {speaker}, not Vida: {text[:60]!r}",
                )
            )
    return problems, shipped


async def installed_clip_is_served(
    client: httpx.AsyncClient, service: Any, clips: dict[str, bytes]
) -> list[str]:
    """A pre-rendered clip of the installed pack, from the inference service itself and through the api."""
    key = sorted(clips)[0]
    out: list[str] = []
    transport = httpx.ASGITransport(app=service)
    async with httpx.AsyncClient(transport=transport, base_url="http://inference.test") as inference:
        r = await inference.get(f"/clips/{key}.mp3")
    if r.status_code != 200 or r.headers.get("content-type") != "audio/mpeg" or r.content != clips[key]:
        out.append(f"inference /clips/{key[:12]}….mp3 answered {r.status_code} ({len(r.content)} bytes)")
    r = await client.get(f"/api/v1/clips/{key}.mp3")
    if (
        r.status_code != 200
        or not r.headers.get("content-type", "").startswith("audio/mpeg")
        or not r.content
    ):
        out.append(f"api /api/v1/clips/{key[:12]}….mp3 answered {r.status_code} ({len(r.content)} bytes)")
    return out


async def test_six_visits_on_the_pod_end_to_end(pod_factory, tmp_path, monkeypatch) -> None:
    gen = IdentityGenerator(seed=3_0_6_0)
    cases = [case(gen, v.department, age=v.age, sex=v.sex) for v in VISITS]
    installed = installed_pod(tmp_path)
    lanes = PodLanes()
    lanes.service = inference_service(tmp_path, installed.inference_env, monkeypatch)
    pod = pod_factory(*cases, inference=lanes, clips_manifest=installed.api_env["ONVIZIT_CLIPS_MANIFEST"])
    web = Path(WEB) if WEB else stand_in_web(tmp_path / "web")
    model = SlowModel(LANE_S)
    with respx.mock(assert_all_called=False) as router:
        router.route(host="model.pod.test").mock(side_effect=model)
        router.post(TTS_URL).mock(
            return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        )
        # The hospital's speech service lists its voices, a female and a male one (Vida's, decision 202).
        router.get(host="tts.pod.test", path__regex=r"voices$").mock(
            return_value=httpx.Response(200, json=VOICES)
        )
        router.route(host="api.pod.test").mock(return_value=httpx.Response(503))
        router.route(host="api.elevenlabs.io").mock(return_value=httpx.Response(500))
        async with booth_gateway(pod, web) as client:
            if WEB:
                page = await client.get("/")
                assert page.status_code == 200 and "text/html" in page.headers["content-type"], (
                    page.status_code
                )
                assert "_next/static" in page.text
                assert (await client.get("/runtime-config.json")).status_code == 200
            walks: list[Walk] = []
            for visit, one in zip(VISITS, cases, strict=True):
                walks.append(await walk_visit(client, pod, one.person.tc, visit))
            voice: list[tuple[str, str]] = []
            shipped = 0
            for w in walks:
                problems, n = await speak_every_line(client, w, installed.clips)
                voice += problems
                shipped += n
            media_served = await installed_clip_is_served(client, lanes.service, installed.clips)
    await pod.settle()

    failures: dict[str, list[str]] = {}
    notes: list[str] = []

    def fail(owner: str, message: str) -> None:
        failures.setdefault(owner, []).append(message)

    for walk, one in zip(walks, cases, strict=True):
        v = walk.visit
        if walk.end not in ("done", "red"):
            fail("K3F-INTEGRATE(walk)", f"{v.name}: the visit stopped at {walk.end}")
        row = await pod.row(one.person.tc)
        (projected,) = await pod.fetch(
            "SELECT clinical_severity FROM session_projection WHERE session_id = $1::uuid", walk.sid
        )
        want = "red" if v.red else "non_red"
        if row["red"] is not v.red or projected["clinical_severity"] != want:
            fail(
                "K3E (safety)",
                f"{v.name}: red in the row={row['red']},"
                f" projection={projected['clinical_severity']}, want {want}",
            )
        rows_lines = (json.loads(row["content_json"]).get("_onvizit") or {}).get("staff_lines") or []
        signed = {v.staff_line, _signed_staff_line(v.department, v.staff_line)} - {None, ""}
        if v.staff_line and not any(
            k in json.dumps(line, ensure_ascii=False) for line in rows_lines for k in signed
        ):
            # Medical Directorate ruling (MED-VERIFY, 2026-12-23): the pack's signed "Doktor dikkatine" lines
            # belong in the row the hospital reads, as the staff summary shows them (staff_lines_tr).
            fail(
                "K3E-STAFFLINES",
                f"{v.name}: the signed staff line {v.staff_line!r} is not in the row's _onvizit.staff_lines",
            )
        if v.row_text and v.row_text not in row["content_json"]:
            # The staff summary shows it (handoff prompts, code medicine_check); the pod's row is what the
            # hospital reads.
            fail(
                "K3E-STAFFLINES (medicine check)",
                f"{v.name}: the staff-only {v.row_text!r} check is not in the row",
            )
        missed = sorted(v.must_ask - set(walk.asked))
        if missed:
            owner = "K3E-ALLERGEN" if v.lists else "K3F-FLOW"
            fail(owner, f"{v.name}: never asked: {missed}")
        twice = sorted(i for i, k in Counter(walk.asked).items() if k > 1)
        if twice:
            fail("K3F-FLOW", f"{v.name}: asked twice: {twice}")
        confirmed = Counter(i for i, _ in walk.confirmations)
        doubles = {i: [how for j, how in walk.confirmations if j == i] for i, k in confirmed.items() if k > 1}
        if doubles:
            fail("K3F-ONECONF", f"{v.name}: a fact confirmed more than once: {doubles}")
        for s in walk.stale:
            fail("K3F-VOICEKEY", f"{v.name}: a late answer was applied: {s}")
        slow = over_cap(walk.waits)
        if walk is walks[0] and slow and slow[0][0] == "POST lookup":
            # The pod's first request after start loads the packs: noted, not a patient-flow failure.
            notes.append(f"{v.name}: the first request after start took {slow.pop(0)[1]} s")
        # POST /answers over the bar: the ranker's wait after an extraction cut (K3F-FLOW, rank left_ms).
        ranked = [w for w in slow if w[0] == "answers"]
        slow = [w for w in slow if w[0] != "answers"]
        if ranked:
            fail(
                "K3F-FLOW",
                f"{v.name}: POST /answers over {WAIT_CAP_S:g} s with a {LANE_S:g} s model: {ranked}",
            )
        if slow:
            fail(
                "K3E-CAP",
                f"{v.name}: patient waits over their bar ({WAIT_CAP_S:g} s; end check 7 s)"
                f" with a {LANE_S:g} s model: {slow}",
            )
    for owner, m in voice:
        fail(owner, m)
    for m in media_served:
        fail("K3E-MEDIA", f"after an upgrade without media: {m}")
    if shipped == 0:
        fail("K3E-MEDIA", "no line of the six visits played a pre-rendered clip of the installed pack")
    assert model.requests > 0, "the slow model was never asked: the lanes did not reach the model server"
    report = "\n".join(f"[{owner}] {m}" for owner, ms in sorted(failures.items()) for m in ms)
    if os.environ.get("ONVIZIT_SMOKE_REPORT"):
        summary = {
            "lane_s": LANE_S,
            "failures": failures,
            "notes": notes,
            "visits": [
                {
                    "name": w.visit.name,
                    "end": w.end,
                    "red_seen": w.red_seen,
                    "asked": w.asked,
                    "confirmations": w.confirmations,
                    "max_wait_s": round(max((t for _, t in w.waits), default=0.0), 2),
                    "waits_over_cap": over_cap(w.waits),
                    "narrative_s": [round(t, 2) for label, t in w.waits if label == "POST narrative"],
                    "lines": len(w.lines),
                    "screens": w.screens,
                    "said_yes": w.said_yes,
                }
                for w in walks
            ],
        }
        Path(os.environ["ONVIZIT_SMOKE_REPORT"]).write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    assert not failures, "pod smoke:\n" + report


@pytest.mark.skipif(not WEB, reason="the booth's static export is built by scripts/ci/pod_smoke.sh")
async def test_the_static_export_calls_only_routes_the_pod_answers(pod_factory, tmp_path) -> None:
    """Every page of the export is served by the booth gateway, with its scripts."""
    pod = pod_factory()
    root = Path(WEB)
    pages = sorted(p for p in root.rglob("index.html"))
    assert pages, root
    async with booth_gateway(pod, root) as client:
        for page in pages:
            url = "/" + str(page.parent.relative_to(root)).strip(".") + ("/" if page.parent != root else "")
            r = await client.get(url.replace("//", "/"))
            assert r.status_code == 200, (url, r.status_code)
            assert "content-security-policy" in {k.lower() for k in r.headers}
        chunk = next((root / "_next" / "static").rglob("*.js"))
        r = await client.get("/" + str(chunk.relative_to(root)))
        assert r.status_code == 200 and r.content == chunk.read_bytes()
