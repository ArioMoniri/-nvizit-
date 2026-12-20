"""RED core: the few core questions a RED patient answers while staff are on the way.

Owner instruction (2026-12-12): even when the session is RED, gather the main core information before
the full "call staff" screen. Staff are alerted at the moment RED is decided (nothing here delays that);
the patient then answers at most :data:`RED_CORE_MAX_QUESTIONS` of the items below, in this order,
skipping what is already answered (a told fact is put as a check, ``question.told``).

The list is flow policy, not clinical wording: every item is an existing signed pack item, asked with
its signed text. It lives here rather than in the packs so that no signed pack or decision table is
edited; the API copies the plan into the ``red_core_started`` event, so replay never reads this file
(P15) and a later change of the list never changes an old log.

A blood thinner has no question of its own: the staff-only ``on_blood_thinner`` (common pack, pack
revision 16) is derived from the medicine list answer (``derived_from: medicine_list``), so it is never a
core slot. Sim review r22 C2: where a told medicine list names a blood thinner and the department's RED
rules or staff lines read ``on_blood_thinner`` (ortopedi ``r_anticoag_head_strike``,
``d_anticoag_head_strike``), the API asks the medicine slots right after age and does not pass the told
list over (:func:`red_core_plan`, :func:`red_core_skip_told`), so the list answer confirms the marker.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "RED_CORE_AFTER_FOLLOW_UP_SLOTS",
    "RED_CORE_CLOSING_BEYOND_MAX",
    "RED_CORE_CLOSING_ITEM",
    "RED_CORE_DEPARTMENT_SLOTS",
    "RED_CORE_END_REASONS",
    "RED_CORE_FOLLOW_UP_SLOTS",
    "RED_CORE_LISTED",
    "RED_CORE_MAX_QUESTIONS",
    "RED_CORE_ONLY_ITEMS",
    "RED_CORE_RULE_SLOTS",
    "RED_CORE_SLOTS",
    "RED_CORE_TOLD_LISTS",
    "RED_CORE_THINNER_SLOTS",
    "reads_blood_thinner",
    "predicate_items",
    "thinner_rule_open",
    "red_core_closing",
    "red_core_flag_slots",
    "red_core_plan",
    "red_core_skip_told",
    "red_core_told_open",
]

#: Ordered slots; a slot holds alternatives (the first one the pack has is asked, and the slot is done
#: once any of them is answered or skipped). A list item is asked only once its module is open (the
#: yes/no before it answered "yes"); pregnancy only for the women its signed trigger selects. Sim review
#: r12 M8: age and sex first, so the follow-up list questions never use up the budget before them.
RED_CORE_SLOTS: tuple[tuple[str, ...], ...] = (
    ("age_years",),
    ("sex",),
    ("allergies",),
    ("allergy_list",),
    ("current_medicines",),
    ("medicine_list",),
    ("chronic_illness", "chronic_conditions"),
    ("chronic_illness_list",),
    ("pregnancy",),
)
#: Pack revision 15 (sign-off item 28, sim review r15 m3): a department's own slot, asked right after
#: age and sex: in gastroenteroloji the signed orthostatic item (fainting, or feeling faint on standing,
#: ``abd_faint``), a red flag asked with its signed text, once its module is open (a confirmed abdominal
#: pain; there is no orthostatic item outside it).
#: Pack revision 19 (sign-off item 12, sim review r22 C16): in kardiyoloji the signed radiation
#: (``cp_radiation``) and nausea (``cp_nausea``) items of the chest pain, once their modules are open (a
#: confirmed chest pain), so the ACS detail reaches the staff while they come.
RED_CORE_DEPARTMENT_SLOTS: dict[str, tuple[tuple[str, ...], ...]] = {
    "gastroenteroloji": (("abd_faint",),),
    "kardiyoloji": (("cp_radiation",), ("cp_nausea",)),
}
#: Pack revision 22 (sign-off item SC2, sim review r24 S3/S4): slots asked right after the department's
#: own slots when the named RED rule decided the RED. In dahiliye the signed fever question
#: (``fever_present``, asked with its signed text) after a confusion RED (``r_drowsy_confused``), so the
#: staff line ``d_fever_confusion`` ("Ateş + bilinç değişikliği") can show. A told fever ("ateşi var gibi") is
#: asked as a check. It counts against :data:`RED_CORE_MAX_QUESTIONS` like every slot. The plan goes into
#: ``red_core_started`` as before, so replay never reads this table (P15). On-prem (decision 1) there is
#: no RED core: the fever question is a T0 question of the full interview there.
RED_CORE_RULE_SLOTS: dict[str, dict[str, tuple[tuple[str, ...], ...]]] = {
    "dahiliye": {"r_drowsy_confused": (("fever_present",),)},
}
#: Sim review r23 M6 (P2: vomiting after an anticoagulated head strike never asked): the acute picture
#: of the RED itself, asked right after the department's slots when the API plans the core with
#: ``follow_ups``. In ortopedi the signed head-injury red flags (``head_injury_vomiting``,
#: ``head_injury_loc``, ``head_injury_drowsy``), once their module is open (a confirmed
#: ``fall_head_strike``): each asked with its signed text; a "yes" only adds the RED rule it fires. Kept
#: apart from the signed department slots above (sign-off items); the plan goes into
#: ``red_core_started`` like every slot, with its red flags named (``flag_slots``), so replay never
#: reads this file (P15). Second review: with the head strike confirmed and the blood thinner not yet
#: known, the medicine slots lead (:func:`thinner_rule_open`), so the follow-ups never push the input of
#: ``r_anticoag_head_strike`` past :data:`RED_CORE_MAX_QUESTIONS`.
RED_CORE_FOLLOW_UP_SLOTS: dict[str, tuple[tuple[str, ...], ...]] = {
    "ortopedi": (("head_injury_vomiting",), ("head_injury_loc",), ("head_injury_drowsy",)),
}
#: Pack revision 20 (sign-off item 5, sim review r23 M7; P2: hip pain with no weight bearing after a fall,
#: never asked once RED ended the questions): a department's signed slot asked after its follow-up slots.
#: In ortopedi the signed weight-bearing question (``cannot_bear_weight``, not a red flag), with its signed
#: text, once its module is open (a confirmed injury), so the staff line ``d_fall_hip_no_weight`` can show
#: in a RED session. It counts against :data:`RED_CORE_MAX_QUESTIONS` like every slot.
RED_CORE_AFTER_FOLLOW_UP_SLOTS: dict[str, tuple[tuple[str, ...], ...]] = {
    "ortopedi": (("cannot_bear_weight",),),
}
#: Sim review r12 M8: list slots passed over while the patient's own words already name the list (a
#: pending told fact, e.g. "penisilin var" to the allergy yes/no): the told list goes to staff unconfirmed
#: ("Hasta anlattı (doğrulanmadı)") and the core question goes to the next slot. Copied into
#: ``red_core_started`` (``skip_told``) like the slots, so an older log replays as it was (P15).
#: Sim review r21 C16: the sex too, once told ("annem için yazıyorum", "8 haftalık gebeyim"): the RED
#: core never asks it again; staff see the told value ("Hasta anlattı (doğrulanmadı)").
RED_CORE_TOLD_LISTS: tuple[str, ...] = ("allergy_list", "medicine_list", "chronic_illness_list", "sex")
#: Sim review r20 (major): a yes/no the core passes over once the list it opens is answered with entries
#: (the medicine list answered before RED: the patient takes medicines; never asked again). Copied into
#: ``red_core_started`` (``skip_listed``) so an older log replays as it was (P15).
RED_CORE_LISTED: dict[str, str] = {"current_medicines": "medicine_list"}
#: Sim review r22 C2: the slots asked right after age when a told medicine list names a blood thinner
#: (the regular-medicine gate opens the list's module; the list answer sets ``on_blood_thinner``).
RED_CORE_THINNER_SLOTS: tuple[str, ...] = ("current_medicines", "medicine_list")
#: The derived staff-only marker a told blood thinner confirms (common pack).
_THINNER = "on_blood_thinner"
#: Pack revision 20 (sign-off item 6, sim review r23 M6): signed items that belong to the RED core alone (the
#: open closing question "Eklemek istediğiniz başka bir şey var mı?"). Outside the core they are never
#: active, eligible or planned, and never shown as "not asked"
#: (:func:`onvizit_protocols.frontier.compute_frontier`), and no story or reply fact fills them (the engine
#: drops it); an answered one is kept.
RED_CORE_ONLY_ITEMS: frozenset[str] = frozenset({"red_core_anything_else"})
#: Pack revision 20 (sign-off item 6): the open closing question, the core's last slot as approved: asked
#: once after the other slots are done, never once the core ended early (:data:`RED_CORE_END_REASONS`).
#: Pack revision 21 (owner decision 64, 2026-12-19): it is always asked last and may be a seventh question:
#: the clinical slots stay at most :data:`RED_CORE_MAX_QUESTIONS` (six) and the closing question follows
#: them, also when they used all six (``red_core_started.closing_beyond_max``, written by the API; a
#: revision-20 log has none and keeps its closing question inside the six). Kept out of ``slots``: the
#: API names it in
#: ``red_core_started.closing_item`` (:func:`red_core_closing`), so replay never reads this file (P15) and
#: an older log, which names none, replays as it was. The reply goes to staff word for word; no rule,
#: trigger or staff line reads it.
RED_CORE_CLOSING_ITEM = "red_core_anything_else"
#: At most this many core slot questions are answered (told facts confirmed count too). Pack revision 21:
#: the open closing question is asked after them and is not counted here
#: (:data:`RED_CORE_CLOSING_BEYOND_MAX`).
RED_CORE_MAX_QUESTIONS = 6
#: Pack revision 21 (owner decision 64): the closing question may be one question beyond the limit.
RED_CORE_CLOSING_BEYOND_MAX = True
#: Why the core ended before it was done: the patient tapped "stop and wait", a staff member took over
#: (``/red/acknowledge``), or the API's time limit passed (an event the API writes; never wall clock here).
RED_CORE_END_REASONS = ("patient_stop", "staff_arrived", "time_limit")


def predicate_items(p: Any) -> set[str]:
    """The item ids a pack predicate reads (``all``/``any``/``not`` walked)."""
    if p is None:
        return set()
    found = {p.item} if getattr(p, "item", None) is not None else set()
    for sub in (getattr(p, "all_", None) or []) + (getattr(p, "any_", None) or []):
        found |= predicate_items(sub)
    return found | predicate_items(getattr(p, "not_", None))


def reads_blood_thinner(pack: Any) -> bool:
    """Sim review r22 C2: does a RED rule or a staff line ("Doktor dikkatine") of the pack read the derived
    blood-thinner marker?"""
    whens = [r.when for r in getattr(pack, "red_rules", ()) or ()]
    whens += [line.when for line in getattr(pack, "staff_lines", ()) or ()]
    return any(_THINNER in predicate_items(w) for w in whens)


def thinner_rule_open(pack: Any, yes_items: set[str]) -> bool:
    """Sim review r23 M6 (second review): is a RED rule that reads the blood-thinner marker one answer
    away, its other input already a "yes" (``yes_items``: the items answered "yes"; ortopedi
    ``r_anticoag_head_strike`` after a confirmed ``fall_head_strike``)? Then the medicine slots must stay
    inside the core's question limit: the API plans them right after age, as for a told blood thinner
    (:func:`red_core_plan` ``blood_thinner_told``), ahead of the follow-up slots."""
    for rule in getattr(pack, "red_rules", ()) or ():
        reads = predicate_items(rule.when)
        if _THINNER in reads and (reads - {_THINNER}) & yes_items:
            return True
    return False


def red_core_skip_told(blood_thinner_told: bool = False) -> list[str]:
    """The told items the core passes over (``red_core_started.skip_told``). Sim review r22 C2: never the
    medicine list while it names a blood thinner a RED rule or staff line reads (``blood_thinner_told``,
    decided by the API with the signed lexicon): the list answer confirms ``on_blood_thinner``."""
    return [i for i in RED_CORE_TOLD_LISTS if not (blood_thinner_told and i == "medicine_list")]


def red_core_flag_slots(pack: Any, plan: list[list[str]]) -> list[str]:
    """Sim review r23 M6: the red-flag items of ``plan`` (a department or follow-up slot's), for
    ``red_core_started.flag_slots``: the engine asks a red flag in the core only when the event names it
    (older logs name none and replay as they were, P15)."""
    return [i for slot in plan for i in slot if i in pack.items and pack.items[i].red_flag]


def red_core_told_open(pack: Any, plan: list[list[str]]) -> list[str]:
    """Pack revision 20 (sign-off item 5): the slot items of ``plan`` asked once what the story told
    opens their module (``red_core_started.told_open_slots``): the department's
    :data:`RED_CORE_AFTER_FOLLOW_UP_SLOTS`, never a red flag. A RED reached from the story has the fall
    told, not yet checked; the weight-bearing question is asked all the same."""
    code = str(getattr(pack, "department_code", "") or "")
    late = {i for slot in RED_CORE_AFTER_FOLLOW_UP_SLOTS.get(code, ()) for i in slot}
    return [i for slot in plan for i in slot if i in late and not pack.items[i].red_flag]


def red_core_closing(pack: Any) -> str | None:
    """Pack revision 20 (sign-off item 6): the closing question of this pack's RED core
    (``red_core_started.closing_item``), or None when the pack does not have the signed item."""
    item = getattr(pack, "items", {}).get(RED_CORE_CLOSING_ITEM)
    if item is None or item.kind != "free_text" or item.red_flag or item.derived_from is not None:
        return None
    return RED_CORE_CLOSING_ITEM


def red_core_plan(
    pack: Any, blood_thinner_told: bool = False, follow_ups: bool = False, red_rule: str | None = None
) -> list[list[str]]:
    """The core slots this pack can ask: its own items only, never a red flag (but a department slot's)
    or a derived item. Sim review r22 C2: with ``blood_thinner_told`` (a told medicine list names a blood
    thinner and :func:`reads_blood_thinner`) the medicine slots come right after age. Sim review r23 M6:
    with ``follow_ups`` the department's :data:`RED_CORE_FOLLOW_UP_SLOTS` follow its own slots. Pack
    revision 20 (sign-off item 5): the department's :data:`RED_CORE_AFTER_FOLLOW_UP_SLOTS` come after
    them (with or without the follow-ups). Pack revision 22 (sign-off item SC2): the slots
    :data:`RED_CORE_RULE_SLOTS` names for ``red_rule`` (the rule that decided the RED) follow the
    department's own slots. The closing question is never a slot (:func:`red_core_closing`)."""
    code = str(getattr(pack, "department_code", "") or "")
    own = RED_CORE_DEPARTMENT_SLOTS.get(code, ())
    if red_rule:
        own = (*own, *RED_CORE_RULE_SLOTS.get(code, {}).get(red_rule, ()))
    if follow_ups:
        own = (*own, *RED_CORE_FOLLOW_UP_SLOTS.get(code, ()))
    own = (*own, *RED_CORE_AFTER_FOLLOW_UP_SLOTS.get(code, ()))
    common = list(RED_CORE_SLOTS)
    if blood_thinner_told and reads_blood_thinner(pack):
        meds = [s for s in common if any(i in RED_CORE_THINNER_SLOTS for i in s)]
        common = [common[0], *meds, *(s for s in common[1:] if s not in meds)]
    split = common.index(RED_CORE_SLOTS[1]) + 1
    slots = [(s, False) for s in common[:split]] + [(s, True) for s in own]
    slots += [(s, False) for s in common[split:]]
    out: list[list[str]] = []
    # Pack revision 23 (sign-off item P2): a child's long-term illness is never a RED-core slot (the adult
    # core asks it; the paediatric pack had none before, and the history is asked last, outside the core).
    child = getattr(pack.items.get("age_years"), "max", None) is not None and pack.items["age_years"].max < 18
    for slot, flags_ok in slots:
        kept = [
            i
            for i in slot
            if i in pack.items
            and not (child and i in ("chronic_illness", "chronic_illness_list"))
            and i not in RED_CORE_ONLY_ITEMS
            and (flags_ok or not pack.items[i].red_flag)
            and pack.items[i].derived_from is None
        ]
        if kept:
            out.append(kept)
    return out
