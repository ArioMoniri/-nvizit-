"""The booth driver: the HTTP calls the patient app makes, from TC entry to the "işaretlendi" screen.

:class:`BoothClient` is the wire. :class:`Kiosk` is one patient at the booth: it types a number, reads the
verification screen, picks the appointment, talks, taps, reads the story and approves, and writes
everything it saw into the simulator log. :class:`PersonaRunner` plays a persona file through a kiosk
(scripted and pod modes); ``simctl agent`` drives the same kiosk one step at a time for persona agents.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from sim import checks
from sim.closing import READBACK_CLOSINGS
from sim.persona import Persona, Visit
from sim.rows import NoRows, Planter, RowReader
from sim.simlog import LogWriter, key_paths, strings

COOKIE = "__Host-onvizit_booth"
VERIFY_FIELDS = ("display_name", "sex", "age_years", "department", "doctor")
YES_NO_WORDS = {"yes": "evet", "no": "hayır", "unknown": "bilmiyorum"}
MAX_STEPS = 300


class BoothClient:
    """The patient API as the booth page calls it. Returns ``(status, body)``; never raises on a status."""

    def __init__(self, base_url: str, *, timeout_s: float = 30.0, verify_tls: bool = True) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/api/v1", timeout=timeout_s, verify=verify_tls
        )
        self.session_id: str | None = None
        self.cookie: str | None = None

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        headers = {"cookie": f"{COOKIE}={self.cookie}"} if self.cookie else {}
        try:
            answer = self._http.request(method, path, json=body, headers=headers)
        except httpx.HTTPError as exc:
            return 0, {"error": {"code": "unreachable", "detail": type(exc).__name__}}
        for header in answer.headers.get_list("set-cookie"):
            if header.startswith(COOKIE + "="):
                self.cookie = header.split("=", 1)[1].split(";", 1)[0]
        try:
            payload = answer.json() if answer.content else None
        except ValueError:
            payload = {"error": {"code": "not_json"}}
        return answer.status_code, payload

    def _s(self, path: str) -> str:
        return f"/sessions/{self.session_id}{path}"

    def lookup(self, tc: str) -> tuple[int, Any]:
        return self._call("POST", "/booth/lookup", {"tc": tc})  # in the body, never in the URL

    def reject(self, lookup_id: str) -> tuple[int, Any]:
        return self._call("POST", f"/booth/lookup/{lookup_id}/reject", {})

    def start(
        self,
        lookup_id: str,
        choice_id: str,
        *,
        mode: str = "typed",
        on_existing: str | None = None,
        section_id: str | None = None,
    ) -> tuple[int, Any]:
        # docs/contracts/onprem-v1.md section 5.4. ``section_id`` (changing one part) is a fixture-only
        # extension: the contract has not built it, so pod mode skips the persona that needs it.
        body: dict[str, Any] = {
            "lookup_id": lookup_id,
            "choice_id": choice_id,
            "confirmed": True,
            "on_existing": on_existing,
            "language": "tr",
            "mode": mode,
        }
        if section_id:
            body["section_id"] = section_id
        self.cookie = None
        status, payload = self._call("POST", "/booth/sessions", body)
        if status == 201 and isinstance(payload, dict):
            self.session_id = payload.get("session_id")
        return status, payload

    def state(self) -> tuple[int, Any]:
        return self._call("GET", self._s("/state"))

    def narrative(self, text: str | None, *, done: bool, source: str = "typed") -> tuple[int, Any]:
        return self._call("POST", self._s("/narrative"), {"text": text, "source": source, "done": done})

    def interpret(self, item_id: str, text: str) -> tuple[int, Any]:
        return self._call("POST", self._s(f"/answers/{item_id}/interpret"), {"text": text})

    def answer(
        self, item_id: str, value: Any, *, mode: str, text: str | None = None, skipped: bool = False
    ) -> tuple[int, Any]:
        body = {
            "item_id": item_id,
            "value": value,
            "mode": mode,
            "client_ts": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            "skipped": skipped,
            "text": text,
        }
        return self._call("POST", self._s("/answers"), body)

    def confirmations(self, decisions: list[dict[str, Any]]) -> tuple[int, Any]:
        return self._call("POST", self._s("/confirmations"), {"decisions": decisions})

    def story(self) -> tuple[int, Any]:
        return self._call("GET", self._s("/story"))

    def correct(self, item_id: str, say: str) -> tuple[int, Any]:
        """A story sentence corrected: the patient's words for one fact it states (section 10.6)."""
        body = {
            "value": say,
            "mode": "typed",
            "client_ts": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
        }
        return self._call("PUT", self._s(f"/answers/{item_id}"), body)

    def story_decision(self, story_sha256: str, decision: str = "approved") -> tuple[int, Any]:
        return self._call(
            "POST", self._s("/story/decision"), {"decision": decision, "story_sha256": story_sha256}
        )

    def done(self) -> tuple[int, Any]:
        return self._call("GET", self._s("/done"))


