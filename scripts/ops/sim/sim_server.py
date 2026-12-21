"""Simulation-only copy of the API on 127.0.0.1:8765 inside the api container.

Same settings, database, packs and inference as the real API; only staff sign-in is replaced by a
per-run random token (no Keycloak user). Never exposed: bound to the container's loopback.
"""

import os

import uvicorn

from onvizit_api.app import create_app
from onvizit_api.auth import Principal, unauthorized

TOKEN = open("/tmp/sim/token").read().strip()


class SimValidator:
    async def validate(self, token: str, realm: str) -> Principal:
        if token != TOKEN or realm != "staff":
            raise unauthorized()
        return Principal(sub="sim-harness", realm="staff", roles=frozenset({"booth_staff"}))


# r26: no GPU spend from the sim process: session start (BoothService.warm_ai) and the readiness read
# (AiReadiness.current -> warm) never wake the inference controller here; the lane is only read.
from onvizit_api import ai_readiness as _air, booth_service as _bs


async def _no_warm(self) -> bool:
    return False


_air.AiReadiness.warm = _no_warm
_bs.BoothService.warm_ai = lambda self: None

_REAL = {"last": None}
_real_current = _air.AiReadiness.current


async def _rules_only(self):
    """r26: the controller's real readiness is read (never warmed) and kept for /sim/ai; the sim itself is
    rules-only (no model call keeps the GPU busy)."""
    found = await _real_current(self)
    _REAL["last"] = found.as_dict()
    return _air.Readiness(_air.UNAVAILABLE, None)


async def _no_activity(self, db) -> None:
    return None


_air.AiReadiness.current = _rules_only
_bs.BoothService.report_activity = _no_activity

app = create_app(telemetry=False)
app.state.services.validator = SimValidator()
import uuid as _uuid

from fastapi import HTTPException, Request


@app.get("/sim/pq/{sid}")
async def _sim_pq(sid: str, request: Request):
    """r25, sim only: the pre-visit record's side replies and patient questions for one session."""
    if request.headers.get("x-sim-token") != TOKEN:
        raise HTTPException(401)
    from onvizit_api import closing_question, side_replies
    from onvizit_api.deps import tx
    from onvizit_api.routes_booth import booth

    svc = booth(request)
    async with tx(request) as db:
        loaded = await svc.load(db, _uuid.UUID(sid))
        return {
            "side_replies": await side_replies.records(svc, db, loaded),
            "patient_questions": await closing_question.records(svc, db, loaded),
        }


@app.get("/sim/ai")
async def _sim_ai(request: Request):
    """r26, sim only: the controller's real readiness as last read (no warm)."""
    if request.headers.get("x-sim-token") != TOKEN:
        raise HTTPException(401)
    status = await request.app.state.services.inference.gpu_status()
    keep = (
        {k: status.get(k) for k in ("enabled", "state", "eta_s", "cap_reached", "last_error")}
        if isinstance(status, dict)
        else None
    )
    return {"readiness_last": _REAL["last"], "controller": keep}


@app.get("/sim/voice/{sid}")
async def _sim_voice(sid: str, text: str, request: Request):
    """r26, sim only: who would speak ``text`` in this session (BoothService.speak without the live TTS
    call: no GPU or cloud speech is used). clip: a stored clip exists; else spoken live by ``speaker``."""
    if request.headers.get("x-sim-token") != TOKEN:
        raise HTTPException(401)
    from onvizit_api import booth_service as bs
    from onvizit_api import voice_identity
    from onvizit_api.deps import tx
    from onvizit_api.routes_booth import booth

    svc = booth(request)
    async with tx(request) as db:
        loaded = await svc.load(db, _uuid.UUID(sid))
        language = svc.language_of(loaded)
        pin = voice_identity.pin_of(svc, loaded)
        decided = pin.resolve("viva", None)
        out = {"intended": "viva", "live_speaker": decided.speaker, "clip": False, "pin_live": pin.live}
        if svc.s.settings.clips_manifest or svc.s.catalogue is not None:
            try:
                sha = bs.clip_sha256(bs.normalise_clip_text(text, language), language)
            except (ValueError, KeyError):
                sha = None
            if sha is not None and (
                sha in bs.shipped_clips(svc.s.settings.clips_manifest)
                or (svc.s.catalogue is not None and sha in svc.s.catalogue.voice_assets)
            ):
                d2, url = voice_identity.line(svc, pin, sha, language, clip_url=bs.clip_url(sha))
                if url is not None:
                    out.update(clip=True, speaker=d2.speaker)
                    return out
        out["speaker"] = decided.speaker
        out["note"] = "no stored clip: spoken live (speak() tries this speaker first, then vela)"
        return out


uvicorn.run(
    app, host="127.0.0.1", port=int(os.environ.get("SIM_PORT", "8765")), log_level="warning", access_log=False
)
