"""A small deterministic stand-in for ``onvizit_protocols.SessionEngine`` (tests only).

Implements the facade the API codes against: replay / static_next / choose_next / merge_plan /
patient_summary / clinician_note, over a tiny cardiology pack.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

ITEMS: dict[str, dict[str, Any]] = {
    "cp_present": {"kind": "yes_no", "tier": "T0", "text_tr": "Göğsünüzde ağrı var mı?", "red_flag": True},
    "cp_rest": {
        "kind": "yes_no",
        "tier": "T0",
        "text_tr": "Ağrı dinlenirken de oluyor mu?",
        "red_flag": True,
    },
    "dyspnea": {"kind": "yes_no", "tier": "T1", "text_tr": "Nefes darlığınız var mı?"},
    "onset_days": {
        "kind": "number",
        "tier": "T1",
        "text_tr": "Kaç gündür sürüyor?",
        "unit": {"code": "d", "text_tr": "gün"},
    },
    "smoker": {
        "kind": "single_choice",
        "tier": "T2",
        "text_tr": "Sigara kullanıyor musunuz?",
        "options": [
            {"code": "yes", "text_tr": "Evet"},
            {"code": "no", "text_tr": "Hayır"},
            {"code": "former", "text_tr": "Bıraktım"},
        ],
    },
    "symptoms": {
        "kind": "multi_choice",
        "tier": "T2",
        "text_tr": "Hangileri var?",
        "options": [{"code": "cough", "text_tr": "Öksürük"}, {"code": "fever", "text_tr": "Ateş"}],
    },
    "notes": {
        "kind": "free_text",
        "tier": "T2",
        "text_tr": "Eklemek istediğiniz bir şey var mı?",
        "allow_skip": True,
    },
}
BASE = ["cp_present", "cp_rest", "dyspnea", "onset_days", "smoker", "symptoms", "notes"]
CATALOGUE_EXTRA = {
    "palpitations": {"kind": "yes_no", "tier": "T2", "text_tr": "Çarpıntınız oluyor mu?"},
    "edema": {"kind": "yes_no", "tier": "T2", "text_tr": "Ayaklarınızda şişlik var mı?"},
}
ALL_ITEMS = {**ITEMS, **CATALOGUE_EXTRA}
RED_SCRIPT = {
    "script_id": "red_cp_rest",
    "text_tr": "Lütfen hemen yanınızdaki görevliye haber verin.",
    "clip_url": None,
}


@dataclass
class DoubleState:
    screen: str
    department: str | None
    question: dict[str, Any] | None
    eligible: list[str]
    progress: dict[str, Any]
    time_left_s: int
    triage: dict[str, Any]
    red: dict[str, Any] | None
    pending_confirmations: list[dict[str, Any]]
    stop: bool
    coverage: float
    mode: str | None
    answers: dict[str, Any] = field(default_factory=dict)
    edits: dict[str, Any] = field(default_factory=dict)
    skipped: set[str] = field(default_factory=set)
    items: list[str] = field(default_factory=list)


class RegistryDouble:
    def departments(self) -> list[dict[str, str]]:
        return [
            {"code": "kardiyoloji", "name_tr": "Kardiyoloji"},
            {"code": "noroloji", "name_tr": "Nöroloji"},
        ]

    def pack_hash(self, dept: str) -> str:
        return f"sha256:double-{dept}"

    def pack(self, dept: str) -> dict[str, Any]:
        items = {
            item_id: {"label_tr": spec["text_tr"], "red_flag": False, **spec}
            for item_id, spec in ALL_ITEMS.items()
        }
        return {"department_code": dept, "version": "1.0.0", "items": items}


class NoteDouble(BaseModel):
    session_items: dict[str, Any]
    triage_level: str


def _question(item_id: str) -> dict[str, Any]:
    spec = ALL_ITEMS[item_id]
    return {
        "item_id": item_id,
        "kind": spec["kind"],
        "text_tr": spec["text_tr"],
        "help_tr": None,
        "options": spec.get("options", []),
        "unit": spec.get("unit"),
        "allow_skip": spec.get("allow_skip", False),
        "allow_unknown": True,
        "tier": spec["tier"],
        "clip_url": None,
        "group_id": None,
    }


class ProtocolEngineDouble:
    def __init__(self, registry: RegistryDouble | None = None) -> None:
        self.registry = registry or RegistryDouble()

    def replay(self, events: list[dict[str, Any]]) -> DoubleState:
        consented = extracted = early = approved = readback = signed = research = closed = False
        dept: str | None = None
        mode: str | None = None
        pending: dict[str, dict[str, Any]] = {}
        answers: dict[str, Any] = {}
        skipped: set[str] = set()
        edits: dict[str, Any] = {}
        extras: list[str] = []
        current: str | None = None
        yellow_review = False
        for i, ev in enumerate(events, start=1):
            if ev["seq"] != i:
                raise ValueError("sequence gap")
            t = ev["type"]
            if t == "session_started":
                continue
            if t == "consent_given":
                consented = True
            elif t == "department_set":
                dept = ev["code"]
            elif t == "mode_set":
                mode = ev["mode"]
            elif t == "narrative_submitted":
                continue
            elif t == "facts_extracted":
                extracted = True
                yellow_review = yellow_review or bool(ev.get("yellow_review"))
                for f in ev.get("facts", []):
                    pending[f["fact_id"]] = f
            elif t == "fact_decided":
                fact = pending.pop(ev["fact_id"])
                if ev["decision"] in ("confirm", "edit"):
                    value = ev.get("value") if ev["decision"] == "edit" else fact.get("value")
                    answers[fact["item_id"]] = value
            elif t == "question_presented":
                if ev["item_id"] in answers:
                    raise ValueError("item already answered")
                current = ev["item_id"]
            elif t == "answer_recorded":
                if ev["item_id"] != current:
                    raise ValueError("answer for an item that is not presented")
                if ev.get("skipped"):
                    skipped.add(ev["item_id"])
                answers[ev["item_id"]] = ev.get("value")
                current = None
            elif t == "plan_merged":
                extras.extend(a for a in ev["added"] if a not in extras)
            elif t == "finish_early_requested":
                early = True
            elif t == "summary_edited":
                edits[ev["item_id"]] = ev["value"]
            elif t == "summary_approved":
                approved = True
            elif t == "readback_recorded":
                readback = True
            elif t == "signed":
                signed = True
            elif t == "research_consented":
                research = True
            elif t == "session_closed":
                closed = True
            else:
                raise ValueError(f"unknown event {t}")
        items = BASE + extras
        required = [i for i in items if ALL_ITEMS[i]["tier"] in ("T0", "T1")]
        red_now = answers.get("cp_present") == "yes" and answers.get("cp_rest") == "yes"
        level = "RED" if red_now else ("YELLOW" if answers.get("dyspnea") == "yes" else "GREEN")
        # like the real engine: the RED rule first, then other fired rules (here one that sorts before it)
        rules = ["R_CP_REST", "A_CP_PRESENT"] if red_now else (["Y_DYSPNEA"] if level == "YELLOW" else [])
        pool = required if early else items
        eligible = [i for i in pool if i not in answers]
        stop = not [i for i in required if i not in answers] and not eligible
        total = len(answers) + len(eligible)
        if closed or research:
            screen = "done"
        elif red_now:
            screen = "red"
        elif signed:
            screen = "research"
        elif approved:
            screen = "readback"
        elif not consented:
            screen = "consent"
        elif dept is None:
            screen = "department"
        elif not extracted:
            screen = "narrative"
        elif pending:
            screen = "confirm"
        elif stop:
            screen = "summary"
        else:
            screen = "question"
        del readback
        return DoubleState(
            screen=screen,
            department=dept,
            question=_question(current) if current and screen == "question" else None,
            eligible=eligible if dept is not None and screen in ("narrative", "confirm", "question") else [],
            progress={
                "answered": len(answers),
                "estimated_total": total,
                "fraction": (len(answers) / total) if total else 1.0,
            },
            time_left_s=max(0, 600 - 30 * len(answers)),
            triage={"level": level, "rules_fired": rules, "yellow_review": yellow_review},
            red=RED_SCRIPT if red_now else None,
            pending_confirmations=list(pending.values()),
            stop=stop,
            coverage=1.0 - (len([i for i in required if i not in answers]) / len(required)),
            mode=mode,
            answers=answers,
            edits=edits,
            skipped=skipped,
            items=items,
        )

    def static_next(self, state: DoubleState) -> str | None:
        return state.eligible[0] if state.eligible else None

    def choose_next(self, state: DoubleState, ranked: str | None) -> str | None:
        return ranked if ranked in state.eligible else self.static_next(state)

    def merge_plan(self, state: DoubleState, add_items: list[str]) -> list[str]:
        out = []
        for a in add_items:
            if a in CATALOGUE_EXTRA and a not in state.items and a not in out:
                out.append(a)
        return out

    def patient_summary(self, state: DoubleState) -> dict[str, Any]:
        items = []
        for item_id in state.items:
            if item_id in state.skipped:
                status, value = "skipped", None
            elif item_id in state.answers:
                status = "unknown" if state.answers[item_id] == "unknown" else "answered"
                value = state.edits.get(item_id, state.answers[item_id])
            else:
                status, value = "not_asked", None
            items.append(
                {
                    "item_id": item_id,
                    "label_tr": ALL_ITEMS[item_id]["text_tr"],
                    "value_tr": value if isinstance(value, str) else (None if value is None else str(value)),
                    "status": status,
                    "evidence": [{"kind": "answer", "ref": item_id}],
                }
            )
        return {
            "sections": [
                {
                    "section_id": "complaint",
                    "title_tr": "Şikâyetiniz",
                    "items": items,
                    "approved": False,
                    "clip_url": None,
                }
            ],
            "triage": {"level": state.triage["level"], "patient_text_tr": "Bilgileriniz hekime iletilecek."},
        }

    def clinician_note(self, state: DoubleState) -> NoteDouble:
        return NoteDouble(session_items=dict(state.answers), triage_level=state.triage["level"])