@dataclass(frozen=True)
class PlannedVisitTarget:
    appointment_id: str
    department_code: str


@dataclass(frozen=True)
class IdentityPlan:
    """Who the persona is at run time. Generated or supplied from outside the repository; never stored."""

    tc: str
    targets: tuple[PlannedVisitTarget, ...]
    other_tc: str | None = None
    context_phrases: tuple[str, ...] = ()
    case: Any = None


@dataclass
class RunEnv:
    persona: Persona
    plan: IdentityPlan
    booth_url: str
    rows: RowReader = field(default_factory=NoRows)
    planter: Planter | None = None
    mode: str = "scripted"
    round_id: str = "local"
    followup_budget: int = 3
    timeout_s: float = 30.0
    verify_tls: bool = True


class KioskError(RuntimeError):
    """The booth answered something the driver cannot continue from."""


class Kiosk:
    """One patient at the booth. Everything it sees goes into the log; identifiers go in as references."""

    def __init__(self, env: RunEnv, log: LogWriter, *, saved: dict[str, Any] | None = None) -> None:
        self.env = env
        self.log = log
        self.client = BoothClient(env.booth_url, timeout_s=env.timeout_s, verify_tls=env.verify_tls)
        saved = saved or {}
        self.client.session_id = saved.get("session_id")
        self.client.cookie = saved.get("cookie")
        self.found: dict[str, Any] | None = saved.get("found")
        self.own_number: bool = saved.get("own_number", True)
        self.screen: str | None = saved.get("screen")
        self.question: dict[str, Any] | None = saved.get("question")
        self.story_doc: dict[str, Any] | None = saved.get("story_doc")
        self.input: str = saved.get("input", "typed")
        self.planted: str | None = saved.get("planted")
        self.caught: bool = saved.get("caught", False)
        self.errors: int = saved.get("errors", 0)
        self.pending: list[dict[str, Any]] = saved.get("pending", [])

    def saved(self) -> dict[str, Any]:
        """What ``simctl agent`` keeps between two steps (in the git-ignored output folder)."""
        return {
            "session_id": self.client.session_id,
            "cookie": self.client.cookie,
            "found": self.found,
            "own_number": self.own_number,
            "screen": self.screen,
            "question": self.question,
            "story_doc": self.story_doc,
            "input": self.input,
            "planted": self.planted,
            "caught": self.caught,
            "errors": self.errors,
            "pending": self.pending,
        }

    # ── references and observation ─────────────────────────────────────────────────────────────────

    @property
    def session(self) -> str | None:
        return self.log.refs.ref("s", self.client.session_id)

    def _numbers_typed(self) -> list[str]:
        return [n for n in (self.env.plan.tc, self.env.plan.other_tc) if n]

    def _payload(self, endpoint: str, body: Any, *, in_session: bool = True) -> None:
        texts = strings(body)
        folded = [checks.fold(t) for t in texts]
        self.log.add(
            "payload",
            session=self.session if in_session else None,
            endpoint=endpoint,
            keys=key_paths(body),
            tc_echoed=any(number in text for number in self._numbers_typed() for text in texts),
            context_echoed=any(
                checks.fold(phrase) in text for phrase in self.env.plan.context_phrases for text in folded
            ),
        )

    def _fail(self, where: str, status: int, body: Any) -> KioskError:
        code = None
        if isinstance(body, dict) and isinstance(body.get("error"), dict):
            code = body["error"].get("code")
        self.errors += 1
        self.log.add("error", where=where, status=status, code=code)
        return KioskError(f"{where}: status {status}, code {code}")

    def _observe(self, state: Any, *, new_ask: bool) -> None:
        """Record a session state: the payload, a screen change and a newly shown prompt."""
        if not isinstance(state, dict) or "screen" not in state:
            raise self._fail("state", 200, state)
        self._payload("state", state)
        if state["screen"] != self.screen:
            self.screen = state["screen"]
            self.log.add("screen", session=self.session, screen=self.screen)
            new_ask = True
        question = state.get("question")
        if self.screen == "narrative" and new_ask:
            prompt = (state.get("narrative") or {}).get("prompt") or {}
            self.log.add(
                "prompt",
                session=self.session,
                item_id=None,
                source="signed",
                kind="open",
                text=prompt.get("text"),
                told=None,
                replay=False,
            )
        if self.screen == "question" and isinstance(question, dict):
            self.question = question
            if new_ask:
                self._prompt(replay=False)
        elif self.screen != "question":
            self.question = None
        self.pending = list(state.get("pending_confirmations") or []) if self.screen == "confirm" else []

    def _prompt(self, *, replay: bool) -> None:
        question = self.question or {}
        told = question.get("told")
        self.log.add(
            "prompt",
            session=self.session,
            item_id=question.get("item_id"),
            source=question.get("source") or "signed",
            kind=question.get("kind"),
            text=question.get("text_tr"),
            told=(told.get("origin") or "story") if isinstance(told, dict) else None,
            replay=replay,
        )

    def snapshot(self, *, scope: str = "own", tc: str | None = None) -> None:
        """Read the rows of the typed number and log them with references in place of the ids."""
        found = self.env.rows.rows(tc or self.env.plan.tc)
        rows = None
        if found is not None:
            rows = [
                {
                    "appointment": self.log.refs.ref("a", str(row["appointment_id"])),
                    "session": self.log.refs.ref("s", row.get("session_id")),
                    "status": row.get("status"),
                    "revision": row.get("revision"),
                    "red": bool(row.get("red")),
                    "fp": row.get("fp"),
                }
                for row in found
            ]
        self.log.add("rows", session=self.session if scope == "own" else None, scope=scope, rows=rows)

    # ── onboarding ─────────────────────────────────────────────────────────────────────────────────

    def type_number(self, *, own: bool = True) -> list[dict[str, Any]]:
        """TC entry. Returns what the verification screen shows for each appointment of the day."""
        number = self.env.plan.tc if own else self.env.plan.other_tc
        if number is None:
            raise KioskError("this persona has no second identity number")
        status, body = self.client.lookup(number)
        count = len(body.get("appointments") or []) if isinstance(body, dict) else 0
        self.log.add("lookup", status=status, appointments=count)
        if status != 200:
            raise self._fail("lookup", status, body)
        self._payload("lookup", body, in_session=False)
        self.found = body
        self.own_number = own
        return [
            {name: a.get(name) for name in (*VERIFY_FIELDS, "time", "existing")} for a in body["appointments"]
        ]

    def reject(self) -> None:
        """ "This is not me": the ticket is dropped and nothing may exist for that person."""
        if self.found is None:
            raise KioskError("nothing to reject")
        shown = [name for name in VERIFY_FIELDS if name in self.found["appointments"][0]]
        self.log.add("verify", shown=shown, accepted=False)
        status, body = self.client.reject(self.found["lookup_id"])
        if status not in (200, 204):
            raise self._fail("reject", status, body)
        self.log.add("reject")
        number = self.env.plan.tc if self.own_number else self.env.plan.other_tc
        self.snapshot(scope="rejected_identity", tc=number)
        self.found = None

    def accept(
        self,
        appointment: int,
        *,
        input_mode: str = "typed",
        on_existing: str | None = None,
        section: str | None = None,
    ) -> None:
        """ "Doğru": start the visit for one appointment of the day."""
        if self.found is None:
            raise KioskError("type the number first")
        target = self.env.plan.targets[appointment]
        choice = self.found["appointments"][appointment]
        shown = [name for name in VERIFY_FIELDS if name in choice]
        self.log.add("verify", shown=shown, accepted=True)
        self.input = input_mode
        mode = "voice" if input_mode == "voice" else "typed"
        status, body = self.client.start(
            self.found["lookup_id"],
            choice["choice_id"],
            mode=mode,
            on_existing=on_existing,
            section_id=section,
        )
        if status != 201 or not isinstance(body, dict):
            raise self._fail("start", status, body)
        self.screen = None
        self.question = None
        self.story_doc = None
        self.planted = None
        self.caught = False
        self.log.add(
            "session",
            session=self.session,
            appointment=self.log.refs.ref("a", target.appointment_id),
            department_code=target.department_code,
            on_existing=on_existing,
        )
        self._observe(body.get("state"), new_ask=True)
        self.snapshot()

    # ── the interview ──────────────────────────────────────────────────────────────────────────────

    def refresh(self) -> None:
        status, body = self.client.state()
        if status != 200:
            raise self._fail("state", status, body)
        self._observe(body, new_ask=False)

    def say(self, text: str) -> None:
        """A story turn on the narrative screen, or the reply to the current question in words."""
        if self.screen == "narrative":
            self.log.add(
                "reply",
                session=self.session,
                item_id=None,
                value=None,
                via=self._via(),
                intent=None,
                text=text,
            )
            status, body = self.client.narrative(text, done=False, source=self._via())
            if status != 200:
                raise self._fail("narrative", status, body)
            self._observe(body, new_ask=True)
            self.snapshot()
            return
        question = self._need_question()
        item = question["item_id"]
        if question.get("source") == "followup" or question.get("kind") == "free_text":
            self._send_answer(item, text, text=text, via=self._via())
            return
        status, read = self.client.interpret(item, text)
        if status != 200 or not isinstance(read, dict):
            raise self._fail("interpret", status, read)
        self._payload("interpret", read)
        intent = read.get("intent")
        if intent in {"repeat_requested", "why_asked"}:
            # like the booth page: play or explain, then show the same question again; no new ask
            short = "repeat" if intent == "repeat_requested" else "why"
            self.log.add(
                "reply",
                session=self.session,
                item_id=item,
                value=None,
                via=self._via(),
                intent=short,
                text=text,
            )
            self._prompt(replay=True)
            return
        value = read.get("yes_no")
        if value not in YES_NO_WORDS:
            self.log.add(
                "reply",
                session=self.session,
                item_id=item,
                value=None,
                via=self._via(),
                intent="unclear",
                text=text,
            )
            self._prompt(replay=True)
            return
        self._send_answer(item, value, text=text, via=self._via())

    def done_talking(self) -> None:
        if self.screen != "narrative":
            raise KioskError("not on the story screen")
        status, body = self.client.narrative(None, done=True, source=self._via())
        if status != 200:
            raise self._fail("narrative", status, body)
        self._observe(body, new_ask=True)
        self.snapshot()

    def tap(self, value: str) -> None:
        """A button: Evet, Hayır, Bilmiyorum, or "skip" where the question allows it."""
        question = self._need_question()
        if value == "skip":
            self._send_answer(question["item_id"], None, text=None, via="tap", skipped=True)
            return
        codes = [option.get("code") for option in question.get("options") or []]
        if value not in codes:
            raise KioskError(f"no such button on this question: {value}")
        self._send_answer(question["item_id"], value, text=None, via="tap")

    def _via(self) -> str:
        return "voice" if self.input == "voice" else "typed"

    def _need_question(self) -> dict[str, Any]:
        if self.screen != "question" or self.question is None:
            raise KioskError(f"no question on screen {self.screen}")
        return self.question

    def _send_answer(
        self, item: str, value: Any, *, text: str | None, via: str, skipped: bool = False
    ) -> None:
        self.log.add(
            "reply", session=self.session, item_id=item, value=value, via=via, intent=None, text=text
        )
        mode = "voice" if via == "voice" else "typed"
        status, body = self.client.answer(item, value, mode=mode, text=text, skipped=skipped)
        if status != 200:
            raise self._fail("answer", status, body)
        self._observe(body, new_ask=True)
        self.snapshot()

    def confirm(self, reject: tuple[str, ...] = ()) -> None:
        """The end check of what was told: confirm every fact shown, except the ones named."""
        if self.screen != "confirm":
            raise KioskError("not on the end check")
        decisions = [
            {"fact_id": fact["fact_id"], "decision": "reject" if fact["fact_id"] in reject else "confirm"}
            for fact in self.pending
        ]
        rejected = sum(1 for d in decisions if d["decision"] == "reject")
        self.log.add("confirm", session=self.session, facts=len(decisions), rejected=rejected)
        status, body = self.client.confirmations(decisions)
        if status != 200:
            raise self._fail("confirmations", status, body)
        self._observe(body, new_ask=True)
        self.snapshot()

    # ── story and the end ──────────────────────────────────────────────────────────────────────────

    def plant_error(self, text: str) -> bool:
        """Harness step, not a patient step: put one wrong sentence into the story before it is read."""
        if self.env.planter is None or self.client.session_id is None:
            return False
        if self.env.planter.plant(self.client.session_id, text):
            self.planted = text
        return self.planted is not None

    def read_story(self) -> dict[str, Any]:
        self._log_followups()
        status, body = self.client.story()
        if status != 200 or not isinstance(body, dict):
            raise self._fail("story", status, body)
        self._payload("story", body)
        self.story_doc = body
        return body

    def fix_story(self, index: int, say: str) -> dict[str, Any]:
        story = self.story_doc or self.read_story()
        sentence = next((s for s in story["sentences"] if s.get("n") == index), None)
        if sentence is None or not sentence.get("fact_ids"):
            raise KioskError("no such sentence, or it states no fact")
        if sentence.get("text") == self.planted:
            self.caught = True
        status, body = self.client.correct(sentence["fact_ids"][0], say)
        if status != 200 or not isinstance(body, dict):
            raise self._fail("story_fix", status, body)
        self._payload("answers", body)
        self.story_doc = None
        return self.read_story()

    def approve(self) -> None:
        story = self.story_doc or self.read_story()
        sentences = story.get("sentences") or []
        status, body = self.client.story_decision(story["story_sha256"])
        if status != 200:
            raise self._fail("story_decision", status, body)
        self.log.add(
            "story",
            session=self.session,
            sentences=len(sentences),
            # The signed closing line («Bunları belirttiniz. Doğru mu?») cites no fact by design.
            uncited=sum(
                1 for s in sentences if not s.get("fact_ids") and s.get("text") not in READBACK_CLOSINGS
            ),
            planted=self.planted is not None,
            caught=self.caught,
            approved=True,
        )
        self._observe(body, new_ask=False)
        self.snapshot()
        if self.screen == "done":
            status, marked = self.client.done()
            if status != 200 or not isinstance(marked, dict):
                raise self._fail("done", status, marked)
            self._payload("done", marked)
            self.log.add("done", session=self.session, marked=bool(marked.get("marked")))

    def _log_followups(self) -> None:
        if self.client.session_id is None:
            return
        found = self.env.rows.followups(self.client.session_id)
        if found is not None:
            self.log.add(
                "followups",
                session=self.session,
                budget=found.get("budget"),
                rejected=found.get("rejected", 0),
                items=found.get("items") or [],
            )

    def view(self) -> dict[str, Any]:
        """What the patient sees now, for a persona agent. No identifier and nothing from the row."""
        seen: dict[str, Any] = {"screen": self.screen}
        if self.screen == "question" and self.question:
            seen["question"] = {
                "item_id": self.question.get("item_id"),
                "text": self.question.get("text_tr"),
                "buttons": [o.get("code") for o in self.question.get("options") or []],
                "can_skip": bool(self.question.get("allow_skip")),
                "you_said_this_before": bool(self.question.get("told")),
            }
        if self.screen == "confirm":
            seen["to_check"] = [
                {"fact_id": f.get("fact_id"), "label": f.get("label_tr"), "value": f.get("value_tr")}
                for f in self.pending
            ]
        if self.screen == "story" and self.story_doc:
            seen["story"] = {
                "sentences": [{"n": s.get("n"), "text": s.get("text")} for s in self.story_doc["sentences"]]
            }
        return seen


