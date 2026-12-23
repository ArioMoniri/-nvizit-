"""RB-60: the next questions a told place opens (``content/overlays/localisation_ddx_tr.yaml``, draft).

Once the place of a pain is known (RB-58/59: ``onvizit_protocols.localisation``), a path whose
``applies_when`` holds on it orders the questions that tell its differentials apart: a one-sided
headache asks the migraine-versus-cluster questions (nausea, light, sound, aura, attack length, a red or
watering eye, a blocked nostril, restlessness, the time of day, bouts, alcohol), a right lower abdomen the
appendicitis questions, and so on.

What this module guarantees, whatever the file says:

* **Signed and switched on, or nothing.** :func:`active` returns the file only when ``ddx.enabled`` and its
  sign-off is over exactly its words; the API also needs the runtime setting ``localisation.ddx``.
* **Red flags win.** :func:`next_step` gives nothing while a red flag, a RED-rule input or a told fact
  under check is eligible (the caller also keeps the engine's slice, P3, P6).
* **Signed items only as the engine allows.** A pack item is proposed only when the engine has it
  eligible (budget, tiers, the signed order of decision 111); a new question only within
  ``max_new_questions`` and never when a signed answer already says it (``answered_by``).
* **Told is checked, not asked cold.** A new question the story already told is put as a check.
* **Hidden.** The differential and its scores never leave :func:`next_step` (only an item or question id).
  Nothing here is a diagnosis or advice; the record holds what the patient said (``record_lines``).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import ddx as ddx_scorer
from .answer_support import fold
from .compiler import CompiledPack
from .dsl import Predicate
from .localisation import LANGUAGES, Note, _spans
from .open_prompts import RoleSignOff
from .triage import evaluate_predicate

__all__ = [
    "DDX_FILE",
    "LocalisationDdxError",
    "LocalisationDdxFile",
    "Step",
    "active",
    "approved_sha256",
    "load_ddx",
    "loc_values",
    "next_step",
    "record_lines",
    "story_told",
]

DDX_FILE = "localisation_ddx_tr.yaml"
_SIDE_SUFFIX = re.compile(r"_(?:sag|sol)$")
_TOKEN = re.compile(r"[^\W_]+")
#: A clause that denies ("ışık rahatsız etmiyor", "burnum tıkanmıyor", "alkol yok") tells nothing.
_DENIAL = re.compile(r"^(?:yok|degil|hayir|olmuyor|etmiyor)$|m[iu]yor\w*$|m[ae]z$")


class LocalisationDdxError(ValueError):
    """The file is malformed. A missing file is no error: there are no localisation paths then."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Texts = dict[Literal["tr", "en", "ar", "ru"], Annotated[str, Field(min_length=1, max_length=240)]]


class NewQuestion(_Strict):
    id: Annotated[str, Field(pattern=r"^lq_[a-z_]+$")]
    text: Texts
    check: Texts
    record_tr: dict[Literal["yes", "no"], str]
    words: tuple[tuple[str, ...], ...] = ()
    answered_by: tuple[Predicate, ...] = ()

    @model_validator(mode="after")
    def _ok(self) -> NewQuestion:
        for name in ("text", "check"):
            if set(getattr(self, name)) != set(LANGUAGES):
                raise ValueError(f"{self.id}.{name}: needs tr, en, ar and ru")
        return self


class Path_(_Strict):
    id: str
    area: str
    title_en: str
    applies_when: Predicate
    ask: tuple[str, ...]
    differentials: tuple[dict[str, Any], ...] = ()
    features: tuple[dict[str, Any], ...] = ()
    sources: tuple[str, ...] = ()
    signed_set: str | None = None
    inject: str | None = None
    #: A can't-miss path (a temple pain over 50: giant cell arteritis): its questions come before the others'.
    first: bool = False

    @model_validator(mode="after")
    def _ok(self) -> Path_:
        if (self.signed_set is None) == (not self.features):
            raise ValueError(f"{self.id}: either own rows (differentials, features) or a signed_set")
        return self


class Needs(_Strict):
    area: str
    note: str


class Switch(_Strict):
    enabled: bool = False


