"""Items a told or answered item already states (sim review r8, F7 and F13): code-side derivations.

The booth asked again what another item had just said: "Başım ağrıyor" and then "Şu anda bir yerinizde
ağrı var mı?"; "Bel" in the pain sites and then "Ağrınız tam olarak nerede?"; a child's highest fever
and then "Ateşi var mı?"; "Uzun süreli hastalık: Hayır" and then diabetes and blood pressure; a told
high blood pressure and then the list of long-term illnesses. Each derivation here gives a pending
implied fact (``facts_extracted`` origin ``implied``, written by the API into the log so replay never
reads this table, P15), checked by the patient at the end like every told fact (P2): nothing reaches
triage before the patient confirms it. Never a red flag or a derived item; never over an item answered,
skipped, told, covered or ever asked; never during the end check or after RED. Pure and deterministic.

``pain_location`` is implied, not waived: its "Bel" answer opens the back-pain module (and its red
flags), so a waiver would close them; the implied pending fact opens them provisionally, like a told
answer.

Sim review r9 (m1, M10): a told vomiting in the last days states "Kusma" among the digestive
complaints, and a told or answered antidiabetic or insulin (``medicines.DIABETES_CLASSES``, the
classes the API passes from the signed lexicon) states a diabetes. Each is a pending implied fact the
patient checks at the end (P2). ``chronic_conditions ⇒ chronic_illness`` (the review's m1) is not
here: the clinical owner kept the general long-term-illness question asked after the department list
(decision table E8, 2026-12-11); it needs a clinical sign-off.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from .compiler import CompiledPack
from .medicines import DIABETES_CLASSES

__all__ = ["FEVER_FROM_C", "told_derivations"]

#: ``pain_sites`` options that name exactly one ``pain_location`` option (ortopedi).
_SITE_TO_LOCATION = {"bel": "back", "boyun": "neck", "sag_ayak": "foot_ankle", "sol_ayak": "foot_ankle"}
#: A measured temperature at or above this is a fever (°C) for the implied ``child_fever`` "yes".
#: Below it nothing is implied and the question is asked. Needs clinical sign-off (sim review r8).
FEVER_FROM_C = 38.0
_SPECIAL = frozenset({"unknown", "not_understood"})


def _value(answer: Any) -> Any:
    return answer.get("value") if isinstance(answer, Mapping) else answer


def _field(state: Any, name: str) -> Any:
    return state.get(name) if isinstance(state, Mapping) else getattr(state, name, None)


def told_derivations(
    pack: CompiledPack, state: Any, medicine_classes: Mapping[str, Collection[str]] | None = None
) -> list[tuple[str, Any, str]]:
    """``[(item, value, source item)]`` the API writes as pending implied facts. ``state`` is an
    :class:`~onvizit_protocols.engine.EngineState` (or its plain form). A free-text value is the
    signed label of the item it names (the API vaults it like any free text). ``medicine_classes``:
    ``{medicine item: drug classes}`` of the medicines the patient told or answered (the API reads
    them with the signed lexicon; the log stays the record, P15)."""
    if (
        _field(state, "red") is not None
        or _field(state, "final_check")
        or _field(state, "screen") not in {"question", "confirm"}
    ):
        return []
    answers = {k: _value(v) for k, v in (_field(state, "answers") or {}).items()}
    told = {
        str(f.get("item_id")): f.get("value")
        for f in _field(state, "pending_confirmations") or []
        if isinstance(f, Mapping)
    }
    active = set(_field(state, "active_items") or [])
    asked = {str(p.get("item_id")) for p in _field(state, "presented") or [] if isinstance(p, Mapping)}
    skipped = set(_field(state, "skipped") or [])
    taken = set(answers) | set(told) | skipped | set(_field(state, "waived") or {}) | asked

    def said(item_id: str) -> Any:
        value = answers.get(item_id, told.get(item_id))
        return None if isinstance(value, str) and value in _SPECIAL else value

    out: list[tuple[str, Any, str]] = []

    def imply(item_id: str, value: Any, source: str) -> None:
        item = pack.items.get(item_id)
        if (
            item is None
            or item.red_flag
            or item.derived_from is not None
            or item_id not in active
            or item_id in taken
            or any(i == item_id for i, _, _ in out)
        ):
            return
        if item.kind in ("single_choice", "multi_choice"):
            codes = {o.code for o in item.options}
            values = value if isinstance(value, list) else [value]
            if not all(v in codes for v in values):
                return
        out.append((item_id, value, source))

    # F7: "Bel" (or the neck, a foot) among the told pain sites is where the pain is.
    sites = said("pain_sites")
    if isinstance(sites, list):
        locations = {_SITE_TO_LOCATION[s] for s in sites if s in _SITE_TO_LOCATION}
        if len(locations) == 1:
            imply("pain_location", next(iter(locations)), "pain_sites")
    # F7: a measured highest fever of 38 °C or more is a fever.
    peak = said("child_fever_max")
    if isinstance(peak, int | float) and not isinstance(peak, bool) and peak >= FEVER_FROM_C:
        imply("child_fever", "yes", "child_fever_max")
    # F7: a headache is a pain now.
    if said("headache_present") == "yes":
        imply("pain_present", "yes", "headache_present")
    # F13: no long-term illness: no diabetes, no high blood pressure (checked at the end).
    # Never beside a told or answered "yes" for either: the answers disagree and both stay asked.
    if said("chronic_illness") == "no" and "yes" not in (said("diabetes"), said("hypertension")):
        imply("diabetes", "no", "chronic_illness")
        imply("hypertension", "no", "chronic_illness")
    # F13: a high blood pressure is a long-term illness; the list gets the signed label of the
    # ``hypertension`` item, the pack's own words (never the model's or the patient's).
    if said("hypertension") == "yes":
        imply("chronic_illness", "yes", "hypertension")
        if "hypertension" in pack.items:
            imply("chronic_illness_list", pack.items["hypertension"].label_tr, "hypertension")
    # The department's list of conditions never states the general question (decision table E8,
    # clinical owner): "Hiçbiri" lists none of the department's, not none at all, so it stays asked.
    # r9 m1: a vomiting told for the last days is "Kusma" among the digestive complaints.
    if said("dka_vomiting") == "yes":
        imply("digestive_symptoms", ["vomiting"], "dka_vomiting")
    # r9 M10: an antidiabetic or insulin told or answered is a diabetes (checked at the end).
    for source, classes in sorted((medicine_classes or {}).items()):
        if set(classes) & DIABETES_CLASSES and said("diabetes") != "no":
            imply("diabetes", "yes", source)
    return out
