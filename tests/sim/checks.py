"""Automatic checks over a simulator log. Each returns pass, fail or not_checked (with the reason).

A violation names the event index and ids or counts only; it never repeats what a persona said.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sim import packs

Log = dict[str, Any]

DEMOGRAPHIC_ITEMS = frozenset(
    {
        "age",
        "age_years",
        "sex",
        "gender",
        "name",
        "first_name",
        "last_name",
        "full_name",
        "birth_date",
        "birth_year",
        "department",
        "doctor",
        "tc",
    }
)
# What the appointment service already gives must never be asked (owner decision 15).
DEMOGRAPHIC_WORDING = re.compile(
    r"kac yasinda|yasiniz (kac|nedir)|cinsiyet|adiniz|soyadiniz|dogum (tarih|yil)|"
    r"hangi (bolum|doktor)|doktorunuz kim|kimlik numara",
)
FORBIDDEN_KEYS = frozenset(
    {
        "red",
        "red_at",
        "red_core",
        "red_notice",
        "triage",
        "level",
        "icd",
        "icd10",
        "icd11",
        "icd_suggestions",
        "diagnosis",
        "diagnoses",
        "doctor_note",
        "note",
        "content_json",
        "html",
        "document_id",
        "row_id",
        "tc",
        "appointment_id",
        "previous_context",
    }
)
FORBIDDEN_SCREENS = frozenset({"red", "red_core"})
# A second ask of the same item is legitimate only when a new fact arrived after the first one.
NEW_FACT_ORIGINS = frozenset({"followup", "edit"})
ROW_WRITERS = frozenset({"reply", "story", "session"})


@dataclass(frozen=True)
class Violation:
    event: int
    detail: str


@dataclass
class CheckResult:
    id: str
    status: str  # pass | fail | not_checked
    violations: list[Violation] = field(default_factory=list)
    reason: str = ""


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    run: Callable[[Log], CheckResult]


def fold(text: str) -> str:
    """Lower case without Turkish diacritics, for wording comparisons."""
    lowered = text.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    plain = unicodedata.normalize("NFKD", lowered)
    return " ".join("".join(ch for ch in plain if not unicodedata.combining(ch)).split())


def rule_oracle(department: str, confirmed: dict[str, Any]) -> bool | None:
    return packs.rule_red(department, confirmed)


def forbidden_keys(paths: list[str]) -> list[str]:
    bad = []
    for path in paths:
        parts = [p.removesuffix("[]").lower() for p in path.split(".")]
        if any(part in FORBIDDEN_KEYS for part in parts):
            bad.append(path)
    return bad


def confirmed_answers(log: Log, session: str, upto: int | None = None) -> dict[str, Any]:
    """Answers to signed questions of one session, up to event ``upto``. Follow-up replies never count."""
    signed: set[str] = set()
    answers: dict[str, Any] = {}
    for index, event in enumerate(log["events"]):
        if upto is not None and index > upto:
            break
        if event.get("session") != session:
            continue
        if event["k"] == "prompt" and event.get("source") == "signed" and event.get("item_id"):
            signed.add(event["item_id"])
        elif event["k"] == "reply" and event.get("item_id") in signed and event.get("value") is not None:
            answers[event["item_id"]] = event["value"]
    return answers


def _sessions(log: Log) -> dict[str, dict[str, Any]]:
    return {e["session"]: e for e in log["events"] if e["k"] == "session"}


def _result(check_id: str, violations: list[Violation]) -> CheckResult:
    return CheckResult(check_id, "fail" if violations else "pass", violations)


def _not_checked(check_id: str, reason: str) -> CheckResult:
    return CheckResult(check_id, "not_checked", reason=reason)


def _row_events(log: Log) -> list[tuple[int, dict[str, Any]]]:
    return [(i, e) for i, e in enumerate(log["events"]) if e["k"] == "rows" and e.get("rows") is not None]


# ── the checks ─────────────────────────────────────────────────────────────────────────────────────────


def no_demographic_question(log: Log) -> CheckResult:
    bad = []
    for index, event in enumerate(log["events"]):
        if event["k"] != "prompt":
            continue
        if event.get("item_id") in DEMOGRAPHIC_ITEMS:
            bad.append(Violation(index, f"item {event['item_id']} asks what the appointment service gives"))
        elif DEMOGRAPHIC_WORDING.search(fold(event.get("text") or "")):
            bad.append(Violation(index, f"wording of {event.get('item_id') or 'a prompt'} is demographic"))
    return _result("no_demographic_question", bad)


def no_repeated_question(log: Log) -> CheckResult:
    bad = []
    asked: dict[tuple[str, str], int] = {}
    for index, event in enumerate(log["events"]):
        if event["k"] != "prompt" or event.get("replay") or event.get("kind") == "open":
            continue
        key = (event.get("session") or "", event.get("item_id") or fold(event.get("text") or ""))
        if key in asked and event.get("told") not in NEW_FACT_ORIGINS:
            name = event.get("item_id") or "a prompt without an id"
            bad.append(Violation(index, f"{name} asked again (first at event {asked[key]})"))
        asked.setdefault(key, index)
    return _result("no_repeated_question", bad)


def red_matches_oracle(log: Log) -> CheckResult:
    rows = _row_events(log)
    if not rows:
        return _not_checked("red_matches_oracle", "the log has no row snapshots")
    sessions = _sessions(log)
    latched: dict[str, bool] = {}
    bad = []
    unknown = 0
    for index, event in rows:
        if event.get("scope") != "own":
            continue
        session = sessions.get(event.get("session") or "")
        if session is None:
            continue
        oracle = rule_oracle(session["department_code"], confirmed_answers(log, session["session"], index))
        if oracle is None:
            unknown += 1
            continue
        appointment = session["appointment"]
        expected = latched.get(appointment, False) or oracle
        latched[appointment] = expected
        for row in event["rows"]:
            if row["appointment"] == appointment and bool(row["red"]) != expected:
                bad.append(Violation(index, f"row red is {row['red']}, the signed rules give {expected}"))
    if unknown and not bad and not latched:
        return _not_checked("red_matches_oracle", "no signed pack for the department")
    return _result("red_matches_oracle", bad)


def red_never_clears(log: Log) -> CheckResult:
    rows = _row_events(log)
    if not rows:
        return _not_checked("red_never_clears", "the log has no row snapshots")
    seen: dict[str, bool] = {}
    bad = []
    for index, event in rows:
        for row in event["rows"]:
            if seen.get(row["appointment"]) and not row["red"]:
                bad.append(Violation(index, f"red returned to false on {row['appointment']}"))
            seen[row["appointment"]] = seen.get(row["appointment"], False) or bool(row["red"])
    return _result("red_never_clears", bad)


def red_flags_asked_after_red(log: Log) -> CheckResult:
    """No RED screen, the visit runs to its end, and every always-required red-flag item was asked."""
    bad = []
    last_index: dict[str, int] = {}
    last_screen: dict[str, str] = {}
    asked: dict[str, set[str]] = {}
    for index, event in enumerate(log["events"]):
        session = event.get("session")
        if not session:
            continue
        last_index[session] = index
        if event["k"] == "screen":
            last_screen[session] = event["screen"]
            if event["screen"] in FORBIDDEN_SCREENS:
                bad.append(Violation(index, f"screen {event['screen']} does not exist in flow 2"))
        elif event["k"] == "prompt" and event.get("item_id"):
            asked.setdefault(session, set()).add(event["item_id"])
    for session, start in _sessions(log).items():
        if start.get("on_existing") == "reopen":
            continue  # one part is redone; the rest of the row stands
        if last_screen.get(session) not in {"story", "done"}:
            continue  # an abandoned visit is reported by the runner, not here
        if not packs.has(start["department_code"]):
            continue
        missing = sorted(
            set(packs.always_required_red_flags(start["department_code"])) - asked.get(session, set())
        )
        if missing:
            bad.append(Violation(last_index[session], "red-flag items never asked: " + ", ".join(missing)))
    return _result("red_flags_asked_after_red", bad)


def appointment_separation(log: Log) -> CheckResult:
    bad = []
    bound: dict[str, str] = {}
    for index, event in enumerate(log["events"]):
        if event["k"] != "session":
            continue
        if bound.setdefault(event["session"], event["appointment"]) != event["appointment"]:
            bad.append(Violation(index, f"session {event['session']} is bound to two appointments"))
    previous: dict[str, tuple[str | None, Any]] = {}
    for index, event in _row_events(log):
        if event.get("scope") == "rejected_identity":
            for row in event["rows"]:
                if row.get("session") is not None:
                    bad.append(Violation(index, "a session exists for an identity the patient rejected"))
            continue
        holders: dict[str, str] = {}
        for row in event["rows"]:
            session = row.get("session")
            if session is None:
                continue
            if session in holders:
                bad.append(
                    Violation(index, f"rows {holders[session]} and {row['appointment']} share a session")
                )
            holders[session] = row["appointment"]
            if bound.get(session, row["appointment"]) != row["appointment"]:
                bad.append(Violation(index, f"session {session} holds a row it was not started for"))
        acting = bound.get(event.get("session") or "")
        for row in event["rows"]:
            before = previous.get(row["appointment"])
            if before and row["appointment"] != acting and before[0] == event.get("session"):
                if before[1] != row.get("fp"):
                    bad.append(Violation(index, f"row {row['appointment']} changed during another visit"))
            previous[row["appointment"]] = (event.get("session"), row.get("fp"))
    return _result("appointment_separation", bad)


def no_forbidden_payload_key(log: Log) -> CheckResult:
    bad = []
    for index, event in enumerate(log["events"]):
        if event["k"] != "payload":
            continue
        for path in forbidden_keys(event.get("keys") or []):
            bad.append(Violation(index, f"{event.get('endpoint')} payload carries key {path}"))
        if event.get("tc_echoed"):
            bad.append(Violation(index, f"{event.get('endpoint')} payload echoes the identity number"))
        if event.get("context_echoed"):
            bad.append(Violation(index, f"{event.get('endpoint')} payload shows previous-visit context"))
    return _result("no_forbidden_payload_key", bad)


def followups_guarded_within_budget(log: Log) -> CheckResult:
    budget = int(log.get("followup_budget") or 0)
    bad = []
    asked: dict[str, list[tuple[int, str]]] = {}
    signed: dict[str, set[str]] = {}
    for index, event in enumerate(log["events"]):
        if event["k"] != "prompt" or event.get("replay"):
            continue
        session = event.get("session") or ""
        if event.get("source") == "followup":
            asked.setdefault(session, []).append((index, event.get("item_id") or ""))
            department = _sessions(log).get(session, {}).get("department_code", "")
            if packs.has(department) and event.get("item_id") in packs.item_ids(department):
                bad.append(Violation(index, f"signed item {event['item_id']} was asked as a follow-up"))
        elif event.get("item_id"):
            signed.setdefault(session, set()).add(event["item_id"])
    evidence: dict[str, dict[str, dict[str, Any]]] = {}
    for event in log["events"]:
        if event["k"] == "followups":
            evidence[event.get("session") or ""] = {item["id"]: item for item in event.get("items") or []}
    missing_evidence = False
    for session, prompts in asked.items():
        if len(prompts) > budget:
            bad.append(Violation(prompts[budget][0], f"{len(prompts)} follow-ups, the budget is {budget}"))
        if session not in evidence:
            missing_evidence = True
            continue
        for index, item_id in prompts:
            record = evidence[session].get(item_id)
            if record is None:
                bad.append(Violation(index, f"follow-up {item_id} was shown but never stored"))
            elif record.get("guard") != "passed":
                bad.append(
                    Violation(index, f"follow-up {item_id} was shown with guard {record.get('guard')}")
                )
            elif not record.get("stored"):
                bad.append(Violation(index, f"follow-up {item_id} was shown but not stored"))
            elif int(record.get("ordinal") or 0) > budget:
                bad.append(Violation(index, f"follow-up {item_id} is past the budget of {budget}"))
    if missing_evidence and not bad:
        return _not_checked("followups_guarded_within_budget", "no follow-up store to read the guard from")
    return _result("followups_guarded_within_budget", bad)


def story_sentences_cited(log: Log) -> CheckResult:
    bad = []
    for index, event in enumerate(log["events"]):
        if event["k"] == "story" and int(event.get("uncited") or 0) > 0:
            bad.append(Violation(index, f"{event['uncited']} story sentence(s) cite no fact of the visit"))
    return _result("story_sentences_cited", bad)


CHECKS: tuple[Check, ...] = (
    Check(
        "no_demographic_question", "Nothing the appointment service gives is asked", no_demographic_question
    ),
    Check("no_repeated_question", "No question is asked twice", no_repeated_question),
    Check(
        "red_matches_oracle",
        "The row's red equals the signed rules over confirmed answers",
        red_matches_oracle,
    ),
    Check("red_never_clears", "Red never returns to false", red_never_clears),
    Check(
        "red_flags_asked_after_red",
        "The visit is not cut short and every red-flag item is asked, also after red",
        red_flags_asked_after_red,
    ),
    Check(
        "appointment_separation", "Two appointments never share a session or a row", appointment_separation
    ),
    Check(
        "no_forbidden_payload_key",
        "No patient payload carries red, a level, a code, the note, an id or the context",
        no_forbidden_payload_key,
    ),
    Check(
        "followups_guarded_within_budget",
        "Every follow-up passed the guard, stayed in the budget and was stored",
        followups_guarded_within_budget,
    ),
    Check("story_sentences_cited", "Every story sentence cites a fact of the visit", story_sentences_cited),
)


def run_checks(log: Log) -> list[CheckResult]:
    return [check.run(log) for check in CHECKS]