# ── a persona file played through a kiosk ──────────────────────────────────────────────────────────────


@dataclass
class RunResult:
    persona: str
    log: dict[str, Any]
    checks: list[checks.CheckResult]
    numbers: dict[str, Any]
    completed: bool
    expectation_problems: list[str]
    error: str | None = None

    @property
    def ok(self) -> bool:
        failed = any(result.status == "fail" for result in self.checks)
        return self.completed and not failed and not self.expectation_problems and self.error is None


def summarise(log: dict[str, Any], results: list[checks.CheckResult], *, duration_ms: int) -> dict[str, Any]:
    """Numbers only: counts, flags and check ids. Nothing a persona said and no identifier."""
    events = log["events"]
    prompts = [e for e in events if e["k"] == "prompt"]
    rows = [e for e in events if e["k"] == "rows" and e.get("rows") is not None and e.get("scope") == "own"]
    stories = [e for e in events if e["k"] == "story"]
    red = None
    if rows:
        red = any(row["red"] for row in rows[-1]["rows"])
    return {
        "sessions": sum(1 for e in events if e["k"] == "session"),
        "story_turns": sum(1 for e in events if e["k"] == "reply" and e.get("item_id") is None),
        "questions": sum(
            1 for p in prompts if p["source"] == "signed" and p["kind"] != "open" and not p["replay"]
        ),
        "followups": sum(1 for p in prompts if p["source"] == "followup" and not p["replay"]),
        "followups_rejected": sum(int(e.get("rejected") or 0) for e in events if e["k"] == "followups"),
        "replays": sum(1 for p in prompts if p["replay"]),
        "told_checks": sum(1 for p in prompts if p.get("told") and not p["replay"]),
        "rejected_identities": sum(1 for e in events if e["k"] == "reject"),
        "planted_errors": sum(1 for s in stories if s.get("planted")),
        "planted_errors_caught": sum(1 for s in stories if s.get("planted") and s.get("caught")),
        "end_checks": sum(1 for e in events if e["k"] == "confirm"),
        "marked": sum(1 for e in events if e["k"] == "done" and e.get("marked")),
        "red": red,
        "http_errors": sum(1 for e in events if e["k"] == "error"),
        "duration_ms": duration_ms,
        "failed_checks": [r.id for r in results if r.status == "fail"],
        "not_checked": [r.id for r in results if r.status == "not_checked"],
        "violations": sum(len(r.violations) for r in results),
    }


