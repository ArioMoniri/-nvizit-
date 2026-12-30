"""C-FLOW v1.0.1 (owner "Sign as drafted", relayed by C-MED, 2026-12-29): in a proxy visit the two questions a
relative never answers for the patient are put to the patient themselves.

When a relative types for the patient (``narrative_submitted.informant`` ``proxy``) and the next question is
one of :data:`PATIENT_ONLY_ITEMS`, the booth shows the ``handover`` screen (:data:`HANDOVER_TEXT_TR`) with
the due items, asked back to back. The relative's choice is logged and replayed: ``handover_accepted`` (the
patient answers now, :data:`ACCEPT_TR`) or ``handover_declined`` (:data:`DECLINE_TR`); after the patient's
answers, the ``handover_return`` screen (:data:`RETURN_TEXT_TR`) until ``handover_returned``. While handed
over, the signed first-person question is asked and each answer is marked ``by`` :data:`PATIENT_DIRECT`.

Privacy: these items and their answers never reach a payload the relative sees (summary, end check, told
cards, the panel); staff views keep them. The red rules are unchanged: the patient's «Evet» is RED as
always. A declined item stays unanswered (never RED) and the staff read :func:`unasked_line`; a relative's
«Bilmiyorum» to any first-tier red flag stays non-red and the staff read :func:`unknown_line`. Both lines
stand beside the existing notes (the unanswered note, ``y_red_flag_unknown``), in «Dikkat».
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from onvizit_protocols import pack_access

__all__ = [
    "ACCEPT_TR",
    "DECLINE_TR",
    "HANDOVER_TEXT_TR",
    "PATIENT_DIRECT",
    "PATIENT_ONLY_ITEMS",
    "PROXY_UNASKED",
    "PROXY_UNKNOWN",
    "RETURN_TEXT_TR",
    "private_items",
    "unasked_line",
    "unasked_lines",
    "unknown_line",
    "unknown_lines",
]

#: The questions a relative never answers for the patient (C-MED draft 4: no relative's wording).
PATIENT_ONLY_ITEMS: frozenset[str] = frozenset({"self_harm_thoughts", "harm_to_others"})

#: ``answer_recorded`` → the answer's ``by`` while the device is with the patient.
PATIENT_DIRECT = "patient_direct"

HANDOVER_TEXT_TR = (
    "Sıradaki soruyu hastanın kendisine sormamız gerekiyor. Lütfen cihazı hastaya verin ve mümkünse o "
    "yanıtlarken biraz uzaklaşın."
)
ACCEPT_TR = "Hasta şimdi yanıtlayacak"
DECLINE_TR = "Hasta şu anda yanıt veremiyor"
RETURN_TEXT_TR = "Teşekkür ederiz. Lütfen cihazı yakınınıza geri verin."

#: The prefixes of the staff lines' ids (``rule_id``), shown in «Dikkat».
PROXY_UNASKED = "proxy_unasked"
PROXY_UNKNOWN = "proxy_unknown"

_UNASKED_TR = (
    "{label}: Yakını yanıtladığı için bu soru hastaya cihazda sorulamadı. Lütfen hastaya yüz yüze, "
    "yalnızken sorun."
)
_UNKNOWN_TR = "{label}: Yakını bilmediğini söyledi. Lütfen hastaya yüz yüze sorun."


def private_items(informant: str | None) -> frozenset[str]:
    """The items no relative-facing payload shows: :data:`PATIENT_ONLY_ITEMS` in a proxy visit, else none
    (a patient visit is unchanged)."""
    return PATIENT_ONLY_ITEMS if informant == "proxy" else frozenset()


def unasked_line(label_tr: str) -> str:
    return _UNASKED_TR.replace("{label}", label_tr)


def unknown_line(label_tr: str) -> str:
    return _UNKNOWN_TR.replace("{label}", label_tr)


def unasked_lines(pack: Any, item_ids: Iterable[str]) -> list[dict[str, Any]]:
    """The staff line of each item the relative declined to hand over (``handover_declined``)."""
    known = pack_access.items(pack)
    return [
        {
            "rule_id": f"{PROXY_UNASKED}_{i}",
            "item_ids": [i],
            "text_tr": unasked_line(str(pack_access.field(known[i], "label_tr", i))),
        }
        for i in dict.fromkeys(item_ids)
        if i in known
    ]


def unknown_lines(pack: Any, answers: Mapping[str, Any], informant: str | None) -> list[dict[str, Any]]:
    """In a proxy visit, the staff line of each first-tier red flag (T0) the relative answered «Bilmiyorum»
    (``unknown``), in pack order; an answer the patient gave on the device (``by`` :data:`PATIENT_DIRECT`)
    is the patient's own. Nothing in a patient visit."""
    if informant != "proxy":
        return []
    out = []
    known = pack_access.items(pack)
    for item_id in pack_access.item_order(pack):
        item = known.get(item_id)
        answer = answers.get(item_id)
        if item is None:
            continue
        if not isinstance(answer, Mapping) or answer.get("value") != "unknown":
            continue
        red_flag, tier = pack_access.field(item, "red_flag"), pack_access.field(item, "tier")
        if not red_flag or tier != "T0" or answer.get("by") == PATIENT_DIRECT:
            continue
        out.append(
            {
                "rule_id": f"{PROXY_UNKNOWN}_{item_id}",
                "item_ids": [item_id],
                "text_tr": unknown_line(str(pack_access.field(item, "label_tr", item_id))),
            }
        )
    return out
