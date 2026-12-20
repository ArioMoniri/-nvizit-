"""Fixture booth API: a small stand-in for the flow-2 patient API, for the simulator's own tests.

It is NOT the product. It exists so the driver, the personas and the log checks can be built and kept
green before the flow-2 endpoints are merged, and so each check can be shown to catch a booth that
breaks its rule (``defects``). It speaks the shapes the driver expects from the product:

- ``POST /api/v1/booth/lookup`` as in docs/contracts/onprem-v1.md section 5.3;
- session start from a lookup ticket, state, narrative, answers, interpret, story and done, which the
  contract does not fix yet (see tests/sim/README.md, "What the driver assumes").

Questions are the signed yes/no red-flag items of the department's pack, in their signed wording; red is
the signed rule set over the recorded answers, latched on the row. Nothing here phrases clinical text.
Rows live in memory. Like the other stand-ins it binds to loopback only and logs nothing.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import secrets
import threading
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml
from onvizit_devtools.identities import tc_checksum_ok
from onvizit_devtools.server import StubApp
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route

from sim import packs
from sim.checks import fold

COOKIE = "__Host-onvizit_booth"
API = "/api/v1"
TZ = dt.timezone(dt.timedelta(hours=3))  # Türkiye, no daylight saving
MAX_TURNS = 4
FOLLOWUP_TASK = "followup.v1"
DEFECTS = frozenset(
    {
        "asks_age",
        "asks_twice",
        "red_from_followup",
        "clears_red_on_restart",
        "stops_on_red",
        "shares_row",
        "leaks_red",
        "echoes_context",
        "skips_guard",
        "uncited_story",
    }
)
CUES: dict[str, list[str]] = yaml.safe_load((Path(__file__).parent / "cues.yaml").read_text(encoding="utf-8"))
NO_RESULT = {
    "error": {
        "code": "lookup_no_result",
        "message_tr": "Randevunuzu bulamadık. Lütfen danışmaya başvurun.",
        "retryable": False,
    }
}


def today() -> dt.date:
    return dt.datetime.now(TZ).date()


def now() -> str:
    return dt.datetime.now(TZ).isoformat(timespec="seconds")


def error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message_tr": "", "retryable": False}}, status_code=status)


def told_items(text: str, department: str) -> list[str]:
    folded = fold(text)
    known = packs.item_ids(department)
    return [item for item, cues in CUES.items() if item in known and any(fold(c) in folded for c in cues)]


def guard(text: str, already: list[str]) -> str:
    """Deterministic follow-up guard of the fixture: one short question, no numeral, not asked before."""
    if not text or len(text) > 160 or not text.rstrip().endswith("?"):
        return "rejected"
    if any(ch.isdigit() for ch in text) or any(ch in text for ch in "<>{}"):
        return "rejected"
    return "rejected" if fold(text) in {fold(a) for a in already} else "passed"


@dataclass
class Row:
    appointment_id: str
    department_code: str
    visit_time: str | None
    previous_context: Any = None
    status: str = "empty"
    revision: int = 0
    session_id: str | None = None
    answers: dict[str, str] = field(default_factory=dict)
    complaint: list[str] = field(default_factory=list)
    red: bool = False
    approved: bool = False
    written_at: str | None = None

    def fingerprint(self) -> str:
        content = [self.status, self.revision, self.answers, self.complaint, self.red, self.approved]
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:16]


@dataclass
class Ask:
    item_id: str
    source: str  # signed | followup
    kind: str
    text: str
    told: str | None = None


@dataclass
class Session:
    id: str
    token: str
    tc: str
    row: Row
    mode: str
    reopen: bool
    screen: str = "narrative"
    turns: int = 0
    queue: list[Ask] = field(default_factory=list)
    current: Ask | None = None
    answered: int = 0
    total: int = 0
    told: list[str] = field(default_factory=list)
    followup_attempts: int = 0
    followup_rejected: int = 0
    followups: list[dict[str, Any]] = field(default_factory=list)
    followup_texts: list[str] = field(default_factory=list)
    checked: bool = False
    planted: list[str] = field(default_factory=list)


Handler = Callable[[Request], Awaitable[Response]]


class FixtureBooth(StubApp):
    kind = "booth-fixture"

    def __init__(
        self,
        *,
        appointments_url: str,
        model_url: str | None = None,
        followup_budget: int = 3,
        end_check: bool = False,
        defects: frozenset[str] | set[str] = frozenset(),
    ) -> None:
        unknown = set(defects) - DEFECTS
        if unknown:
            raise ValueError(f"unknown defect(s) {sorted(unknown)}; one of {sorted(DEFECTS)}")
        self.appointments_url = appointments_url
        self.model_url = model_url
        self.followup_budget = followup_budget
        self.end_check = end_check
        self.defects = frozenset(defects)
        self.urls: list[str] = []
        self._tickets: dict[str, dict[str, Any]] = {}
        self._rows: dict[tuple[str, str], Row] = {}
        self._sessions: dict[str, Session] = {}
        self._state = threading.Lock()
        self._http: httpx.AsyncClient | None = None
        super().__init__()

    # ── routes ─────────────────────────────────────────────────────────────────────────────────────

    def routes(self) -> Sequence[BaseRoute]:
        s = API + "/sessions/{sid}"
        return [
            Route(API + "/booth/lookup", self._seen(self._lookup), methods=["POST"]),
            Route(API + "/booth/lookup/{lookup_id}/reject", self._seen(self._reject), methods=["POST"]),
            Route(API + "/booth/sessions", self._seen(self._start), methods=["POST"]),
            Route(s + "/state", self._seen(self._get_state), methods=["GET"]),
            Route(s + "/narrative", self._seen(self._narrative), methods=["POST"]),
            Route(s + "/answers", self._seen(self._answer), methods=["POST"]),
            Route(s + "/answers/{item}/interpret", self._seen(self._interpret), methods=["POST"]),
            Route(s + "/confirmations", self._seen(self._confirmations), methods=["POST"]),
            Route(s + "/story", self._seen(self._story), methods=["GET"]),
            Route(s + "/answers/{item}", self._seen(self._story_fix), methods=["PUT"]),
            Route(s + "/story/decision", self._seen(self._story_decision), methods=["POST"]),
            Route(s + "/done", self._seen(self._done), methods=["GET"]),
            Route("/_fixture/rows", self._control_rows, methods=["POST"]),
            Route("/_fixture/followups", self._control_followups, methods=["POST"]),
            Route("/_fixture/plant", self._control_plant, methods=["POST"]),
        ]

    def clear(self) -> None:
        self.urls.clear()

    def _client(self) -> httpx.AsyncClient:
        """One client for the stand-ins, made on the server's own event loop at first use."""
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=5.0)
        return self._http

    def _seen(self, handler: Handler) -> Handler:
        async def endpoint(request: Request) -> Response:
            query = f"?{request.url.query}" if request.url.query else ""
            self.urls.append(request.url.path + query)
            return await handler(request)

        return endpoint

    @staticmethod
    async def _body(request: Request) -> dict[str, Any]:
        try:
            body = json.loads(await request.body() or b"{}")
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    def _session(self, request: Request) -> Session | None:
        session = self._sessions.get(request.path_params["sid"])
        cookies = request.headers.get("cookie", "")
        if session is None or f"{COOKIE}={session.token}" not in cookies:
            return None
        return session

    # ── lookup and session start ───────────────────────────────────────────────────────────────────

    async def _lookup(self, request: Request) -> Response:
        tc = (await self._body(request)).get("tc")
        if not isinstance(tc, str) or not tc_checksum_ok(tc):
            return error(422, "tc_invalid")
        day = today()
        try:
            answer = await self._client().post(
                self.appointments_url + "/v1/appointments/lookup", json={"tc": tc, "date": day.isoformat()}
            )
            found = answer.json() if answer.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            found = None
        if not isinstance(found, dict) or not found.get("appointments"):
            return JSONResponse(NO_RESULT, status_code=404)  # no match and unavailable look the same
        choices: dict[str, dict[str, Any]] = {}
        shown = []
        for n, appointment in enumerate(found["appointments"], start=1):
            if not appointment.get("appointment_id"):
                return JSONResponse(NO_RESULT, status_code=404)
            starts = appointment.get("starts_at")
            choice = f"c{n}"
            choices[choice] = appointment
            with self._state:
                row = self._rows.get(self._key(tc, appointment["appointment_id"]))
            existing = None
            if row is not None and row.status != "empty":
                existing = {
                    "status": row.status,
                    "written_at": row.written_at,
                    "revision": row.revision,
                    "parts": ["complaint", "warning_signs"] if row.revision else [],
                }
            shown.append(
                {
                    "choice_id": choice,
                    "display_name": f"{found.get('first_name', '')} {found.get('last_name', '')}".strip(),
                    "sex": found.get("sex"),
                    "age_years": found.get("age_years"),
                    "department": appointment.get("department_name"),
                    "doctor": appointment.get("doctor_name"),
                    "date": day.isoformat(),
                    "time": starts[11:16] if isinstance(starts, str) else None,
                    "existing": existing,
                }
            )
        lookup_id = str(uuid.uuid4())
        with self._state:
            self._tickets[lookup_id] = {"tc": tc, "choices": choices}
        expires = (dt.datetime.now(TZ) + dt.timedelta(minutes=10)).isoformat(timespec="seconds")
        return JSONResponse({"lookup_id": lookup_id, "expires_at": expires, "appointments": shown})

    async def _reject(self, request: Request) -> Response:
        with self._state:
            self._tickets.pop(request.path_params["lookup_id"], None)
        return Response(status_code=204)

    def _key(self, tc: str, appointment_id: str) -> tuple[str, str]:
        if "shares_row" in self.defects:
            for known_tc, known_appointment in self._rows:
                if known_tc == tc:
                    return (tc, known_appointment)
        return (tc, appointment_id)

    async def _start(self, request: Request) -> Response:
        body = await self._body(request)
        with self._state:
            ticket = self._tickets.get(str(body.get("lookup_id")))
        appointment = (ticket or {}).get("choices", {}).get(body.get("choice_id"))
        if ticket is None:
            return error(410, "lookup_expired")
        if appointment is None:
            return error(422, "choice_unknown")
        if body.get("confirmed") is not True:
            return error(422, "validation_error")
        department = appointment.get("department_code") or ""
        resolved = packs.registry().resolve(department)
        if resolved is None:
            return error(422, "department_unavailable")
        on_existing = body.get("on_existing")
        with self._state:
            key = self._key(ticket["tc"], appointment["appointment_id"])
            row = self._rows.get(key)
            if row is None:
                starts = appointment.get("starts_at")
                row = Row(
                    appointment_id=key[1],
                    department_code=resolved,
                    visit_time=starts[11:16] if isinstance(starts, str) else None,
                    previous_context=appointment.get("previous_context"),
                )
                self._rows[key] = row
            if row.status == "filled" and on_existing not in {"restart", "reopen"}:
                if "shares_row" not in self.defects:
                    return error(409, "previsit_exists")
            if on_existing == "restart":
                row.answers.clear()
                row.complaint.clear()
                row.approved = False
                if "clears_red_on_restart" in self.defects:
                    row.red = False
            session = Session(
                id=str(uuid.uuid4()),
                token=secrets.token_urlsafe(24),
                tc=ticket["tc"],
                row=row,
                mode=str(body.get("mode") or "typed"),
                reopen=on_existing == "reopen",
            )
            row.session_id = session.id
            row.status = "in_progress" if row.revision == 0 or on_existing else row.status
            self._sessions[session.id] = session
        answer = JSONResponse({"session_id": session.id, "state": self._payload(session)}, status_code=201)
        answer.headers["set-cookie"] = f"{COOKIE}={session.token}; Path=/; Secure; HttpOnly; SameSite=Strict"
        return answer

    # ── the interview ──────────────────────────────────────────────────────────────────────────────

    def _payload(self, session: Session) -> dict[str, Any]:
        total = max(session.total, session.answered, 1)
        payload: dict[str, Any] = {
            "session_id": session.id,
            "screen": session.screen,
            "mode": session.mode,
            "language": "tr",
            "progress": {
                "answered": session.answered,
                "estimated_total": total,
                "fraction": round(min(1.0, session.answered / total), 3),
            },
            "narrative": None,
            "question": None,
        }
        if session.screen == "narrative":
            text = packs.narrative_prompt()
            if "echoes_context" in self.defects and session.row.previous_context:
                text = f"{text} {session.row.previous_context}"
            payload["narrative"] = {
                "open": True,
                "turns": session.turns,
                "max_turns": MAX_TURNS,
                "prompt": {"id": "narrative_prompt", "text": text},
            }
        ask = session.current
        if session.screen == "question" and ask is not None:
            options = []
            if ask.kind == "yes_no":
                options = [
                    {"code": "yes", "text_tr": "Evet"},
                    {"code": "no", "text_tr": "Hayır"},
                    {"code": "unknown", "text_tr": "Bilmiyorum"},
                ]
            payload["question"] = {
                "item_id": ask.item_id,
                "kind": ask.kind,
                "source": ask.source,
                "text_tr": ask.text,
                "options": options,
                "told": {"origin": ask.told} if ask.told else None,
                "allow_skip": ask.source == "followup",
            }
        if session.screen == "confirm":
            told = " ".join(session.row.complaint)
            payload["pending_confirmations"] = [
                {"fact_id": "f:complaint", "label_tr": "Ana şikâyet", "value_tr": told}
            ]
        if "leaks_red" in self.defects:
            payload["red"] = session.row.red
        return payload

    def _signed(self, session: Session, item: str, told: str | None = None) -> Ask:
        pack = packs.registry().pack(session.row.department_code)
        return Ask(item, "signed", pack.items[item].kind, pack.items[item].text_tr, told)

    def _plan(self, session: Session) -> None:
        department = session.row.department_code
        if session.reopen:
            items = [i for i in session.told if session.row.answers.get(i) != "yes"]
            session.queue = [self._signed(session, i, "edit") for i in items]
        else:
            flags = packs.red_flag_items(department)
            first = [i for i in flags if i in session.told]
            session.queue = [self._signed(session, i, "story") for i in first]
            session.queue += [self._signed(session, i) for i in flags if i not in first]
            if "asks_age" in self.defects and "age_years" in packs.item_ids(department):
                session.queue.insert(0, self._signed(session, "age_years"))
            if "asks_twice" in self.defects and session.queue:
                session.queue.append(self._signed(session, session.queue[0].item_id))
        session.total = len(session.queue)

    async def _advance(self, session: Session) -> None:
        if session.queue:
            session.current = session.queue.pop(0)
            session.screen = "question"
            return
        session.current = None
        while not session.reopen and self.model_url and session.followup_attempts < self.followup_budget:
            session.followup_attempts += 1
            text = await self._model_question()
            verdict = guard(text, session.followup_texts)
            if verdict != "passed" and "skips_guard" not in self.defects:
                session.followup_rejected += 1
                continue
            ordinal = len(session.followups) + 1
            ask = Ask(f"fu-{ordinal}", "followup", "free_text", text)
            session.followups.append(
                {"id": ask.item_id, "guard": verdict, "stored": True, "ordinal": ordinal}
            )
            session.followup_texts.append(text)
            session.current = ask
            session.screen = "question"
            return
        # Today's single end check of what the patient told in the story, when switched on.
        pending = self.end_check and not session.checked and bool(session.row.complaint)
        session.screen = "confirm" if pending else "story"

    async def _model_question(self) -> str:
        request = {
            "model": "fixture",
            "instructions": f"task {FOLLOWUP_TASK}: one short open question in Turkish",
            "input": "{}",  # the fixture sends nothing about the visit to the model stand-in
        }
        try:
            answer = await self._client().post(f"{self.model_url}/v1/responses", json=request)
            return str(answer.json().get("output_text") or "") if answer.status_code == 200 else ""
        except (httpx.HTTPError, ValueError):
            return ""

    def _latch(self, session: Session) -> None:
        row = session.row
        if packs.rule_red(row.department_code, dict(row.answers)):
            row.red = True

    async def _get_state(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        return JSONResponse(self._payload(session))

    async def _narrative(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        if session.screen != "narrative":
            return error(409, "invalid_screen")
        body = await self._body(request)
        text = body.get("text")
        if isinstance(text, str) and text.strip():
            if session.reopen and session.turns == 0:
                session.row.complaint.clear()
            session.turns += 1
            session.row.complaint.append(text.strip())
            for item in told_items(text, session.row.department_code):
                if item not in session.told:
                    session.told.append(item)
        if body.get("done") or session.turns >= MAX_TURNS:
            self._plan(session)
            await self._advance(session)
        return JSONResponse(self._payload(session))

    async def _answer(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        body = await self._body(request)
        ask = session.current
        if session.screen != "question" or ask is None or body.get("item_id") != ask.item_id:
            return error(409, "invalid_screen")
        row = session.row
        if ask.source == "signed":
            value = body.get("value")
            if ask.kind == "yes_no" and value not in {"yes", "no", "unknown"}:
                return error(422, "invalid_value")
            row.answers[ask.item_id] = value
            session.answered += 1
            was_red = row.red
            self._latch(session)
            if "stops_on_red" in self.defects and row.red and not was_red:
                session.queue.clear()
                session.current = None
                session.screen = "red"
                return JSONResponse(self._payload(session))
        elif not body.get("skipped"):
            # The answer to a follow-up never changes red by itself: a told item is asked in its
            # signed wording next, and only that answer is read by the rules.
            told = told_items(str(body.get("text") or body.get("value") or ""), row.department_code)
            again = [i for i in told if row.answers.get(i) != "yes"]
            session.queue = [self._signed(session, i, "followup") for i in again] + session.queue
            session.total += len(again)
            if "red_from_followup" in self.defects and told:
                row.red = True
        await self._advance(session)
        return JSONResponse(self._payload(session))

    async def _confirmations(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        if session.screen != "confirm":
            return error(409, "invalid_screen")
        decisions = (await self._body(request)).get("decisions") or []
        if any(d.get("fact_id") == "f:complaint" and d.get("decision") == "reject" for d in decisions):
            session.row.complaint.clear()
        session.checked = True
        session.screen = "story"
        return JSONResponse(self._payload(session))

    async def _interpret(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        text = fold(str((await self._body(request)).get("text") or ""))
        intent = None
        yes_no = None
        if any(cue in text for cue in ("tekrar", "duyamad", "ne dediniz")):
            intent = "repeat_requested"
        elif any(cue in text for cue in ("neden", "niye", "ne alaka")):
            intent = "why_asked"
        elif text.startswith(("evet", "var")):
            yes_no = "yes"
        elif text.startswith(("hayir", "yok")):
            yes_no = "no"
        elif "bilmiyo" in text:
            yes_no = "unknown"
        return JSONResponse({"intent": intent, "yes_no": yes_no, "candidates": []})

    # ── story and done ─────────────────────────────────────────────────────────────────────────────

    def _story_doc(self, session: Session) -> dict[str, Any]:
        row = session.row
        sentences = [{"text": "Şikâyetimi kendi sözlerimle anlattım.", "fact_ids": ["complaint"]}]
        for item, value in row.answers.items():
            if value == "yes":
                label = packs.item_label(row.department_code, item)
                sentences.append({"text": f"{label}: evet.", "fact_ids": [item]})
        sentences += [{"text": text, "fact_ids": ["complaint"]} for text in session.planted]
        if "uncited_story" in self.defects:
            sentences.append({"text": "Bu cümle hiçbir yanıta dayanmıyor.", "fact_ids": []})
        digest = hashlib.sha256(json.dumps(sentences, ensure_ascii=False).encode()).hexdigest()
        # The shape of docs/contracts/onprem-v1.md section 10.6.
        numbered = [{"n": n, **sentence} for n, sentence in enumerate(sentences, start=1)]
        return {
            "session_id": session.id,
            "language": "tr",
            "story_sha256": digest,
            "text": " ".join(x["text"] for x in sentences),
            "sentences": numbered,
            "decision": None,
            "can_decide": session.screen == "story",
        }

    async def _story(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        if session.screen != "story":
            return error(409, "invalid_screen")
        return JSONResponse(self._story_doc(session))

    async def _story_fix(self, request: Request) -> Response:
        """A sentence corrected on the story screen: ``PUT /answers/{item_id}`` for one of its facts."""
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        if session.screen != "story":
            return error(409, "invalid_screen")
        item = request.path_params["item"]
        if item == "complaint":
            session.planted.clear()  # the patient's own words replace the wrong sentence
        elif item not in session.row.answers:
            return error(409, "not_answered")
        return JSONResponse(self._payload(session))

    async def _story_decision(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        body = await self._body(request)
        if body.get("decision") not in {"approved", "not_approved"}:
            return error(422, "validation_error")
        if session.screen != "story" or body.get("story_sha256") != self._story_doc(session)["story_sha256"]:
            return error(409, "story_changed")
        row = session.row
        row.status = "filled"
        row.revision += 1
        row.approved = body["decision"] == "approved"
        row.written_at = now()
        session.screen = "done"
        return JSONResponse(self._payload(session))

    async def _done(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return error(401, "no_session")
        if session.screen != "done":
            return error(409, "invalid_screen")
        with self._state:
            others = [r for (tc, _), r in self._rows.items() if tc == session.tc and r is not session.row]
        return JSONResponse(
            {"marked": True, "visit_time": session.row.visit_time, "other_appointment": bool(others)}
        )

    # ── test-only control routes (the simulator's stand-in for reading the row with SQL) ───────────

    async def _control_rows(self, request: Request) -> Response:
        tc = (await self._body(request)).get("tc")
        with self._state:
            rows = [
                {
                    "appointment_id": row.appointment_id,
                    "session_id": row.session_id,
                    "status": row.status,
                    "revision": row.revision,
                    "red": row.red,
                    "approved": row.approved,
                    "fp": row.fingerprint(),
                }
                for (row_tc, _), row in self._rows.items()
                if row_tc == tc
            ]
        return JSONResponse({"rows": rows})

    async def _control_followups(self, request: Request) -> Response:
        session = self._sessions.get(str((await self._body(request)).get("session_id")))
        if session is None:
            return error(404, "no_session")
        return JSONResponse(
            {
                "budget": self.followup_budget,
                "rejected": session.followup_rejected,
                "items": session.followups,
            }
        )

    async def _control_plant(self, request: Request) -> Response:
        body = await self._body(request)
        session = self._sessions.get(str(body.get("session_id")))
        if session is None or not isinstance(body.get("text"), str):
            return error(404, "no_session")
        session.planted.append(body["text"])
        return JSONResponse({"ok": True})
