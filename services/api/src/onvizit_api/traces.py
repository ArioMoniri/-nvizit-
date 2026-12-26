"""Anonymised conversation traces for the admin panel (RB-50, contract section 16).

A trace is what one booth session looked like from the inside, to find the questions that go wrong: the
screens in order, each question as it was put (item id, wording id, the signed words, who said it), each
reply of the patient **de-identified** (:func:`deidentify`) with how it was read (value, confidence,
unread, premise denied, needs a check), what was recorded, red, and every model call (lane, latency,
validator verdict, the shape of its answer; never its text, never a model name).

No link to the visit: the trace has a random id and no session id, pre-visit row, TC number or name. While
the session is live, ``group_hash`` (an HMAC of the session id under a key derived from the code hasher) and
``opened_at`` find the trace again for the next turn; both, with the cursor, are cleared when the session
ends and at the latest :data:`LINK_TTL` after the trace opened (:func:`retention_round`). After that nothing
leads back to the session. A withdrawal of the health-data consent deletes the trace while it can be found.
Times are milliseconds since the trace opened; the trace keeps its day only.

On the pod only (``traces.enabled``, runtime settings); the cloud profile has no runtime settings and records
none. A failure here never costs the patient's turn: every write runs in its own savepoint and is logged by
the exception's type only.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
import uuid
import weakref
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from onvizit_protocols import identity_number
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.anonymise import PLACEHOLDERS, anonymise, fold_tr, mask_contacts
from onvizit_api.canonical import sha256_hex, utcnow
from onvizit_api.engine_adapter import department_code, triage_of
from onvizit_api.models import ConversationTrace, ConversationTraceEvent, LineReport
from onvizit_api.vault import parse_text_ref

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded

logger = logging.getLogger("onvizit.traces")

SCHEMA = "onvizit.conversation_trace.v1"
KINDS = (
    "screen",
    "prompt",
    "question",
    "reply",
    "answer",
    "side_question",
    "premise_check",
    "red",
    "model_call",
    "end",
    "timing",
)
#: What the booth measures and sends as ``timing`` events (RB-57): a pre-made clip's or a live line's time
#: to first audio, a speech-to-text turn (the last words heard to their final text), and a line heard neither
#: from its clip nor live (`silent`, ms 0).
TIMING_ROUTES = ("clip", "live_tts", "stt", "silent")
#: Categories of a line report (RB-57).
#: The reasons of the booth's "Sorun bildir" sheet (migration 0029), then an older booth's two.
REPORT_CATEGORIES = (
    "no_sound",
    "pronunciation",
    "not_understood",
    "misheard",
    "slow",
    "display",
    "other",
    "question",
    "media",
)
#: The reason that also raises the speech (TTS) alert of the "Bağlantılar" page.
NO_SOUND = "no_sound"
NOTE_MAX = 200
SPEAKERS = ("viva", "vida", "vela")
#: The longest the session link of a trace is kept (a session that never ends is sealed by the job).
LINK_TTL = timedelta(hours=24)
RETENTION_INTERVAL_S = 3600
#: The retention loop's name in the job records (``onvizit_obs.jobruns``).
RETENTION_JOB = "traces"
#: Most characters of one de-identified text kept in an event.
TEXT_MAX = 2000
#: Model verdicts that count as a model error, beside a call that did not answer.
ERROR_VERDICTS = frozenset({"invalid", "refused"})
_DOMAIN = b"onvizit-conversation-trace\x00"
_KEYS: weakref.WeakKeyDictionary[Any, bytes] = weakref.WeakKeyDictionary()
#: Item-id prefixes of the lines that are not signed pack questions.
_PREMISE, _FOLLOWUP, _CLOSING = "pc-", "fu-", "dq-"
#: Session events whose answer the trace records, beside ``answer_recorded``.
_ANSWERS = ("premise_check_answered", "followup_answered", "closing_question_answered")


def deidentify(text: str, identifiers: Iterable[str] = ()) -> str:
    """``text`` as a trace keeps it: the cross-border anonymiser (the patient's own identifiers, names,
    TC and other long numbers, phone numbers, e-mail and postal addresses, full dates), an identity
    number said in groups or digit by digit, and a third person's first name said in passing
    (:func:`mask_names`); at most :data:`TEXT_MAX` characters. Sim review r30 (T2): the contact masking of the
    stored text first (:func:`~onvizit_api.anonymise.mask_contacts`), so an e-mail address said aloud or
    with spaces around "@" and a phone number said digit by digit or in number words are masked too."""
    out = identity_number.mask(anonymise(mask_contacts(text), identifiers), PLACEHOLDERS["id"])
    return mask_names(out)[:TEXT_MAX]


# Sim review r28 R5: a third person's first name said in passing ("kızım Ayşe", "eşim Mehmet", "hemşire Ayşe
# hanım", "Ali Bey'e sordum"). The anonymiser masks two capitalised words in a row and the patient's own
# identifiers; a single name is found by its context. There is no name lexicon in the product, so a name is
# a capitalised word right after a relative word or a title, or the word right before an honorific (any
# case, except a role or a pronoun: "doktor bey", "hemşire hanım", "o hanım"). Folded words (``fold_tr``).
_TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
#: A relative, possessed ("kızım", "eşimin", "annesi", "oğlumuz", "arkadaşıma").
_KIN_POSSESSED = re.compile(
    r"^(?:kiz|ogl|es|anne|baba|anneanne|babaanne|dede|nine|kardes|abla|abi|agabey|teyze|hala|amca|day"
    r"|torun|yegen|kuzen|gelin|damad|nisanli|sevgili|arkadas|komsu|koca|kari|cocug|bebeg)"
    r"(?:m|im|um|i|u|si|su|imiz|umuz|miz|muz)"
    r"(?:nin|nun|in|un|e|a|ye|ya|i|u|yi|yu|de|da|den|dan|le|la|yle|yla)?$"
)
#: A title or role said before a name ("doktor Mehmet", "Dr. Ayşe", "hemşire Zeynep", "Sayın Ali").
_TITLE = frozenset(
    {"dr", "doktor", "doktorum", "hemsire", "hemsirem", "hoca", "hocam", "sayin", "ebe", "bay", "bayan"}
)
#: "Her name is" after a relative or a title ("eşimin adı Selin", "kızımın ismi Ece").
_NAMED = frozenset({"adi", "ismi"})
#: Honorifics said after a name ("Ayşe Hanım", "ali bey", "Fatma abla", "Hasan amca").
_HONORIFIC = re.compile(
    r"^(?:hanim|hanimefendi|bey|beyefendi|efendi|hoca|hocam|abla|abi|teyze|amca|dayi)(?:['’]\w+|\w{0,4})$"
)
#: Words before an honorific that are no name: a role, a pronoun, an article ("doktor bey", "o hanım").
_NOT_NAME = frozenset(
    {
        "doktor", "dr", "hemsire", "hoca", "hocam", "ebe", "eczaci", "komsu", "komsumuz", "ev", "genc",
        "yasli", "bir", "o", "bu", "su", "sayin", "kadin", "adam", "teyze", "amca", "abla", "abi", "hanim",
        "bey", "ve", "ile", "de", "da", "ki", "ama", "nurse", "doctor", "gorevli", "kayit", "danisma",
        "guvenlik",
    }
)  # fmt: skip


def mask_names(text: str) -> str:
    """Sim review r28 R5: ``text`` with a third person's first name said in passing replaced by the name
    placeholder: a capitalised word right after a possessed relative word or a title ("kızım Ayşe", "eşim
    Mehmet", "doktor Ali") or after their "adı" / "ismi" ("eşimin adı Selin"), and the word right before an
    honorific ("Ayşe Hanım", "ali bey", "Mehmet Bey'e"; never a role or a pronoun: "doktor bey", "o hanım").
    Clinical words are kept: a drug's brand name ("Coumadin") is never masked without such a context."""
    tokens = list(_TOKEN.finditer(text))
    folded = [fold_tr(m.group()).split("'")[0].split("’")[0] for m in tokens]
    spans: list[tuple[int, int]] = []

    def person(j: int) -> bool:
        return j >= 0 and (_KIN_POSSESSED.match(folded[j]) is not None or folded[j] in _TITLE)

    for k, m in enumerate(tokens):
        gap = text[tokens[k - 1].end() : m.start()].strip() if k > 0 else None
        if (
            m.group()[0].isupper()
            and (gap == "" or (gap == "." and folded[k - 1] == "dr"))  # never across a full stop but "Dr."
            # "kızım Ayşe", "doktor Ali"; "eşimin adı Selin" (a relative's or a titled person's name)
            and (person(k - 1) or (folded[k - 1] in _NAMED and person(k - 2)))
        ):
            spans.append((m.start(), m.end()))
        elif (
            k + 1 < len(tokens)
            and _HONORIFIC.match(fold_tr(tokens[k + 1].group()))
            and text[m.end() : tokens[k + 1].start()].strip() == ""
            and folded[k] not in _NOT_NAME
            and not _KIN_POSSESSED.match(folded[k])
            and (m.group()[0].isupper() or folded[k + 1].startswith(("hanim", "bey", "efendi")))
        ):
            spans.append((m.start(), m.end()))
    for start, end in reversed(spans):
        text = f"{text[:start]}{PLACEHOLDERS['name']}{text[end:]}"
    return text


async def enabled(svc: BoothService) -> bool:
    live = svc.s.live
    return live is not None and bool((await live.get()).get("traces.enabled"))


async def _group(svc: BoothService, session_id: uuid.UUID) -> str:
    hasher = svc.s.code_hasher
    key = _KEYS.get(hasher)
    if key is None:
        key = bytes.fromhex(await hasher.digest(_DOMAIN + b"key"))
        _KEYS[hasher] = key
    return hmac.new(key, _DOMAIN + session_id.bytes, hashlib.sha256).hexdigest()


class _Writer:
    """The open trace row and the events this call adds to it."""

    def __init__(self, db: AsyncSession, row: ConversationTrace) -> None:
        self.db, self.row = db, row
        self.cursor: dict[str, Any] = dict(row.cursor or {})

    def add(
        self,
        kind: str,
        *,
        at: datetime | None = None,
        item_id: Any = None,
        wording_id: str | None = None,
        speaker: Any = None,
        **data: Any,
    ) -> None:
        n = int(self.cursor.get("n") or 0) + 1
        self.cursor["n"] = n
        opened = self.row.opened_at or utcnow()
        self.db.add(
            ConversationTraceEvent(
                trace_id=self.row.id,
                seq=n,
                kind=kind,
                t_ms=max(0, int(((at or utcnow()) - opened).total_seconds() * 1000)),
                item_id=str(item_id)[:64] if item_id else None,
                wording_id=wording_id,
                speaker=speaker if speaker in SPEAKERS else None,
                data={k: v for k, v in data.items() if v is not None},
            )
        )

    async def done(self) -> None:
        if self.row.group_hash is not None:
            self.row.cursor = self.cursor
        await self.db.flush()


async def _open(svc: BoothService, db: AsyncSession, loaded: Loaded, *, create: bool) -> _Writer | None:
    group = await _group(svc, loaded.session_id)
    # Another request of the same session holding the trace (a poll while a reply is read) is never
    # waited for: this call adds nothing, and the next one catches up from the cursor.
    query = select(ConversationTrace).where(ConversationTrace.group_hash == group)
    row = (await db.execute(query.with_for_update(skip_locked=True))).scalar_one_or_none()
    if row is None:
        if not create or loaded.closed:
            return None
        held = select(ConversationTrace.id).where(ConversationTrace.group_hash == group)
        if (await db.execute(held)).first():
            return None  # it exists and is locked
        now = utcnow()
        row = ConversationTrace(
            id=uuid.uuid4(),
            group_hash=group,
            opened_at=now,
            cursor={"seq": 0, "n": 0},
            started_on=now.date(),
            language=svc.language_of(loaded),
            red=False,
            closed=False,
            **dict.fromkeys(COUNTS, 0),
        )
        db.add(row)
        await db.flush()
    return _Writer(db, row)


COUNTS = (
    "questions",
    "replies",
    "unread",
    "reasks",
    "premise_denials",
    "side_questions",
    "model_calls",
    "model_errors",
)


def _count(row: ConversationTrace, name: str) -> None:
    setattr(row, name, int(getattr(row, name) or 0) + 1)


async def _guarded(svc: BoothService, db: AsyncSession, loaded: Loaded, fn: Any, *args: Any) -> None:
    try:
        if not await enabled(svc):
            return
        async with db.begin_nested():
            await fn(svc, db, loaded, *args)
    except Exception as exc:  # noqa: BLE001 - a trace never costs the patient's turn
        logger.warning("trace_write_failed step=%s error=%s", fn.__name__.lstrip("_"), type(exc).__name__)


# ------------------------------------------------------------------ what the booth showed


async def observe(svc: BoothService, db: AsyncSession, loaded: Loaded, state: Mapping[str, Any]) -> None:
    """After each rendered session state: the session events since the last call, then what changed on
    screen (the screen, the question or line on it, the story's follow prompt, red)."""
    await _guarded(svc, db, loaded, _observe, state)


async def _observe(svc: BoothService, db: AsyncSession, loaded: Loaded, state: Mapping[str, Any]) -> None:
    w = await _open(svc, db, loaded, create=True)
    if w is None:
        return
    row, cur = w.row, w.cursor
    if any(
        e.type == "session_closed" and e.payload.get("reason") == "consent_withdrawn"
        for e in loaded.events
        if e.seq > int(cur.get("seq") or 0)
    ):
        # The patient withdrew the consent to health data: the trace goes while it can still be found.
        await db.delete(row)
        await db.flush()
        return
    row.department = department_code(loaded.state) or row.department
    idents: list[str] | None = None
    for e in loaded.events:
        if e.seq <= int(cur.get("seq") or 0):
            continue
        if e.type in ("narrative_submitted", "answer_recorded", *_ANSWERS) and idents is None:
            idents = await svc.known_identifiers(db, loaded)
        await _session_event(svc, db, w, e, idents or [])
    if loaded.events:
        cur["seq"] = loaded.events[-1].seq
    screen = str(state.get("screen") or "")
    if screen and screen != cur.get("screen"):
        cur["screen"] = screen
        w.add("screen", screen=screen)
    prompt = (state.get("narrative") or {}).get("follow_prompt") or None
    if prompt and prompt.get("n") != cur.get("prompt"):
        cur["prompt"] = prompt.get("n")
        text = str(prompt.get("text_tr") or "")
        w.add("prompt", item_id=f"follow_prompt_{prompt.get('n')}", wording_id=_wording(text), text=text)
    _question(w, state)
    red = state.get("red") is not None or triage_of(loaded.state)["level"] == "RED"
    if red and not row.red:
        row.red = True
        w.add("red", screen=screen)
    if loaded.closed:
        _seal(row)
    await w.done()


def _wording(text: str) -> str | None:
    return sha256_hex(text.encode("utf-8"))[:16] if text else None


def _question(w: _Writer, state: Mapping[str, Any]) -> None:
    q = state.get("question") or None
    if not q or not q.get("item_id"):
        return
    item, text = str(q["item_id"]), str(q.get("text_tr") or "")
    key = f"{item}|{_wording(text)}"
    if key == w.cursor.get("question"):
        return
    w.cursor["question"], w.cursor["replies"] = key, 0
    utterance = state.get("utterance") or {}
    speaker = utterance.get("speaker") or q.get("speaker")
    if item.startswith(_PREMISE):
        kind, source = "premise_check", "dialogue"
    else:
        kind = "question"
        source = "model" if item.startswith(_FOLLOWUP) else "closing" if item.startswith(_CLOSING) else "pack"
    # A model-phrased follow-up passed the validator, which refuses names and numbers; it is cleaned again.
    shown = deidentify(text) if source == "model" else text
    w.add(kind, item_id=item, wording_id=_wording(text), speaker=speaker, text=shown, source=source)
    _count(w.row, "questions")


async def _session_event(svc: BoothService, db: AsyncSession, w: _Writer, e: Any, idents: list[str]) -> None:
    p = e.payload
    if e.type == "narrative_submitted":
        ref = parse_text_ref(p.get("text_ref"))
        text = deidentify(str(await svc.s.vault.get(db, ref)), idents) if ref is not None else None
        w.add("reply", at=e.at, item_id="narrative", text=text, mode=p.get("mode"))
        _count(w.row, "replies")
    elif e.type == "facts_extracted":
        facts = [f for f in p.get("facts") or [] if isinstance(f, dict)]
        w.add(
            "answer",
            at=e.at,
            recorded="facts",
            origin=p.get("origin") or "narrative",
            items=sorted({str(f.get("item_id")) for f in facts if f.get("item_id")})[:40],
            count=len(facts),
            skipped=p.get("skipped") if isinstance(p.get("skipped"), str) else None,
        )
    elif e.type in ("answer_recorded", *_ANSWERS):
        item = p.get("item_id") or p.get("check_id") or p.get("followup_id")
        if e.type == "closing_question_answered":
            item = "dq-1"
        value = p.get("value")
        ref = parse_text_ref(p.get("text_ref"))
        if ref is not None:
            value = await svc.s.vault.get(db, ref)
        w.add(
            "answer",
            at=e.at,
            item_id=item or p.get("list_denied"),
            value=_value(value, idents),
            skipped=bool(p.get("skipped")) or None,
            mode=p.get("mode"),
            unsure=p.get("unsure"),
            needs_check=p.get("check"),
            uncertain=p.get("uncertain"),
            related=len(p.get("related") or []) or None,
        )
    elif e.type == "session_closed":
        reason = str(p.get("reason") or "closed")[:32]
        w.row.closed, w.row.end_reason = True, reason
        w.add("end", at=e.at, reason=reason)


def _value(value: Any, idents: list[str]) -> Any:
    """A coded value as it is; any text (a free-text answer, a list) de-identified."""
    if isinstance(value, str):
        return deidentify(value, idents)
    if isinstance(value, bool | int | float) or value is None:
        return value
    if isinstance(value, list):
        return [_value(v, idents) for v in value[:20]]
    if isinstance(value, dict):
        return {str(k)[:40]: _value(v, idents) for k, v in list(value.items())[:20]}
    return None


def _seal(row: ConversationTrace) -> None:
    row.group_hash, row.opened_at, row.cursor = None, None, None


# ------------------------------------------------------------------ how a reply was read


async def reading(
    svc: BoothService, db: AsyncSession, loaded: Loaded, item_id: str, text: str, result: Mapping[str, Any]
) -> None:
    """One reply read by ``interpret``: the de-identified words and the reading (never applied here)."""
    await _guarded(svc, db, loaded, _reading, item_id, text, result)


async def _reading(
    svc: BoothService, db: AsyncSession, loaded: Loaded, item_id: str, text: str, result: Mapping[str, Any]
) -> None:
    w = await _open(svc, db, loaded, create=False)
    if w is None:
        return
    idents = await svc.known_identifiers(db, loaded)
    intent = result.get("intent")
    candidates = [c for c in result.get("candidates") or [] if isinstance(c, dict)]
    replies = int(w.cursor.get("replies") or 0)
    w.cursor["replies"] = replies + 1
    reask = replies > 0
    if reask:
        _count(w.row, "reasks")
    _count(w.row, "replies")
    if intent in ("side_question", "off_topic"):
        side = result.get("side") or {}
        _count(w.row, "side_questions")
        w.add(
            "side_question",
            item_id=item_id,
            text=deidentify(text, idents),
            topic=side.get("topic") if isinstance(side, dict) else None,
            reply_source=side.get("source") if isinstance(side, dict) else None,
            speaker_reply=side.get("speaker") if isinstance(side, dict) else None,
            reask=reask or None,
        )
        return
    unread = not candidates and not intent and not result.get("correction") and not result.get("told_check")
    if unread:
        _count(w.row, "unread")
    if intent == "premise_denied":
        _count(w.row, "premise_denials")
    abstain = result.get("abstain")
    w.add(
        "reply",
        item_id=item_id,
        text=deidentify(text, idents),
        source=result.get("source"),
        intent=intent,
        abstain=abstain if isinstance(abstain, str) else (True if abstain else None),
        candidates=[
            {
                "value": _value(c.get("code", c.get("value")), idents),
                "confidence": c.get("confidence"),
            }
            for c in candidates[:6]
        ],
        unread=unread or None,
        premise_denied=intent == "premise_denied" or None,
        needs_check=any(c.get("confidence") == "needs_check" for c in candidates) or None,
        stt_unsure=bool(result.get("stt_unsure")) or None,
        reask=reask or None,
    )
    await w.done()


# ------------------------------------------------------------------ model calls


async def model_call(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    res: Any,
    verdict: str | None,
) -> None:
    """One model-lane call of this session: lane (= its prompt id), outcome, latency, the validator's
    verdict (``valid``, ``invalid``, ``accepted``, ``refused``; none when it did not answer) and the
    shape of the answer (its keys and list sizes). Never its text, never the model's name."""
    if not loaded.events:
        return  # a background lane with no session log at hand (the rank planner's own transaction)
    await _guarded(svc, db, loaded, _model_call, res, verdict)


async def _model_call(
    svc: BoothService, db: AsyncSession, loaded: Loaded, res: Any, verdict: str | None
) -> None:
    w = await _open(svc, db, loaded, create=False)
    if w is None:
        return
    ok = bool(getattr(res, "ok", False))
    _count(w.row, "model_calls")
    if not ok or verdict in ERROR_VERDICTS:
        _count(w.row, "model_errors")
    lane = str(getattr(res, "lane", "") or "")[:32]
    w.add(
        "model_call",
        lane=lane,
        template=lane,
        ok=ok,
        outcome=str(getattr(res, "outcome", "") or "")[:32] or None,
        latency_ms=int(getattr(res, "latency_ms", 0) or 0),
        verdict=verdict if ok else None,
        output_shape=_shape(getattr(res, "body", None)),
    )
    await w.done()


#: Keys of an answer body that name the model; never kept, not even as a key.
_MODEL_KEYS = frozenset({"model", "model_id", "model_version", "run_id"})


def _shape(body: Any) -> dict[str, Any] | None:
    if not isinstance(body, dict):
        return None
    out: dict[str, Any] = {}
    for key, value in list(body.items())[:24]:
        if key in _MODEL_KEYS:
            continue
        name = str(key)[:40]
        if isinstance(value, list):
            out[name] = f"list[{len(value)}]"
        elif isinstance(value, dict):
            out[name] = "object"
        elif isinstance(value, str):
            out[name] = "text" if value else "empty"
        else:
            out[name] = type(value).__name__
    return out


# ------------------------------------------------------------------ booth timings and line reports (RB-57)


async def timings(
    svc: BoothService, db: AsyncSession, loaded: Loaded, samples: list[Mapping[str, Any]]
) -> None:
    """Latencies the booth measured for lines of this session, as ``timing`` events of its trace."""
    await _guarded(svc, db, loaded, _timings, samples)


async def _timings(
    svc: BoothService, db: AsyncSession, loaded: Loaded, samples: list[Mapping[str, Any]]
) -> None:
    w = await _open(svc, db, loaded, create=False)
    if w is None:
        return
    for x in samples:
        w.add(
            "timing",
            item_id=x.get("item_id"),
            wording_id=x.get("wording_id"),
            speaker=x.get("speaker"),
            route=x["route"],
            ms=int(x["ms"]),
            cached=x.get("cached"),
            clip_id=x.get("clip_id"),
        )
    await w.done()


async def trace_id_of(svc: BoothService, db: AsyncSession, loaded: Loaded) -> uuid.UUID | None:
    """The session's trace while it is still linked; never creates one."""
    if svc.s.live is None:
        return None
    group = await _group(svc, loaded.session_id)
    query = select(ConversationTrace.id).where(ConversationTrace.group_hash == group)
    return (await db.execute(query)).scalar_one_or_none()


def line_key(
    item_id: str | None, wording_id: str | None, clip_id: str | None, live: bool, language: str
) -> str:
    """One key per line, so repeated reports of the same line are counted together (the same expression
    as migration 0029's backfill): sha256 of item, wording, clip, clip-or-live and language, 32 hex."""
    parts = (item_id or "", wording_id or "", clip_id or "", "live" if live else "clip", language)
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def _kit_version(svc: BoothService, loaded: Loaded) -> str | None:
    """The first 16 hex of the department pack's hash: which signed questions the booth was asking."""
    found = svc.model_version(loaded)
    return None if found in ("none", "unknown") else found[:16]


async def report(svc: BoothService, db: AsyncSession, loaded: Loaded, line: Mapping[str, Any]) -> None:
    """One line report: the line, the full time, the screen and the builds, the trace id and a de-identified
    note (at most :data:`NOTE_MAX` characters); never the session or an identity."""
    note = str(line.get("note") or "").strip()
    if note:
        note = deidentify(note, await svc.known_identifiers(db, loaded))[:NOTE_MAX].strip()
    now = utcnow()
    live = bool(line.get("live"))
    language = svc.language_of(loaded)
    db.add(
        LineReport(
            id=uuid.uuid4(),
            trace_id=await trace_id_of(svc, db, loaded),
            reported_on=now.date(),
            reported_at=now,
            category=line["category"],
            department=department_code(loaded.state),
            item_id=line.get("item_id"),
            wording_id=line.get("wording_id"),
            clip_id=line.get("clip_id"),
            live=live,
            speaker=line.get("speaker") if line.get("speaker") in SPEAKERS else None,
            language=language,
            note=note or None,
            screen=line.get("screen"),
            app_version=line.get("app_version"),
            kit_version=_kit_version(svc, loaded),
            line_key=line_key(
                line.get("item_id"), line.get("wording_id"), line.get("clip_id"), live, language
            ),
        )
    )
    await db.flush()


# ------------------------------------------------------------------ retention


async def retention_round(services: Any, now: datetime | None = None) -> tuple[int, int]:
    """Seal the traces whose link is older than :data:`LINK_TTL` and delete those past
    ``traces.retention_days``, and the line reports of the same age. Returns (sealed, traces deleted)."""
    if services.live is None:
        return 0, 0
    days = int((await services.live.get())["traces.retention_days"])
    now = now or utcnow()
    async with services.sessionmaker() as db, db.begin():
        sealed = await db.execute(
            update(ConversationTrace)
            .where(ConversationTrace.opened_at < now - LINK_TTL)
            .values(group_hash=None, opened_at=None, cursor=None)
        )
        cutoff = now.date() - timedelta(days=days)
        removed = await db.execute(delete(ConversationTrace).where(ConversationTrace.started_on < cutoff))
        deleted = int(removed.rowcount or 0)  # type: ignore[attr-defined]
        await db.execute(delete(LineReport).where(LineReport.reported_on < cutoff))
        if deleted:
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub="api",
                actor_realm="system",
                action="traces.expired",
                target_type="conversation_trace",
                target_id="retention",
                details={"traces_deleted": deleted, "retention_days": days},
            )
    return int(sealed.rowcount or 0), deleted  # type: ignore[attr-defined]


async def run_retention(services: Any) -> None:
    """The traces' retention loop of the api process (on-prem profile). Each round's end is recorded
    (``services.jobs``, job ``traces``) for the ``retention.traces`` check of ``onvizitctl health``."""
    while True:
        try:
            sealed, deleted = await retention_round(services)
        except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
            logger.warning("trace_retention_round_failed error=%s", type(exc).__name__)
            services.jobs.record(RETENTION_JOB, interval_s=RETENTION_INTERVAL_S, error=exc)
        else:
            counts = {"sealed": sealed, "deleted": deleted}
            services.jobs.record(RETENTION_JOB, interval_s=RETENTION_INTERVAL_S, counts=counts)
        await asyncio.sleep(RETENTION_INTERVAL_S)
