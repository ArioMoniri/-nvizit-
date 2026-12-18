"""RED core: the few core questions a RED patient answers while staff are on the way.

Owner instruction (2026-12-12): even when the session is RED, gather the main core information before
the full "call staff" screen. Staff are alerted at the moment RED is decided (nothing here delays that);
the patient then answers at most :data:`RED_CORE_MAX_QUESTIONS` of the items below, in this order,
skipping what is already answered (a told fact is put as a check, ``question.told``).

The list is flow policy, not clinical wording: every item is an existing signed pack item, asked with
its signed text. It lives here rather than in the packs so that no signed pack or decision table is
edited; the API copies the plan into the ``red_core_started`` event, so replay never reads this file
(P15) and a later change of the list never changes an old log.

There is no anticoagulant/antiplatelet item in any pack yet: such medicines are named in the medicine
list (and flagged for staff by the S4 bleeding-risk line). Add its id to the medicines slots once a
signed item exists.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "RED_CORE_DEPARTMENT_SLOTS",
    "RED_CORE_END_REASONS",
    "RED_CORE_LISTED",
    "RED_CORE_MAX_QUESTIONS",
    "RED_CORE_SLOTS",
    "RED_CORE_TOLD_LISTS",
    "red_core_plan",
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
#: At most this many core questions are answered (told facts confirmed count too).
RED_CORE_MAX_QUESTIONS = 6
#: Why the core ended before it was done: the patient tapped "stop and wait", a staff member took over
#: (``/red/acknowledge``), or the API's time limit passed (an event the API writes; never wall clock here).
RED_CORE_END_REASONS = ("patient_stop", "staff_arrived", "time_limit")


def red_core_plan(pack: Any) -> list[list[str]]:
    """The core slots this pack can ask: its own items only, never a red flag (but a department slot's)
    or a derived item."""
    own = RED_CORE_DEPARTMENT_SLOTS.get(str(getattr(pack, "department_code", "") or ""), ())
    slots = [(s, False) for s in RED_CORE_SLOTS[:2]] + [(s, True) for s in own]
    slots += [(s, False) for s in RED_CORE_SLOTS[2:]]
    out: list[list[str]] = []
    for slot, flags_ok in slots:
        kept = [
            i
            for i in slot
            if i in pack.items
            and (flags_ok or not pack.items[i].red_flag)
            and pack.items[i].derived_from is None
        ]
        if kept:
            out.append(kept)
    return out