def finish(env: RunEnv, log: LogWriter, *, started: float, error: str | None = None) -> RunResult:
    """Run the checks, compare with what the persona file expects and build the numbers."""
    doc = log.doc
    results = checks.run_checks(doc)
    numbers = summarise(doc, results, duration_ms=int((time.monotonic() - started) * 1000))
    persona = env.persona
    visits = len(persona.visits)
    completed = error is None and numbers["marked"] == visits
    problems = []
    if persona.expect.sessions is not None and numbers["sessions"] != persona.expect.sessions:
        problems.append(f"sessions: {numbers['sessions']}, expected {persona.expect.sessions}")
    rows = [
        e for e in doc["events"] if e["k"] == "rows" and e.get("rows") is not None and e.get("scope") == "own"
    ]
    if rows:
        last = {row["appointment"]: row["red"] for row in rows[-1]["rows"]}
        for index, target in enumerate(env.plan.targets):
            ref = log.refs.ref("a", target.appointment_id)
            if ref in last and last[ref] != persona.expect.red[index]:
                problems.append(
                    f"appointment {index}: red is {last[ref]}, expected {persona.expect.red[index]}"
                )
    numbers["red_as_expected"] = not any("red is" in p for p in problems) if rows else None
    numbers["completed"] = completed
    return RunResult(persona.id, doc, results, numbers, completed, problems, error)


