"""``onvizitctl acceptance``: the pod's go-live self-check (RB-40), as one pass/fail table.

1. every health check (``onvizitctl health``): processes, database, keys, knowledge, outside services;
2. the booth panel and the admin panel answer on their ports, the admin panel asks for a sign-in; the
   booth's served files (``web/patient``) carry no staff call (owner decision: the hospital has none, so a
   kit that still shows "Görevli çağır" fails here);
3. one scripted interview per identity of ``--identities`` (one per department; three for go-live) through
   the booth panel, exactly as a kiosk drives it (onprem-v1 sections 5.3, 5.4 and 10.6): T.C. → the day's
   appointment → consent → the complaint → every question → the end check → the story read back and
   approved → done;
4. the pre-visit row of each interview is ``filled`` and passes the checks the admin panel runs
   (form JSON against its field map, page, red, story, ICD block, revision history);
4b. every question line the interview was asked can be heard: its own clip (``clip_url`` answers 200 with
   ``audio/*``), else live speech by Vela (``POST /api/v1/tts`` with ``speaker: vela`` answers 200, says
   ``speaker: vela`` and its clip is ``audio/*``). A booth that would show a question silently fails here
   (``voice <label>``, ``no_audio:<item>``), and so does one that would say a missing clip in another voice
   than Vela's (``not_vela:<item>``);
4c. the booth's characters (owner addendum 2026-12-22, items 6 and 7): every character the opening names
   (the host's intro lines and Vela's own line, ``vela_intro``) has a visual or a voice-only badge: Viva her
   figure (``mascot.enabled``), Vida her figure on video (the booth serves her still) or her card by voice,
   Vela her sound-wave badge (``intro cast``, ``no_visual:<character>``); and an unscripted line (a fixed
   sentence no clip was ever made of) resolves to Vela with playable audio from the on-prem voice
   (``vela <label>``, ``not_vela:unscripted`` / ``no_audio:unscripted``);
4d. the speech round trip (``stt round-trip``, :mod:`onvizit_ctl.voice_check`): the pod's voice says a fixed
   sentence, the booth's speech socket hears it back, at least half its words must return;
5. each character's voice is of the character's sex (owner decision 164; ``onvizit-admin voices check``);
6. optional (``--evals``): every model lane's eval set against ``evals/thresholds.yaml``
   (``onvizitctl eval``).

The identities are the acceptance test patients the owner creates in the admin panel at move time (owner
decision 99; each has an appointment on the day it is looked up), read from the database through the api's
admin tool (``onvizit-admin acceptance identities``). ``--identities`` still takes a JSON file outside the
bundle instead: ``{"<label>": {"tc": "<11 digits>"}}``, identities the appointment service (or its stand-in
while commissioning) has an appointment for today. The numbers are
never printed or written: the table shows the label only. What the interview answers is fixed and plain
("no", "I don't know", the first option), so it never depends on the department's wording.

Exit 0 when every row passes, 1 otherwise. Standard library only.
"""

from __future__ import annotations

import http.client
import json
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from onvizit_ctl import health
from onvizit_ctl.config import Bootstrap

#: Fixed words of the scripted patient; nothing about a person.
COMPLAINT = "Üç gündür başım ağrıyor."
#: Where a scripted visit stops when the booth gave back a visit it did not start (12-24 review: the
#: go-live check finished two patients' open visits). It never answers, consents or approves in one.
RESUMED_OPEN_VISIT = "start:resumed_open_visit"
MAX_STEPS = 150
STORY_WAIT_S = 120.0


@dataclass
class Row:
    name: str
    ok: bool
    code: str


#: Called after each step of a visit that moved it on: what was answered (``consent``, ``narrative``,
#: ``narrative_done``, ``question``, ``confirm``, ``story``, ``story_decision``, ...) and the booth's answer.
Observe = Callable[[str, Any], None]


class _BoundHttps(urllib.request.HTTPSHandler):
    def __init__(self, context: ssl.SSLContext, bound: dict[str, Any]) -> None:
        super().__init__(context=context)
        self.bound = bound

    def https_open(self, req: urllib.request.Request) -> Any:
        connection = partial(http.client.HTTPSConnection, **self.bound)
        return self.do_open(connection, req, context=self._context)  # type: ignore[attr-defined]


