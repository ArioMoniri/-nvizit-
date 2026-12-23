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

Sim review r28 R1 (owner decision 117, "a triage input is never covered"): a derivation never fills an item a
RED or YELLOW rule of the pack reads (:func:`triage_inputs`): a severity of 7 copied into the 0-10 pain
score kept uroloji's ``y_uncontrolled_colic`` from ever seeing the patient's own 9. The only way such an item
gets an implied fact is a signed decision-table ``implies`` row that names the same source and item
(``signed``: the API passes the department table's pairs); the code tables here are not signed text.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from .compiler import CompiledPack
from .medicines import DIABETES_CLASSES

__all__ = [
    "FEVER_FROM_C",
    "PAIN_ITEMS",
    "SAME_ANSWER",
    "SAME_CONCEPT_NO",
    "itch_covers",
    "same_site",
    "same_concept_covers",
    "settled_input",
    "site_covers",
    "told_derivations",
    "triage_inputs",
]

#: ``pain_sites`` options that name exactly one ``pain_location`` option (ortopedi).
_SITE_TO_LOCATION = {"bel": "back", "boyun": "neck", "sag_ayak": "foot_ankle", "sol_ayak": "foot_ankle"}
#: The other way (doctor panel 2.2 M2, as far as today's signed codes allow; live bug 2026-12-12): a
#: ``pain_location`` that names exactly one ``pain_sites`` option. The foot needs a side; knee, hip,
#: shoulder and hand have no ``pain_sites`` option yet (pack revision 11).
_LOCATION_TO_SITE = {"back": "bel", "neck": "boyun"}
#: Sim review r13 m4: a ``pain_location`` with the side the patient said names one ``pain_sites``
#: option ("Diz" and "sağ" → "Sağ diz"). The side comes from the patient's own words (the API reads it
#: with the body-site table); without one side nothing is implied.
_LOCATION_SIDE_TO_SITE = {
    "knee": "{side}_diz",
    "shoulder": "{side}_omuz",
    "hip": "{side}_kalca",
    "hand_wrist": "{side}_el",
    "foot_ankle": "{side}_ayak",
}
#: Sim review r13 m4: the told or answered items that make the complaint a pain, so its severity is the
#: pain's score (the decision tables' ``covers`` rule reads cue words of the story; a headache told as
#: "başım çatlıyor" has none of them).
_PAIN_COMPLAINTS = ("pain_present", "headache_present", "chest_pain_present", "abdominal_pain")
#: Sim review r14 M3: the pain items. One of them told only as an implied fact (a derivation's output)
#: is never the source of another derivation, and a denied pain retracts what it opened.
PAIN_ITEMS = frozenset(
    {
        "pain_present",
        "pain_sites",
        "pain_location",
        "pain_score",
        "headache_present",
        "chest_pain_present",
        "abdominal_pain",
    }
)
#: Sim review r14 m11: yes/no items that ask the same thing in two modules ("Son bir iki günde kustunuz
#: mu?" in the hyperglycaemia module, "Bu ağrı başladığından beri kustunuz mu?" in the abdominal-pain
#: set): one answered or told is a pending implied fact for the other, checked at the end (P2). Needs
#: clinical sign-off (the time frames differ; the end check shows the other item's own signed label).
SAME_ANSWER = (("dka_vomiting", "abd_vomiting"),)
#: A measured temperature at or above this is a fever (°C) for the implied ``child_fever`` "yes".
#: Below it nothing is implied and the question is asked. Needs clinical sign-off (sim review r8).
FEVER_FROM_C = 38.0
_SPECIAL = frozenset({"unknown", "not_understood"})


_TRIAGE_INPUTS: dict[str, frozenset[str]] = {}


def triage_inputs(pack: CompiledPack) -> frozenset[str]:
    """Sim review r28 R1: the items a RED or YELLOW rule of ``pack`` reads, from the signed rules themselves
    (cached per pack hash). No code derivation fills one (decision 117)."""
    cached = _TRIAGE_INPUTS.get(pack.hash)
    if cached is None:
        from .engine import _predicate_items

        rules = [*pack.red_rules, *pack.yellow_rules]
        cached = frozenset(i for r in rules for i in _predicate_items(r.when) if i in pack.items)
        _TRIAGE_INPUTS[pack.hash] = cached
    return cached


def _open_value(p: Any, answers: Mapping[str, Any]) -> bool | None:
    """``p`` over the confirmed ``answers`` with every other item still open: True or False when no later
    answer can change it, None when one can."""
    from .triage import evaluate_predicate

    if p.all_ is not None or p.any_ is not None:
        values = [_open_value(c, answers) for c in (p.all_ if p.all_ is not None else p.any_)]
        decided = False if p.all_ is not None else True
        if decided in values:
            return decided
        return None if None in values else not decided
    if p.not_ is not None:
        inner = _open_value(p.not_, answers)
        return None if inner is None else not inner
    return evaluate_predicate(p, answers) if p.item in answers else None


def settled_input(pack: CompiledPack, item_id: str, answers: Mapping[str, Any]) -> bool:
    """Sim review r29 S3: every RED and YELLOW rule of ``pack`` that reads ``item_id`` is already false on the
    confirmed ``answers``, whatever ``item_id`` and every unanswered item turn out to be (noroloji's
    ``y_neuro_red_diabetes_glucose`` once both stroke red flags are answered "no"): no value of the item can
    change the triage any more."""
    from .engine import _predicate_items

    rest = {k: v for k, v in answers.items() if k != item_id}
    rules = [r for r in (*pack.red_rules, *pack.yellow_rules) if item_id in _predicate_items(r.when)]
    return bool(rules) and all(_open_value(r.when, rest) is False for r in rules)


def _value(answer: Any) -> Any:
    return answer.get("value") if isinstance(answer, Mapping) else answer


def same_site(location: Any, sites: Any) -> bool:
    """Sim review r15 M8: whether every ``pain_sites`` code of ``sites`` names the orthopaedic
    ``pain_location`` ``location`` ("Sağ diz" and "Diz"; "Bel" and "Bel"), by the code tables above.
    False for an empty list, a special value or a site of another place."""
    if not isinstance(location, str) or not isinstance(sites, list) or not sites:
        return False
    sided = _LOCATION_SIDE_TO_SITE.get(location)
    named = {sided.format(side=s) for s in ("sag", "sol")} if sided else set()
    if location in _LOCATION_TO_SITE:
        named.add(_LOCATION_TO_SITE[location])
    return all(s in named or _SITE_TO_LOCATION.get(s) == location for s in sites)


def _field(state: Any, name: str) -> Any:
    return state.get(name) if isinstance(state, Mapping) else getattr(state, name, None)


def told_derivations(
    pack: CompiledPack,
    state: Any,
    medicine_classes: Mapping[str, Collection[str]] | None = None,
    location_side: str | None = None,
    signed: Collection[tuple[str, str]] = (),
) -> list[tuple[str, Any, str]]:
    """``[(item, value, source item)]`` the API writes as pending implied facts. ``state`` is an
    :class:`~onvizit_protocols.engine.EngineState` (or its plain form). A free-text value is the
    signed label of the item it names (the API vaults it like any free text). ``medicine_classes``:
    ``{medicine item: drug classes}`` of the medicines the patient told or answered (the API reads
    them with the signed lexicon; the log stays the record, P15). ``location_side``: ``sag`` or ``sol``
    when the patient's words gave the pain's site exactly one side (sim review r13 m4). ``signed``:
    ``(source, item)`` pairs a signed decision-table ``implies`` row names; only those may fill an item a
    triage rule reads (sim review r28 R1)."""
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
    # Sim review r14 M3: the told items that are themselves implied facts (a derivation's own output).
    implied = {
        str(f.get("item_id"))
        for f in _field(state, "pending_confirmations") or []
        if isinstance(f, Mapping) and f.get("origin") == "implied"
    }
    active = set(_field(state, "active_items") or [])
    asked = {str(p.get("item_id")) for p in _field(state, "presented") or [] if isinstance(p, Mapping)}
    skipped = set(_field(state, "skipped") or [])
    taken = set(answers) | set(told) | skipped | set(_field(state, "waived") or {}) | asked

    # Sim review r14 M3: a pain the patient said (answered, or told in their own words, not implied).
    pain_said = any(
        v not in (None, "no", [], *_SPECIAL)
        for k, v in {**{k: told.get(k) for k in told if k not in implied}, **answers}.items()
        if k in PAIN_ITEMS
    )

    def said(item_id: str) -> Any:
        value = answers.get(item_id, told.get(item_id))
        if item_id in PAIN_ITEMS and item_id not in answers and item_id in implied and not pain_said:
            # Sim review r14 M3: a derived pain fact never derives further unless the patient said a
            # pain themselves ("Sağ el" implied as a pain site never makes a pain now; "başım çatlıyor"
            # told still makes the pain now and the severity its score).
            return None
        return None if isinstance(value, str) and value in _SPECIAL else value

    out: list[tuple[str, Any, str]] = []
    triage = triage_inputs(pack)
    allowed = set(signed)

    def imply(item_id: str, value: Any, source: str, settled_no: bool = False) -> None:
        item = pack.items.get(item_id)
        if (
            item is None
            or item.red_flag
            or item.derived_from is not None
            # Sim review r28 R1: a triage input is asked, never filled by a code derivation (decision 117).
            # Sim review r29 S3: except the F13 "no" once every rule that reads the item is settled false
            # on the confirmed answers (no value of it can change the triage); a number is never copied.
            or (
                item_id in triage
                and (source, item_id) not in allowed
                and not (settled_no and value == "no" and settled_input(pack, item_id, answers))
            )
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
    # Live bug 2026-12-12 (panel M2): the orthopaedic site names the general pain site the other way.
    location = said("pain_location")
    if isinstance(location, str) and location in _LOCATION_TO_SITE:
        imply("pain_sites", [_LOCATION_TO_SITE[location]], "pain_location")
    elif isinstance(location, str) and location in _LOCATION_SIDE_TO_SITE and location_side in ("sag", "sol"):
        # Sim review r13 m4: "dizim … sağ diz" is "Sağ diz" among the pain sites (checked at the end).
        imply("pain_sites", [_LOCATION_SIDE_TO_SITE[location].format(side=location_side)], "pain_location")
    # Sim review r13 m4: the complaint is a pain and its severity is answered: the 0-10 pain score is the
    # same number ("demin sordunuz 7 dedim"), a pending implied fact checked at the end (P2).
    severity = answers.get("severity")
    if (
        isinstance(severity, int | float)
        and not isinstance(severity, bool)
        and any(said(i) == "yes" for i in _PAIN_COMPLAINTS)
    ):
        imply("pain_score", severity, "severity")
    # F7: a measured highest fever of 38 °C or more is a fever.
    peak = said("child_fever_max")
    if isinstance(peak, int | float) and not isinstance(peak, bool) and peak >= FEVER_FROM_C:
        imply("child_fever", "yes", "child_fever_max")
    # F7: a headache is a pain now.
    if said("headache_present") == "yes":
        imply("pain_present", "yes", "headache_present")
    # Sim round 10 (m8, M5): a pain whose site is known ("Ağrının yeri") is a pain now; not asked after
    # it. Not from the orthopaedic "Ağrınız ya da şikâyetiniz … nerede?" (a swelling is no pain), and not
    # where a told pain is asked first and directly (kardiyoloji: its trigger opens red flags; the
    # implied fact would put "Şu anda ağrı var mı?" before the chest-pain screen).
    if said("pain_sites") not in (None, [], "") and "pain_present" not in _urgent(pack):
        imply("pain_present", "yes", "pain_sites")
    # Sim review r16 m7: "Karın" among the pain sites is a belly pain: "Karnınızda ağrı var mı?" is not
    # asked right after it (a pending implied fact, checked at the end, P2).
    if isinstance(sites, list) and "karin" in sites:
        imply("abdominal_pain", "yes", "pain_sites")
    # F13: no long-term illness: no diabetes, no high blood pressure (checked at the end).
    # Never beside a told or answered "yes" for either: the answers disagree and both stay asked.
    if said("chronic_illness") == "no" and "yes" not in (said("diabetes"), said("hypertension")):
        imply("diabetes", "no", "chronic_illness", settled_no=True)
        imply("hypertension", "no", "chronic_illness", settled_no=True)
        # Sim review r27 N13: nor any of the department's conditions ("Hiçbiri", checked at the end).
        imply("chronic_conditions", ["none"], "chronic_illness")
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
    # Sim review r14 m11: vomiting asked in two modules is one answer (each the other's pending fact).
    for a, b in SAME_ANSWER:
        for source, target in ((a, b), (b, a)):
            value = answers.get(source, told.get(source) if source not in implied else None)
            if value in ("yes", "no"):
                imply(target, value, source)
    # r9 M10: an antidiabetic or insulin told or answered is a diabetes (checked at the end).
    for source, classes in sorted((medicine_classes or {}).items()):
        if set(classes) & DIABETES_CLASSES and said("diabetes") != "no":
            imply("diabetes", "yes", source)
    return out


def _urgent(pack: CompiledPack) -> frozenset[str]:
    """Items a told fact makes asked first and directly (``SessionEngine.urgent_items``: red flags,
    RED-rule inputs, triggers that open a red flag)."""
    from .engine import _predicate_items

    urgent = {i for i, item in pack.items.items() if item.red_flag}
    for rule in pack.red_rules:
        urgent |= _predicate_items(rule.when)
    for trigger in pack.triggers:
        opened = set(trigger.activate_items) | {
            i for i, item in pack.items.items() if item.module in trigger.activate_modules
        }
        if any(pack.items[i].red_flag for i in opened if i in pack.items):
            urgent |= _predicate_items(trigger.when)
    return frozenset(urgent)


#: ``pain_sites`` codes that say nothing ``pain_location`` could pin (the head, the chest, the belly,
#: the whole body, a surgical site, another place): once one is told or answered, the orthopaedic
#: "Ağrınız tam olarak nerede?" is the same question again (sim round 10, M5). A limb or the back
#: still lets it pin the knee, the hip, the shoulder or the back (and opens its module).
_SITES_WITHOUT_LOCATION = frozenset({"bas", "gogus", "karin", "tum_vucut", "ameliyat_yeri"})


def site_covers(pack: CompiledPack, state: Any) -> list[tuple[str, tuple[str, ...]]]:
    """``[(item, by)]``: the two "where is the pain" items are one concept (sim round 10, M5). A told
    or answered ``pain_location`` covers ``pain_sites`` (the orthopaedic answer is the more precise
    one; its side is in the told site facts when the story said it); a ``pain_sites`` answer with only
    sites the orthopaedic options cannot pin covers ``pain_location``. The API writes each as an
    ``item_covered`` event (P15); the engine refuses a red flag, a derived item or a triage input (P6,
    P10). Never during the end check or after RED."""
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
    taken = (
        set(answers)
        | set(told)
        | set(_field(state, "skipped") or [])
        | set(_field(state, "waived") or {})
        | asked
    )

    def known(item_id: str) -> Any:
        value = answers.get(item_id, told.get(item_id))
        if isinstance(value, str) and value in _SPECIAL or value in (None, [], ""):
            return None
        return value

    out: list[tuple[str, tuple[str, ...]]] = []
    if "pain_sites" in pack.items and "pain_location" in pack.items:
        if known("pain_location") is not None and "pain_sites" in active and "pain_sites" not in taken:
            out.append(("pain_sites", ("pain_location",)))
        sites = known("pain_sites")
        if (
            isinstance(sites, list)
            and set(sites) <= _SITES_WITHOUT_LOCATION | {"diger"}
            and "pain_location" in active
            and "pain_location" not in taken
        ):
            out.append(("pain_location", ("pain_sites",)))
    return out


#: Site retest 2026-12-22 (finding 4, k2b): ``(item, by)`` pairs of yes/no items that ask the same thing, the
#: first an optional variant of the second (here the chest-pain set's T2 "Son günlerde öksürürken ağzınızdan
#: kan geldi mi?" and the common red flag "Öksürürken ağzınızdan kan geldi mi?"). The red flag answered "no"
#: covers the variant; a "yes" leaves it asked (its own "yes" opens the bleeding screen, a signed trigger).
SAME_CONCEPT_NO = (("cp_haemoptysis", "coughing_blood"),)


def same_concept_covers(pack: CompiledPack, state: Any) -> list[tuple[str, tuple[str, ...]]]:
    """``[(item, by)]`` for :data:`SAME_CONCEPT_NO`: the ``by`` item answered "no" covers ``item``, which is
    then not asked again. The API writes each as an ``item_covered`` event (P15); the engine refuses a red
    flag, a derived item or a triage input (P6, P10). Never during the end check or after RED."""
    answers = {k: _value(v) for k, v in (_field(state, "answers") or {}).items()}
    # The story reopens for its follow prompt once the told red flags are answered (RB-22): the "no" just
    # given covers its variant there and then, so it is never asked again whichever screen comes next.
    reopened = _field(state, "screen") == "narrative" and bool(_field(state, "presented"))
    if (
        _field(state, "red") is not None
        or _field(state, "final_check")
        or (_field(state, "screen") not in {"question", "confirm"} and not reopened)
    ):
        return []
    told = {
        str(f.get("item_id")) for f in _field(state, "pending_confirmations") or [] if isinstance(f, Mapping)
    }
    active = set(_field(state, "active_items") or [])
    asked = {str(p.get("item_id")) for p in _field(state, "presented") or [] if isinstance(p, Mapping)}
    taken = (
        set(answers) | told | set(_field(state, "skipped") or []) | set(_field(state, "waived") or {}) | asked
    )
    return [
        (item, (by,))
        for item, by in SAME_CONCEPT_NO
        if item in pack.items
        and by in pack.items
        and answers.get(by) == "no"
        and item in active
        and item not in taken
    ]


#: Sim review r17 m6: the generic "a pain now" question and the itch item whose told or answered itch
#: (``var``, ``gece_artar``; never ``yok``) covers it in an itch-only story.
_ITCH_ITEM = "skin_itch"
_ITCH_CODES = frozenset({"var", "gece_artar"})
_PAIN_NOW = "pain_present"


def itch_covers(pack: CompiledPack, state: Any, itch_only: bool) -> list[tuple[str, tuple[str, ...]]]:
    """``[(item, by)]``: sim review r17 m6 (P2 "ağrı yok, kaşıntı var dedim ya"). When the story is an
    itch with no pain word (``itch_only``: ``narrative_fill.itch_only_story``) and the itch is told or
    answered, the generic "Şu anda vücudunuzun herhangi bir yerinde ağrı var mı?" does not fit the
    complaint: the itch covers it. The API writes it as an ``item_covered`` event (P15); the engine
    refuses a red flag, a derived item or a triage input (P6, P10). Never over an item answered, told,
    skipped or ever asked; never during the end check or after RED."""
    if (
        not itch_only
        or _field(state, "red") is not None
        or _field(state, "final_check")
        or _field(state, "screen") not in {"question", "confirm"}
        or _ITCH_ITEM not in pack.items
        or _PAIN_NOW not in pack.items
        or pack.items[_PAIN_NOW].red_flag
    ):
        return []
    answers = {k: _value(v) for k, v in (_field(state, "answers") or {}).items()}
    told = {
        str(f.get("item_id")): f.get("value")
        for f in _field(state, "pending_confirmations") or []
        if isinstance(f, Mapping)
    }
    asked = {str(p.get("item_id")) for p in _field(state, "presented") or [] if isinstance(p, Mapping)}
    taken = (
        set(answers)
        | set(told)
        | set(_field(state, "skipped") or [])
        | set(_field(state, "waived") or {})
        | asked
    )
    itch = answers.get(_ITCH_ITEM, told.get(_ITCH_ITEM))
    if (
        itch not in _ITCH_CODES
        or _PAIN_NOW in taken
        or _PAIN_NOW not in set(_field(state, "active_items") or [])
    ):
        return []
    return [(_PAIN_NOW, (_ITCH_ITEM,))]


#: Sim review r14 M3/M4: the yes/no items that open a pain module (the generic pain block, the chest-pain,
#: headache and abdominal-pain sets).
PAIN_GATES = frozenset({"pain_present", "chest_pain_present", "headache_present", "abdominal_pain"})


def gate_of(pack: CompiledPack, item_id: str) -> str | None:
    """Sim review r14 M3: the pain gate (``PAIN_GATES``) whose trigger opens ``item_id``'s module
    ("Ağrınız nerede?" → ``pain_present``; "Göğsünüzde ağrıyan yere …" → ``chest_pain_present``), else
    None (one gate only: an item two gates open names none)."""
    from .engine import _predicate_items

    item = pack.items.get(item_id)
    if item is None:
        return None
    gates = {
        g
        for t in pack.triggers
        if (item.module is not None and item.module in t.activate_modules) or item_id in t.activate_items
        for g in _predicate_items(t.when) & PAIN_GATES
        if g in pack.items
    }
    return next(iter(gates)) if len(gates) == 1 else None


def gate_retractions(pack: CompiledPack, state: Any, gate: str) -> list[str]:
    """Sim review r14 M3/M4: once ``gate`` is no longer "yes" (rejected at the end check, answered or
    told "no", a denied pain), the items whose module only it opened and that nothing else opens now:
    their answers and pending facts no longer apply (P7). The API writes them as one
    ``answers_retracted`` event (P15); the engine checks them again. Never a red flag, the gate itself or
    a module another trigger still opens (over the answers and the facts still pending).

    Medical Directorate (MED-VERIFY-2, kit 3f.1): never an input of a RED rule whose condition does not read
    ``gate`` either: that rule never depended on the gate, so its input stays, on the record (kadin_dogum's
    "Adet gecikti" under the abdominal pain feeds ``r_ectopic_signs``; kardiyoloji's ``cp_breathless``
    under the chest pain feeds ``r_cp_breathless``, which reads ``pain_present``). A follow-up that only
    qualifies the pain (``pain_qualities``) is still taken back."""
    from .engine import _predicate_items
    from .frontier import active_modules

    if gate not in pack.items:
        return []
    answers = {k: _value(v) for k, v in (_field(state, "answers") or {}).items()}
    told = {
        str(f.get("item_id")): f.get("value")
        for f in _field(state, "pending_confirmations") or []
        if isinstance(f, Mapping) and f.get("item_id") not in answers
    }
    values = {**told, **answers}
    if values.get(gate) == "yes":
        return []
    opened = {m for t in pack.triggers if gate in _predicate_items(t.when) for m in t.activate_modules}
    opened_items = {i for t in pack.triggers if gate in _predicate_items(t.when) for i in t.activate_items}
    modules, items = active_modules(pack, values)
    kept = red_inputs_apart_from(pack, gate)
    out: list[str] = []
    for item_id in dict.fromkeys([*answers, *told]):
        item = pack.items.get(item_id)
        if item is None or item.red_flag or item_id == gate or item_id in items or item_id in kept:
            continue
        if (item.module in opened and item.module not in modules) or item_id in opened_items:
            out.append(item_id)
    return out


def red_inputs_apart_from(pack: CompiledPack, gate: str) -> frozenset[str]:
    """The items a RED rule reads whose condition does not read ``gate`` (MED-VERIFY-2, kit 3f.1): a
    retraction of ``gate`` never takes them back. A derived item a rule reads counts with its source."""
    from .engine import _predicate_items

    out: set[str] = set()
    for rule in pack.red_rules:
        reads = _predicate_items(rule.when)
        if gate in reads:
            continue
        for i in reads:
            out.add(i)
            item = pack.items.get(i)
            source = getattr(item, "derived_from", None) if item is not None else None
            if isinstance(source, str):
                out.add(source)
    return frozenset(i for i in out if i in pack.items)