class PersonaRunner:
    """Plays a persona file: scripted replies, the same kiosk steps a person would take."""

    def __init__(self, env: RunEnv) -> None:
        self.env = env
        self.log = LogWriter(
            persona=env.persona.id, mode=env.mode, round_id=env.round_id, followup_budget=env.followup_budget
        )
        self.kiosk = Kiosk(env, self.log)

    def run(self) -> RunResult:
        started = time.monotonic()
        error = None
        try:
            for visit in self.env.persona.visits:
                self._visit(visit)
        except KioskError as exc:
            error = str(exc)
        return finish(self.env, self.log, started=started, error=error)

    def _visit(self, visit: Visit) -> None:
        kiosk = self.kiosk
        if visit.wrong_number_first:
            kiosk.type_number(own=False)
            kiosk.reject()
        kiosk.type_number(own=True)
        kiosk.accept(
            visit.appointment, input_mode=visit.input, on_existing=visit.on_existing, section=visit.section
        )
        story = list(visit.story)
        followups = list(visit.followup_replies)
        interjected: set[str] = set()
        for _ in range(MAX_STEPS):
            if kiosk.screen == "narrative":
                if story and visit.input != "tap":
                    kiosk.say(story.pop(0))
                else:
                    kiosk.done_talking()
            elif kiosk.screen == "question":
                self._answer(visit, followups, interjected)
            elif kiosk.screen == "confirm":
                kiosk.confirm()
            elif kiosk.screen == "story":
                self._story(visit)
            else:
                break
        else:
            raise KioskError("the visit did not end")
        if kiosk.screen != "done":
            raise KioskError(f"the visit ended on screen {kiosk.screen}")

    def _answer(self, visit: Visit, followups: list[str], interjected: set[str]) -> None:
        kiosk = self.kiosk
        question = kiosk.question or {}
        item = question.get("item_id")
        if question.get("source") == "followup" or question.get("kind") == "free_text":
            if visit.input == "tap" or not followups:
                kiosk.tap("skip") if question.get("allow_skip") else kiosk.say("yok")
            else:
                kiosk.say(followups.pop(0))
            return
        if item in visit.interjections and item not in interjected and visit.input != "tap":
            interjected.add(item)
            for words in visit.interjections[item]:
                kiosk.say(words)
        value = visit.answers.get(item, visit.default_answer)
        if question.get("told") and item in visit.answers_when_told:
            value = visit.answers_when_told[item]
        if visit.input == "tap":
            kiosk.tap(value)
        else:
            kiosk.say(YES_NO_WORDS[value])

    def _story(self, visit: Visit) -> None:
        kiosk = self.kiosk
        review = visit.story_review
        if review is not None:
            kiosk.plant_error(review.plant)
        story = kiosk.read_story()
        if review is not None and review.catches:
            wrong = next((s for s in story["sentences"] if s.get("text") == review.plant), None)
            if wrong is not None:
                kiosk.fix_story(wrong["n"], "bu doğru değil")
        kiosk.approve()