class _BoundHttp(urllib.request.HTTPHandler):
    def __init__(self, bound: dict[str, Any]) -> None:
        super().__init__()
        self.bound = bound

    def http_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(partial(http.client.HTTPConnection, **self.bound), req)


@dataclass
class Booth:
    """The booth panel as a kiosk calls it: JSON over HTTP(S), the booth cookie kept between calls. Each
    call's length and the booth's ``Server-Timing`` header (milliseconds by cause) add up until
    :meth:`take`."""

    base: str
    timeout: float = 30.0
    cookies: dict[str, str] = field(default_factory=dict)
    spent_s: float = 0.0
    timing_ms: dict[str, float] = field(default_factory=dict)

    def take(self) -> tuple[float, dict[str, float]]:
        """The seconds and the ``Server-Timing`` durations of the calls since the last take."""
        out = (self.spent_s, dict(self.timing_ms))
        self.spent_s, self.timing_ms = 0.0, {}
        return out

    def record(self, seconds: float, server_timing: str | None) -> None:
        self.spent_s += seconds
        for name, ms in parse_server_timing(server_timing).items():
            self.timing_ms[name] = self.timing_ms.get(name, 0.0) + ms

    #: The address the calls leave from (``onvizitctl load-test``: one loopback address per kiosk); None:
    #: the system's choice.
    source: str | None = None

    def _opener(self) -> urllib.request.OpenerDirector:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # the pod's own panel on loopback; its certificate names others
        if self.source is None:
            handlers: list[Any] = [urllib.request.HTTPSHandler(context=context)]
        else:
            bound = {"source_address": (self.source, 0)}
            handlers = [_BoundHttps(context, bound), _BoundHttp(bound)]
        return urllib.request.build_opener(urllib.request.ProxyHandler({}), *handlers)

    def audio(self, url: str) -> tuple[int, str]:
        """(status, content type) of a clip address the booth was given (``/api/v1/clips/...``), with the
        booth cookie, as the kiosk's player fetches it."""
        req = urllib.request.Request(self.base + url if url.startswith("/") else url, method="GET")  # noqa: S310
        req.add_header("Range", "bytes=0-1023")
        if self.cookies:
            req.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()))
        opener = self._opener()
        try:
            with opener.open(req, timeout=self.timeout) as res:
                res.read(1024)
                return res.status, res.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get("Content-Type", "") if exc.headers else ""
        except (OSError, ValueError):
            return 0, ""

    def fetch(self, url: str, limit: int = 20 * 1024 * 1024) -> tuple[int, str, bytes]:
        """(status, content type, body) of a clip address, whole (up to ``limit``), with the booth cookie."""
        req = urllib.request.Request(self.base + url if url.startswith("/") else url, method="GET")  # noqa: S310
        if self.cookies:
            req.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()))
        opener = self._opener()
        try:
            with opener.open(req, timeout=self.timeout) as res:
                return res.status, res.headers.get("Content-Type", ""), res.read(limit)
        except urllib.error.HTTPError as exc:
            return exc.code, "", b""
        except (OSError, ValueError):
            return 0, "", b""

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + "/api/v1" + path, data=data, method=method)  # noqa: S310
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.cookies:
            req.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()))
        started = time.perf_counter()
        try:
            with self._opener().open(req, timeout=self.timeout) as res:
                status, raw, headers = res.status, res.read(), res.headers
        except urllib.error.HTTPError as exc:
            status, raw, headers = exc.code, exc.read(), exc.headers
        except (OSError, ValueError):
            self.record(time.perf_counter() - started, None)
            return 0, None
        self.record(time.perf_counter() - started, headers.get("Server-Timing"))
        for cookie in headers.get_all("Set-Cookie") or []:
            name, _, rest = cookie.partition("=")
            self.cookies[name.strip()] = rest.split(";", 1)[0]
        try:
            return status, json.loads(raw) if raw else None
        except ValueError:
            return status, None


def parse_server_timing(header: str | None) -> dict[str, float]:
    """``total;dur=12.5, db;dur=3.1;desc="n=4"`` → ``{"total": 12.5, "db": 3.1}`` (milliseconds)."""
    out: dict[str, float] = {}
    for part in (header or "").split(","):
        name, *params = (p.strip() for p in part.split(";"))
        for param in params:
            key, _, value = param.partition("=")
            if name and key == "dur" and value.replace(".", "", 1).isdigit():
                out[name] = out.get(name, 0.0) + float(value)
    return out