class LocalisationDdxFile(_Strict):
    overlay_version: Literal[1]
    language: Literal["tr"]
    ddx: Switch = Switch()
    approved: bool
    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^([0-9a-f]{64}|PENDING)$")] | None = None
    max_new_questions: Annotated[int, Field(ge=0, le=8)]
    stop_margin: Annotated[float, Field(gt=0, le=1)]
    stop_min_answers: Annotated[int, Field(ge=0)]
    questions: tuple[NewQuestion, ...]
    paths: tuple[Path_, ...]
    needs_clinical_drafting: tuple[Needs, ...] = ()

    @model_validator(mode="after")
    def _ok(self) -> LocalisationDdxFile:
        if self.approved != (self.signoff is not None and self.approved_sha256 is not None):
            raise ValueError("approved must be true exactly when signoff and approved_sha256 are present")
        ids = {q.id for q in self.questions}
        for path in self.paths:
            unknown = [i for i in path.ask if i.startswith("lq_") and i not in ids]
            if unknown:
                raise ValueError(f"{path.id}: unknown new questions {unknown}")
        _model(self, signed=False)  # the rows parse as ddx.v0 rows
        return self

    def question(self, qid: str) -> NewQuestion:
        return next(q for q in self.questions if q.id == qid)


def approved_sha256(doc: LocalisationDdxFile) -> str:
    """Hash of the signed words and rows: everything but the switch and the sign-off record."""
    body = doc.model_dump(
        mode="json",
        by_alias=True,
        exclude_none=True,
        exclude={"ddx", "approved", "signoff", "approved_sha256"},
    )
    canon = unicodedata.normalize("NFC", json.dumps(body, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load_ddx(path: Path) -> LocalisationDdxFile | None:
    if not path.is_file():
        return None
    try:
        return LocalisationDdxFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValueError, yaml.YAMLError) as exc:
        raise LocalisationDdxError(f"{path.name}: {exc}") from exc


def active(doc: LocalisationDdxFile | None) -> LocalisationDdxFile | None:
    """``doc`` only when switched on, approved with a sign-off and signed over exactly its words."""
    if (
        doc is None
        or not doc.ddx.enabled
        or not doc.approved
        or doc.signoff is None
        or doc.approved_sha256 != approved_sha256(doc)
    ):
        return None
    return doc


def _model(doc: LocalisationDdxFile, *, signed: bool) -> ddx_scorer.DdxModel | None:
    """The paths' own rows as one ddx.v0 model (validated by the signed scorer's own parser)."""
    sets = [
        {
            "id": p.id,
            "departments": [],
            "applies_when": p.applies_when.model_dump(by_alias=True, exclude_none=True),
            "sources": list(p.sources),
            "differentials": list(p.differentials),
            "features": list(p.features),
        }
        for p in doc.paths
        if p.features
    ]
    if not sets:
        return None
    data = {
        "model": ddx_scorer.MODEL,
        "version": "localisation-draft",
        "status": "signed" if signed else "draft",
        "settings": {"stop_margin": doc.stop_margin, "stop_min_answers": doc.stop_min_answers},
        "complaint_sets": sets,
    }
    if signed and doc.signoff is not None:
        data["signoff"] = {"by": doc.signoff.role, "role": doc.signoff.role, "at": doc.signoff.at.isoformat()}
    try:
        return ddx_scorer.parse_model(data, allow_draft=not signed)
    except ddx_scorer.DdxError as exc:
        raise ValueError(f"paths: {exc}") from exc


# --------------------------------------------------------------------------------------------- the lane


def loc_values(note: Note) -> dict[str, Any]:
    """The place as pseudo answers: ``loc_<area>_side`` (one, both), ``loc_<area>_region`` (codes) and
    ``loc_<area>_zone`` (codes without their side), plus the new questions' answers."""
    out: dict[str, Any] = {}
    for area, place in note.places.items():
        codes = [str(c) for c in place.get("codes") or []]
        if place.get("laterality") in ("one", "both"):
            out[f"loc_{area}_side"] = place["laterality"]
        if codes:
            out[f"loc_{area}_region"] = codes
            out[f"loc_{area}_zone"] = list(dict.fromkeys(_SIDE_SUFFIX.sub("", c) for c in codes))
    out |= {q: v for q, v in note.answers.items() if v in ("yes", "no")}
    return out


def _injected(doc: LocalisationDdxFile, path: Path_, note: Note, fills: Mapping[str, Any]) -> dict[str, Any]:
    if path.inject is None or path.inject not in fills:
        return {}
    return {path.inject: fills[path.inject]}


@dataclass(frozen=True)
class Step:
    """What to ask next: a signed pack item (``kind`` "item") or a new question (``kind`` "question",
    ``told``: the story said it, so it is a check). Only ids: nothing of the differential."""

    kind: str
    id: str
    told: bool = False


def next_step(
    doc: LocalisationDdxFile,
    note: Note,
    *,
    pack: CompiledPack,
    answers: Mapping[str, Any],
    eligible: Sequence[str],
    pending: Sequence[str],
    signed_model: ddx_scorer.DdxModel | None,
    place_fills: Mapping[str, Any] | None = None,
) -> Step | None:
    """The next question the told place opens, or None (the other lanes then decide as before).

    ``answers``: the confirmed answers; ``eligible``: the engine's eligible items in its order; ``pending``:
    told items waiting for their check; ``place_fills``: the structured values the place gave (read as a
    signed set's location item). None while a red flag, a RED-rule input or a told fact is eligible."""
    eligible = [i for i in eligible if i in pack.items]
    waiting = set(pending)
    values = ddx_scorer.confirmed_values(answers)
    red_inputs = ddx_scorer._red_rule_items(pack, answers)  # noqa: SLF001 - the signed scorer's own guard
    if any(pack.items[i].red_flag or i in red_inputs or i in waiting for i in eligible):
        return None
    place = loc_values(note)
    known = {**values, **place}
    paths = [p for p in doc.paths if evaluate_predicate(p.applies_when, known)]
    if not paths:
        return None
    own = _model(doc, signed=True)
    asked_new = sum(1 for v in note.answers.values() if v)
    candidates: list[str] = []
    # A can't-miss path's questions come first while it has one to ask.
    ordered = [p for p in paths if p.first] + [p for p in paths if not p.first]
    for p in ordered:
        for i in p.ask:
            if i in candidates:
                continue
            if i.startswith("lq_"):
                q = doc.question(i)
                if i in note.answers or any(evaluate_predicate(b, values) for b in q.answered_by):
                    continue
                if asked_new >= doc.max_new_questions or (own is not None and _settled(doc, own, known)):
                    continue
                candidates.append(i)
            elif i in eligible and i not in waiting and i not in values:
                candidates.append(i)
    if not candidates:
        return None
    firsts = {i for p in paths if p.first for i in p.ask}
    if firsts & set(candidates):
        candidates = [c for c in candidates if c in firsts]
    score: dict[str, float] = dict.fromkeys(candidates, 0.0)
    if own is not None:
        local = replace(own, sets=tuple(cs for cs in own.sets if cs.id in {p.id for p in paths}))
        for c in candidates:
            score[c] += ddx_scorer.discrimination(local, known, c)
    if signed_model is not None:
        signed_ids = {p.signed_set for p in paths if p.signed_set}
        local = replace(signed_model, sets=tuple(cs for cs in signed_model.sets if cs.id in signed_ids))
        extra: dict[str, Any] = {}
        for p in paths:
            extra |= _injected(doc, p, note, place_fills or {})
        for c in candidates:
            if c in pack.items:
                score[c] += ddx_scorer.discrimination(local, {**values, **extra}, c)
    order = {c: n for n, c in enumerate(candidates)}
    best = sorted(candidates, key=lambda c: (-round(score[c], 9), order[c]))[0]
    if best.startswith("lq_"):
        return Step("question", best, told=best in note.told)
    return Step("item", best)


def _settled(doc: LocalisationDdxFile, model: ddx_scorer.DdxModel, known: Mapping[str, Any]) -> bool:
    """The own rows are well separated: no more new questions (the signed ones go on as the engine asks)."""
    values = ddx_scorer.confirmed_values(known)
    sets = ddx_scorer.active_sets(model, values)
    if not sets:
        return False
    current = ddx_scorer.scores(model, values)
    for cs in sets:
        items = {i for f in cs.features for i in f.items}
        if sum(1 for i in items if i in values and not i.startswith("loc_")) < doc.stop_min_answers:
            return False
        shares = sorted(
            ddx_scorer._attention(cs, current[cs.id], model.cant_miss_boost).values(), reverse=True
        )  # noqa: SLF001
        if len(shares) > 1 and shares[0] - shares[1] < doc.stop_margin:
            return False
    return True


def story_told(doc: LocalisationDdxFile, text: str) -> dict[str, str]:
    """New questions the story already says yes to (a clause with its reading words and no denial)."""
    out: dict[str, str] = {}
    for clause in re.split(r"[.,!?;\n]|\b(?:ama|fakat)\b", text):
        tokens = _TOKEN.findall(fold(clause))
        for q in doc.questions:
            spans = _spans(tokens, q.words) if q.words else []
            if not spans:
                continue
            inside = {i for s, e in spans for i in range(s, e)}
            if any(_DENIAL.search(t) for n, t in enumerate(tokens) if n not in inside):
                continue
            out[q.id] = "yes"
    return out


def record_lines(doc: LocalisationDdxFile, note: Note) -> list[tuple[str, str]]:
    """``(step, sentence)`` for Öykü: each new question answered yes or no, as the patient said it."""
    out = []
    for q in doc.questions:
        value = note.answers.get(q.id)
        if value in ("yes", "no"):
            out.append(("symptoms" if value == "yes" else "negatives", q.record_tr[value]))  # type: ignore[index]
    return out