def _code(body: Any) -> str:
    error = body.get("error") if isinstance(body, dict) else None
    return str(error.get("code")) if isinstance(error, dict) else "no_body"


def consent_body(booth: Booth, scopes: list[str], lang: str = "tr") -> tuple[dict[str, Any] | None, str]:
    """The consent a scripted visit gives: the terms version and the sha256 of each text the booth shows
    (``GET /booth/consent-texts``), the only hashes the api records a consent against. ``(None, code)`` when
    the booth names no text for a scope."""
    status, shown = booth.call("GET", f"/booth/consent-texts?lang={lang}")
    texts = shown.get("text_sha256") if status == 200 and isinstance(shown, dict) else None
    if not isinstance(texts, dict) or any(not isinstance(texts.get(s), str) for s in scopes):
        return None, f"consent:texts_{_code(shown) if status != 200 else 'missing'}"
    return {
        "terms_version": shown["terms_version"],
        "scopes": scopes,
        "text_sha256": {s: texts[s] for s in scopes},
    }, ""


def answer_for(question: dict[str, Any], skip: bool) -> dict[str, Any]:
    """A fixed, plain answer that fits the question's kind."""
    body: dict[str, Any] = {"item_id": question["item_id"], "mode": "typed", "skipped": False}
    body["client_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    options = [o.get("code") for o in question.get("options") or [] if isinstance(o, dict)]
    kind = question.get("kind")
    if skip:
        body |= {"value": None, "skipped": True}
    elif question.get("allow_unknown"):
        body["value"] = "unknown"
    elif kind == "yes_no":
        body["value"] = "no"
    elif options:
        body["value"] = [options[0]] if kind == "multi_choice" else options[0]
    else:
        body |= {"value": "yok", "text": "yok"}
    return body


#: How many question lines of each interview are checked for audio (4b).
VOICE_LINES = 6


def _playable(status: int, content_type: str) -> bool:
    return status in (200, 206) and content_type.split(";")[0].strip().startswith("audio/")


def _said_by_vela(booth: Booth, text: str, name: str, hint: bool) -> str:
    """ "ok" when ``text`` said live is Vela's and can be heard, else ``not_vela:<name>`` or
    ``no_audio:<name>``. ``hint``: the booth asks for Vela by name (its line has no playable clip), as
    the kiosk does."""
    body: dict[str, Any] = {"text_tr": text, "language": "tr"} | ({"speaker": "vela"} if hint else {})
    status, said = booth.call("POST", "/tts", body)
    live = said.get("clip_url") if status == 200 and isinstance(said, dict) else None
    if not (isinstance(live, str) and live and _playable(*booth.audio(live))):
        return f"no_audio:{name}"
    return "ok" if said.get("speaker") == "vela" else f"not_vela:{name}"


def voice_code(booth: Booth, lines: list[dict[str, Any]]) -> str:
    """ "ok" when every question line can be heard (its own clip, else live speech by Vela), else the first
    line that cannot: ``no_audio:<item>`` or ``not_vela:<item>`` (or ``no_questions``)."""
    if not lines:
        return "no_questions"
    for q in lines[:VOICE_LINES]:
        clip = q.get("clip_url")
        if isinstance(clip, str) and clip and _playable(*booth.audio(clip)):
            continue
        code = _said_by_vela(
            booth, q.get("text_tr") or q.get("text") or "", str(q.get("item_id") or "?"), True
        )
        if code != "ok":
            return code
    return "ok"


#: A fixed sentence no clip is ever made of: the acceptance's own unscripted line (no patient data).
UNSCRIPTED = "Kabul denetimi: bu cümlenin önceden hazırlanmış bir kaydı yoktur."


def vela_code(booth: Booth) -> str:
    """An unscripted line, said as the pod decides by itself (no speaker asked): Vela's, and heard."""
    return _said_by_vela(booth, UNSCRIPTED, "unscripted", False)


def _names(text: str, name: str) -> bool:
    """``text`` names ``name`` as a word (the booth's rule, stage/cast.ts)."""
    name = name.strip()
    return (
        bool(name) and re.search(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", text, re.IGNORECASE) is not None
    )


def cast_code(booth: Booth, presentation: Any, phrases: Any) -> str:
    """ "ok" when every character the opening names has a visual or a voice-only badge, else
    ``no_visual:<character>`` (or ``no_presentation``)."""
    if not isinstance(presentation, dict):
        return "no_presentation"
    colleague = presentation.get("colleague") if isinstance(presentation.get("colleague"), dict) else {}
    mode = str(colleague.get("mode") or "video")
    vela = presentation.get("vela") if isinstance(presentation.get("vela"), dict) else {}
    mascot = presentation.get("mascot") if isinstance(presentation.get("mascot"), dict) else {}
    host = presentation.get("host") if isinstance(presentation.get("host"), dict) else {}
    names = {
        "viva": "Viva",
        "vida": str(colleague.get("name") or "").strip(),
        "vela": str(vela.get("name") or "Vela").strip(),
    }
    lines = [str(x) for x in host.get("intro_lines") or [] if isinstance(x, str)]
    told = phrases.get("phrases") if isinstance(phrases, dict) else None
    own = told.get("vela_intro") if isinstance(told, dict) else None
    if isinstance(own, str) and own.strip():
        lines.append(own.replace("{name}", names["vela"]))
    for who in ("viva", "vida", "vela"):
        if not any(_names(line, names[who]) for line in lines):
            continue
        if who == "viva":
            seen = mascot.get("enabled", True) is not False
        elif who == "vida":
            # On video her figure (the booth must serve her still); by voice her card; switched off, nothing.
            seen = mode == "voice_only" or (
                mode == "video" and _shown(*booth.audio("/stage/colleague.jpg"), "image/")
            )
        else:
            seen = True  # Vela's sound-wave badge needs no media: it is drawn on the glass
        if not seen:
            return f"no_visual:{who}"
    return "ok"


def _shown(status: int, content_type: str, kind: str) -> bool:
    return status in (200, 206) and content_type.split(";")[0].strip().startswith(kind)


#: An answer policy: ``(booth, session path, question, skip) -> body`` of ``POST /answers``.
Answer = Callable[[Booth, str, dict[str, Any], bool], dict[str, Any]]


def interview(
    booth: Booth,
    tc: str,
    answer: Answer | None = None,
    complaint: str = COMPLAINT,
    observe: Observe | None = None,
    lines: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str]:
    """``(session id, code)``: one visit from the T.C. number to "done". The code names where it stopped.
    ``answer`` replaces the fixed answers (:func:`answer_for`): the booth-level regression tests and the
    simulations drive the very client of the go-live check with their own answers and ``complaint``.
    ``observe`` is called after each step that moved the visit on (``onvizitctl latency-sim``).
    ``lines`` collects the question lines asked (for the audio check)."""
    seen = observe or (lambda _answered, _state: None)
    status, found = booth.call("POST", "/booth/lookup", {"tc": tc})
    if status != 200 or not isinstance(found, dict) or not found.get("appointments"):
        return None, f"lookup:{_code(found)}"
    start = {
        "lookup_id": found["lookup_id"],
        "choice_id": found["appointments"][0]["choice_id"],
        "confirmed": True,
        "on_existing": "restart",
        "language": "tr",
        "mode": "typed",
    }
    status, started = booth.call("POST", "/booth/sessions", start)
    if status in (200, 201) and isinstance(started, dict) and started.get("resumed"):
        return str(started.get("session_id") or "") or None, RESUMED_OPEN_VISIT
    if status != 201 or not isinstance(started, dict):
        return None, f"start:{_code(started)}"
    sid = str(started["session_id"])
    state: Any = started.get("state")
    refused: set[str] = set()
    s = f"/sessions/{sid}"
    seen("start", started)
    for _ in range(MAX_STEPS):
        screen = state.get("screen") if isinstance(state, dict) else None
        answered = str(screen)
        if (state or {}).get("answerer", {}) and state["answerer"].get("required"):
            answered = "answerer"
            status, state = booth.call("POST", f"{s}/answerer", {"answerer": "parent", "reason": "start"})
        elif screen == "consent":
            body, code = consent_body(booth, ["health_data_processing", "ai_processing_cross_border"])
            if body is None:
                return sid, code
            status, state = booth.call("POST", f"{s}/consent", body)
        elif screen == "narrative":
            told = bool(state.get("narrative_turns")) or "narrative" in refused
            body = (
                {"done": True, "source": "typed"}
                if told
                else {"text": complaint, "source": "typed", "stt_run_id": None}
            )
            refused.add("narrative")
            answered = "narrative_done" if told else "narrative"
            status, state = booth.call("POST", f"{s}/narrative", body)
        elif screen == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"}
                for f in state.get("pending_confirmations") or []
            ]
            status, state = booth.call("POST", f"{s}/confirmations", {"decisions": decisions})
        elif screen in ("question", "red_core") and isinstance(state.get("question"), dict):
            q = state["question"]
            skip = q["item_id"] in refused
            if lines is not None and all(x.get("item_id") != q.get("item_id") for x in lines):
                lines.append({k: q.get(k) for k in ("item_id", "text_tr", "text", "clip_url")})
            body = answer(booth, s, q, skip) if answer is not None else answer_for(q, skip)
            status, after = booth.call("POST", f"{s}/answers", body)
            if status == 422 and q["item_id"] not in refused:
                refused.add(q["item_id"])
                status, after = 200, state
            state = after
        elif screen == "story":
            return sid, _story(booth, s, seen)
        elif screen == "research":
            status, state = booth.call("POST", f"{s}/research", {"consent": False})
        elif screen == "done":
            status, _ = booth.call("GET", f"{s}/done")
            return sid, "done" if status == 200 else f"done:{status}"
        else:
            answered = "state"
            status, state = booth.call("GET", f"{s}/state")
        if status not in (200, 201):
            return sid, f"{screen}:{_code(state)}"
        seen(answered, state)
    return sid, "too_many_steps"


#: The signed closing line of the patient's read-back (onvizit_protocols.story.READBACK_CLOSING and
#: READBACK_CLOSING_RELATIVE; owner sign-off 2026-12-24): a booth line with no facts by design (no «Düzelt»),
#: so it is the one story sentence that cites nothing.
READBACK_CLOSINGS = frozenset(
    {
        "Bunları belirttiniz. Doğru mu?",
        "You stated these. Is that correct?",
        "هذا ما ذكرتموه. هل هو صحيح؟",
        "Это то, что вы указали. Всё верно?",
        "Hasta için bunları belirttiniz. Doğru mu?",
        "You stated these for the patient. Is that correct?",
        "هذا ما ذكرتموه عن المريض. هل هو صحيح؟",
        "Это то, что вы указали о пациенте. Всё верно?",
    }
)


def uncited(sentences: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The story sentences that cite no fact of the visit, the signed closing line aside."""
    return [x for x in sentences if not x.get("fact_ids") and x.get("text") not in READBACK_CLOSINGS]


def _story(booth: Booth, s: str, seen: Observe) -> str:
    deadline = time.monotonic() + STORY_WAIT_S
    while True:
        status, story = booth.call("GET", f"{s}/story")
        if status == 200 and isinstance(story, dict):
            break
        if _code(story) != "story_not_ready" or time.monotonic() > deadline:
            return f"story:{_code(story)}"
        time.sleep(1.0)
        booth.spent_s += 1.0  # the patient waits through the pause too
    seen("story", story)
    if uncited(story.get("sentences") or []):
        return "story:uncited_sentence"
    status, state = booth.call(
        "POST", f"{s}/story/decision", {"decision": "approved", "story_sha256": story["story_sha256"]}
    )
    if status != 200 or not isinstance(state, dict):
        return f"decision:{_code(state)}"
    seen("story_decision", state)
    if state.get("screen") == "research":
        status, state = booth.call("POST", f"{s}/research", {"consent": False})
        seen("research", state)
    status, _ = booth.call("GET", f"{s}/done")
    return "done" if status == 200 else f"done:{status}"


#: Words of the removed staff call (the button, its strings, its route), in every booth language.
STAFF_CALL_MARKERS = (
    "görevli çağır",
    "görevliyi yanıma çağır",
    "callstaff",
    "staffcall",
    "call_staff",
    "staff_call",
    "staff-call",
    "call staff",
    "استدعاء موظف",
    "позвать сотрудника",
)
_ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")


def staff_call_code(web: Path) -> str:
    """``clean`` when no file the booth serves (its static export under ``web/patient``) names the removed
    staff call; ``found:<n>`` (the number of files) otherwise, ``no_bundle`` without a bundle. A minifier's
    ``\\uXXXX`` escapes are read as the letters they stand for. File names only, never the text."""
    if not (web / "index.html").is_file():
        return "no_bundle"
    found = 0
    for f in sorted(web.rglob("*")):
        if not f.is_file() or f.suffix not in {".js", ".html", ".json", ".txt", ".css"}:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        text = _ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), text).casefold()
        if any(m in text for m in STAFF_CALL_MARKERS):
            found += 1
    return "clean" if found == 0 else f"found:{found}"


def _reachable(url: str, want: set[int]) -> str:
    answer = health._get(url, 5.0)  # noqa: SLF001 - the same no-proxy, loopback-safe GET as health
    if answer is None:
        return "unreachable"
    return "ok" if answer[0] in want else f"http_{answer[0]}"


RowCheck = Callable[[str], tuple[bool, str]]


def run(cfg: Bootstrap, identities: dict[str, dict[str, Any]], row_check: RowCheck) -> list[Row]:
    """Every row of the table, in order."""
    rows = [
        Row(f"health {c['name']}", c["status"] != "fail" or not c["required"], c["code"])
        for c in health.collect(cfg)["checks"]
    ]
    booth_url = f"{cfg.scheme}://127.0.0.1:{cfg.booth_port}"
    admin_url = f"{cfg.scheme}://127.0.0.1:{cfg.admin_port}"
    for name, url, want in (
        ("booth panel", booth_url + "/", {200}),
        ("booth settings", booth_url + "/api/v1/booth/presentation", {200}),
        ("admin panel", admin_url + "/", {200}),
        ("admin sign-in", admin_url + "/admin/v1/auth/session", {401}),
    ):
        code = _reachable(url, want)
        rows.append(Row(name, code == "ok", code))
    bundle = staff_call_code(cfg.prefix / "web" / "patient")
    rows.append(Row("booth bundle: no staff call", bundle == "clean", bundle))
    if not identities:
        rows.append(Row("interview", False, "no_identities"))
    cast: str | None = None
    for label, who in identities.items():
        booth, lines = Booth(booth_url), []
        sid, code = interview(booth, str(who.get("tc") or ""), lines=lines)
        rows.append(Row(f"interview {label}", code == "done", code))
        if sid is not None:
            heard = voice_code(booth, lines)
            rows.append(Row(f"voice {label}", heard == "ok", heard))
            vela = vela_code(booth)
            rows.append(Row(f"vela {label}", vela == "ok", vela))
            if cast is None:
                # The phrases are read with a booth's cookie, as the kiosk reads them.
                cast = cast_code(
                    booth,
                    booth.call("GET", "/booth/presentation")[1],
                    booth.call("GET", "/booth/phrases?lang=tr")[1],
                )
                rows.append(Row("intro cast", cast == "ok", cast))
        if sid is not None and code == "done":
            ok, detail = row_check(sid)
            rows.append(Row(f"row {label}", ok, detail))
    if identities:  # 4c: the voice says a fixed sentence and the recogniser hears it back (voice_check)
        from onvizit_ctl import voice_check

        first = next(iter(identities.values()))
        stand_in = cfg.stt.adapter == "fake" or "stt" in cfg.stubs
        heard = voice_check.round_trip(Booth(booth_url), str(first.get("tc") or ""), stand_in=stand_in)
        rows.append(Row("stt round-trip", heard in ("ok", "stand_in"), heard))
    return rows


def api_row_check(argv_for: Callable[[list[str]], list[str]], env: dict[str, str]) -> RowCheck:
    """The api's own check of a written row (``onvizit-admin previsit check``), the panel's checks."""

    def check(session_id: str) -> tuple[bool, str]:
        done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module, a uuid from the api
            argv_for(["previsit", "check", "--session-id", session_id]),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            report = json.loads(done.stdout)
        except ValueError:
            return False, "check_failed"
        bad = [c["check"] for c in report.get("checks", []) if not c.get("ok")]
        if report.get("status") != "filled":
            return False, f"status_{report.get('status')}"
        return (not bad and done.returncode == 0), ("schema_valid" if not bad else "bad:" + ",".join(bad))

    return check


def voice_row(argv_for: Callable[[list[str]], list[str]], env: dict[str, str]) -> Row:
    """Owner decision 164: each character's voice against the character's sex, as the settings stand
    (``onvizit-admin voices check``). Fails on a voice of the other sex; a voice of unknown sex passes with
    the code ``unknown_sex:<key>`` so the table shows what is left to name."""
    done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module and fixed arguments
        argv_for(["voices", "check"]), env=env, capture_output=True, text=True, check=False
    )
    try:
        doc = json.loads(done.stdout or "{}")
        findings = list(doc["findings"])
    except (ValueError, KeyError, TypeError):
        return Row("voices by sex", False, "check_failed")
    wrong = [f["key"] for f in findings if f.get("severity") == "error"]
    if wrong:
        return Row("voices by sex", False, "other_sex:" + ",".join(wrong))
    unknown = [f["key"] for f in findings if f.get("code") == "voice_sex_unknown"]
    return Row("voices by sex", True, "unknown_sex:" + ",".join(unknown) if unknown else "match")


def db_identities(
    argv_for: Callable[[list[str]], list[str]], env: dict[str, str]
) -> dict[str, dict[str, Any]]:
    """The admin panel's acceptance test patients (``onvizit-admin acceptance identities``). Raises
    ValueError when the tool fails; its output is parsed, never printed."""
    done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module and fixed arguments
        argv_for(["acceptance", "identities"]), env=env, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise ValueError("identities: the admin tool could not read the test patients")
    return _checked(json.loads(done.stdout or "{}"))


def load_identities(path: Path) -> dict[str, dict[str, Any]]:
    return _checked(json.loads(path.read_text(encoding="utf-8")))


def _checked(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict) or not all(
        isinstance(v, dict) and str(v.get("tc", "")).isdigit() for v in raw.values()
    ):
        raise ValueError('identities: {"<label>": {"tc": "<11 digits>"}}')
    return raw


def eval_code(run: dict[str, Any]) -> str:
    """The row code of one lane run (``--evals``): ``within_thresholds`` or the metrics out of bounds."""
    bad = [m["metric"] for m in run["metrics"] if not m["passed"]]
    return "within_thresholds" if not bad else "below:" + ",".join(bad)


def kit_version(prefix: Path) -> str:
    """The installed release's version (``BUNDLE.json``), "" when none is there."""
    for path in (prefix / "current" / "BUNDLE.json", prefix / "BUNDLE.json"):
        try:
            return str(json.loads(path.read_text(encoding="utf-8")).get("version", ""))[:64]
        except (OSError, ValueError, AttributeError):
            continue
    return ""


def run_document(kind: str, kit: str, phase: str, started: float, rows: list[Any]) -> dict[str, Any]:
    """Issue 396: one run for the admin panel's "Test ve kabul" (names, pass/fail and codes only)."""
    stamp = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731
    return {
        "schema": "onvizit.acceptance_run/1",
        "kind": kind,
        "kit": kit,
        "phase": phase if phase in ("commissioning", "production") else "",
        "started_at": stamp(started),
        "finished_at": stamp(time.time()),
        "rows": [{"name": r.name[:64].lower(), "ok": bool(r.ok), "code": str(r.code)[:64]} for r in rows],
    }


def record(argv_for: Callable[[list[str]], list[str]], env: dict[str, str], doc: dict[str, Any]) -> bool:
    """Store the run for the admin panel (``onvizit-admin acceptance record``, the document on stdin)."""
    done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module and fixed arguments
        argv_for(["acceptance", "record"]),
        env=env,
        input=json.dumps(doc),
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode == 0


def table(rows: list[Row]) -> str:
    width = max(len(r.name) for r in rows)
    lines = [f"{'PASS' if r.ok else 'FAIL'}  {r.name:<{width}}  {r.code}" for r in rows]
    passed = sum(r.ok for r in rows)
    lines.append(f"acceptance: {'PASS' if passed == len(rows) else 'FAIL'} ({passed}/{len(rows)})")
    return "\n".join(lines) + "\n"


def main_output(rows: list[Row]) -> int:
    sys.stdout.write(table(rows))
    return 0 if all(r.ok for r in rows) else 1
