"""The body-map spot (v1.0.1): where inside a picked body-place card the patient tapped, as clinical text.

The patient picks a card on a body-place question (``pain_sites``, ``skin_sites``), then may tap the exact
spot inside it on the body map, or skip that step («Bilmiyorum / Atla»). The booth sends one entry per card:
``{code, leaf, face, x, y, box}`` (a tap) or ``{code, skipped: true}``; a card with no entry had no spot step.

The doctor reads the spot as TEXT ONLY, in the owner-signed clinical terms (C-MED's table, signed
2026-12-26, TR-clinical form; the abdomen as the nine-region name with the quadrant in brackets). The text is
made from the atlas leaf, the face and the dot as thirds inside the leaf's own box, and nothing else: no
organ, eponym or measurement. The patient's side is corrected for the back view; limbs are read in the
anatomical position.

Record only: no rule, route or question reads a spot or its text (a lint test holds this); the card's code
stays the only input to red flags. The raw dot (``x``, ``y``, ``box``) stays in the stored visit record for
audit and is never in the clinician JSON, the HTML or any export: :func:`lines` returns words only.

Pure: no I/O, no clock, no model.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

__all__ = [
    "BODY_SITE_ITEMS",
    "FACES",
    "LABEL_TR",
    "NOT_INDICATED_TR",
    "STEP_UI_TR",
    "SpotError",
    "check",
    "line_tr",
    "lines",
    "rollup",
    "sift",
    "text_tr",
]

#: The body-place questions the body map draws (``apps/patient-web/src/stage/bodymap/sites.ts``).
BODY_SITE_ITEMS = frozenset({"pain_sites", "skin_sites"})

#: The atlas faces (``bodymap/atlas.ts``).
FACES = frozenset({"front", "back", "ftop", "fsole", "fmed", "flat", "hpalm", "hback"})

#: Signed (2026-12-26): the label before the term, and the line of a card whose spot step was skipped.
LABEL_TR = "işaretlenen yer (yaklaşık)"
NOT_INDICATED_TR = "tam yer belirtilmedi"


#: The spot step's patient words (owner, via the orchestrator 2026-12-26; design c-icons-region-to-point): the
#: heading after the card's own label, the skip key, and the question a tap outside the region asks. Turkish
#: only: with no signed words in the session's language the booth is not offered the step.
STEP_UI_TR = {
    "heading": "{region} · Tam olarak neresi?",
    "skip": "Bilmiyorum / Atla",
    "outside": "Bu nokta seçtiğiniz bölgenin dışında. Seçiminizi değiştirmek ister misiniz?",
    "outside_yes": "Evet",
    "outside_no": "Hayır",
}


class SpotError(ValueError):
    """A spot the booth sent that cannot be recorded (``code`` is the API's error code)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- the atlas leaf → the card's code

#: ``bodymap/atlas.ts`` ROLLUP: the finer hand and foot leaves and the two halves of the back of the head and
#: of the neck → the booth's code.
_ROLLUP = {
    "ayak_bilegi_ic": "ayak_bilegi",
    "ayak_bilegi_dis": "ayak_bilegi",
    "ayak_ustu_orta": "ayak_ustu",
    "ayak_ustu_on": "ayak_ustu",
    "ayak_parmak1": "ayak_parmak",
    "ayak_parmak25": "ayak_parmak",
    "taban_on": "taban",
    "taban_kemer": "taban",
    "taban_dis": "taban",
    "ayak_dis_kenar": "ayak_ustu",
    "asil": "topuk",
    "el_parmak2": "parmaklar",
    "el_parmak3": "parmaklar",
    "el_parmak4": "parmaklar",
    "el_parmak5": "parmaklar",
    "el_tenar": "basparmak",
    "el_hipotenar": "el_avuc",
    "bas_ense": "bas_ense",
    "boyun_arka": "boyun_arka",
}
_MIDLINE = frozenset({"bas_ense", "boyun_arka"})
_SIDE = re.compile(r"_(sag|sol)$")

#: ``bodymap/sites.ts``: the booth code → the question's option code; ``{s}`` is the leaf's side.
_RULES: dict[str, tuple[tuple[re.Pattern[str], str], ...]] = {
    "pain_sites": tuple(
        (re.compile(p), c)
        for p, c in (
            (r"^(bas_|goz_|kulak_|yanak_|cene_|burun$|agiz$)", "bas"),
            (r"^boyun_", "boyun"),
            (r"^gogus_", "gogus"),
            (r"^sirt_", "sirt"),
            (r"^bel_", "bel"),
            (r"^yan_(sag|sol)$", "{s}_yan"),
            (r"^karin_alt_", "alt_karin"),
            (r"^karin_", "karin"),
            (r"^kasik_(sag|sol)$", "kasik_{s}"),
            (r"^omuz_", "{s}_omuz"),
            (r"^(kol_ust|dirsek|onkol)_", "{s}_kol"),
            (r"^(el_|basparmak_|parmaklar_)", "{s}_el"),
            (r"^kalca_", "{s}_kalca"),
            (r"^diz_", "{s}_diz"),
            (r"^(uyluk|baldir)_", "{s}_bacak"),
            (r"^(ayak_|taban_|topuk_)", "{s}_ayak"),
        )
    ),
    "skin_sites": tuple(
        (re.compile(p), c)
        for p, c in (
            (r"^bas_(tepe|ense|yan_)", "sacli_deri"),
            (r"^(bas_|goz_|kulak_|yanak_|cene_|burun$|agiz$)", "yuz"),
            (r"^boyun_", "boyun"),
            (r"^(gogus_|sirt_|bel_|yan_|karin_)", "govde"),
            (r"^(omuz|kol_ust|dirsek|onkol)_", "{s}_kol"),
            (r"^parmaklar_", "parmak_arasi"),
            (r"^(el_|basparmak_)", "{s}_el"),
            (r"^(kalca|uyluk|diz|baldir)_", "{s}_bacak"),
            (r"^(ayak_|taban_|topuk_)", "{s}_ayak"),
        )
    ),
}


def _side(code: str) -> str | None:
    m = _SIDE.search(code)
    return m.group(1) if m else None


def _booth(leaf: str) -> str:
    base, side = _SIDE.sub("", leaf), _side(leaf)
    up = _ROLLUP.get(base)
    if up is None:
        return leaf
    return up if up in _MIDLINE or side is None else f"{up}_{side}"


def rollup(item_id: str, leaf: str) -> str | None:
    """The option code of ``item_id`` an atlas ``leaf`` records as (``bodymap/sites.ts``), or None."""
    booth = _booth(leaf)
    side = _side(booth) or _side(leaf)
    for pattern, code in _RULES.get(item_id, ()):
        if pattern.search(booth):
            if "{s}" in code:
                return code.replace("{s}", side) if side else None
            return code
    return None


# ---------------------------------------------------------------- what the booth sent


def _fraction(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and 0.0 <= float(v) <= 1.0


def sift(
    item_id: str, value: Any, spots: Iterable[Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The entries :func:`check` accepts one by one, and the dropped ones as ``{code, reason}`` (the card code
    and the error code; no dot). C-MED gate 2026-12-26: a spot is optional; a bad one never costs the answer
    its cards. A dropped card reads as if its step was not offered (no line)."""
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, str]] = []
    picked = {str(v) for v in value} if isinstance(value, list) else {str(value)} if value else set()
    for s in spots:
        raw = s.get("code") if isinstance(s, Mapping) else None
        code = raw if isinstance(raw, str) and raw in picked else ""  # a picked card's code, never free text
        try:
            if not isinstance(s, Mapping) or any(k["code"] == code for k in kept):
                raise SpotError("spot_mismatch", "spot card named twice")
            kept += check(item_id, value, [s])
        except SpotError as exc:
            dropped.append({"code": code, "reason": exc.code})
    return kept, dropped


def check(item_id: str, value: Any, spots: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The spot entries of one answer, as they are stored (raw dot included, for audit), or SpotError.

    Each entry names a card in ``value``, at most once; a tap's leaf rolls up to that card (``rollup``), its
    face is an atlas face and ``x``, ``y`` and ``box`` (``[x0, y0, x1, y1]``, x0 < x1, y0 < y1) are fractions
    of the face's drawing. ``{code, skipped: true}`` is a spot step the patient skipped."""
    if item_id not in BODY_SITE_ITEMS:
        raise SpotError("spot_not_allowed", "spot on an item that is not a body place")
    picked = {str(v) for v in value} if isinstance(value, list) else {str(value)} if value else set()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in spots:
        code = str(s.get("code") or "")
        if code not in picked or code in seen:
            raise SpotError("spot_mismatch", "spot card not picked, or named twice")
        seen.add(code)
        if s.get("skipped") is True:
            out.append({"code": code, "skipped": True})
            continue
        leaf, face, box = str(s.get("leaf") or ""), str(s.get("face") or ""), s.get("box")
        x, y = s.get("x"), s.get("y")
        if (
            face not in FACES
            or rollup(item_id, leaf) != code
            or not (_fraction(x) and _fraction(y))
            or not (isinstance(box, list | tuple) and len(box) == 4 and all(_fraction(b) for b in box))
            or not (box[0] < box[2] and box[1] < box[3])
        ):
            raise SpotError("spot_mismatch", "spot leaf, face or dot does not fit the card")
        out.append(
            {
                "code": code,
                "leaf": leaf,
                "face": face,
                "x": round(float(x), 3),
                "y": round(float(y), 3),
                "box": [round(float(b), 3) for b in box],
            }
        )
    return out


# ---------------------------------------------------------------- the signed words (C-MED table, 2026-12-26)
#
# Golden source: c-med-spot-clinical-terms-2026-12-26.md, its "Clarifications for the build" and its "Extra
# strings SIGNED by the owner" (TR-clinical form). A leaf or face the table gives nothing for says nothing.

_S = {"sag": "sağ", "sol": "sol"}

#: Abdomen: the nine regions, one per atlas leaf (the drawing cuts the abdomen into them).
_ABDOMEN = {
    "karin_ust_sag": "sağ hipokondriyak bölge (sağ üst kadran)",
    "karin_mide_ustu": "epigastrik bölge",
    "karin_ust_sol": "sol hipokondriyak bölge (sol üst kadran)",
    "karin_yan_sag": "sağ lomber bölge (sağ lateral karın)",
    "karin_gobek": "periumbilikal bölge",
    "karin_yan_sol": "sol lomber bölge (sol lateral karın)",
    "karin_alt_sag": "sağ iliak bölge (sağ alt kadran)",
    "karin_kasik_ortasi": "suprapubik bölge",
    "karin_alt_sol": "sol iliak bölge (sol alt kadran)",
}
#: Back: the column from the leaf; the dot's vertical third adds «superior» / «inferior».
_BACK = {
    "bel_orta": "lomber bölge, orta hat",
    "bel_sag": "lomber bölge, sağ paravertebral",
    "bel_sol": "lomber bölge, sol paravertebral",
    "sirt_orta": "torakal bölge, orta hat",
    "sirt_sag": "sağ skapular bölge",
    "sirt_sol": "sol skapular bölge",
}
#: Head, face and neck, by the booth code (the side is the leaf's).
_HEAD = {
    "bas_alin": "frontal",
    "bas_sakak": "{s} temporal",
    "bas_yan": "parietal",
    "bas_tepe": "verteks",
    "bas_ense": "oksipital",
    "goz": "{s} periorbital",
    "yanak": "{s} bukkal bölge",
    "kulak": "{s} aurikular bölge",
    "cene": "mandibular bölge",
    "burun": "nazal bölge",
    "agiz": "perioral bölge",
    "boyun_on": "anterior",
    "boyun_arka": "posterior",
    "boyun_yan": "{s} lateral",
    "kasik": "{s} inguinal bölge",
}
_LIMBS = frozenset({"kol_ust", "dirsek", "onkol", "uyluk", "diz", "baldir"})
_ALONG = ("proksimal", None, "distal")
_VERTICAL = ("superior", None, "inferior")
_PORTION = ("superior kısım", None, "inferior kısım")
_HAND = {"front": "palmar", "back": "dorsal", "hpalm": "palmar", "hback": "dorsal"}
_FOOT = {"front": "dorsal", "ftop": "dorsal", "fsole": "plantar", "fmed": "medial", "flat": "lateral"}
_TOES = {"front": "dorsal", "ftop": "dorsal", "fsole": "plantar"}
_FINGER_LEAVES = re.compile(r"^(parmaklar|basparmak|el_parmak[2-5])$")
_TOE_LEAVES = re.compile(r"^ayak_parmak(1|25)?$")
_HEEL_LEAVES = re.compile(r"^(topuk|asil)$")
_HAND_LEAVES = re.compile(r"^(el_avuc|el_ustu|el_bilegi|el_tenar|el_hipotenar)$")
_FOOT_LEAVES = re.compile(
    r"^(ayak_ustu(_orta|_on)?|ayak_bilegi(_ic|_dis)?|taban(_on|_kemer|_dis)?|ayak_dis_kenar)$"
)


def _thirds(spot: Mapping[str, Any]) -> tuple[int, int]:
    """The dot's (horizontal, vertical) third in the leaf's box, as drawn: 0 left / top, 2 right / bottom."""
    x0, y0, x1, y1 = (float(b) for b in spot["box"])
    u = (float(spot["x"]) - x0) / (x1 - x0)
    v = (float(spot["y"]) - y0) / (y1 - y0)
    return min(2, max(0, int(u * 3))), min(2, max(0, int(v * 3)))


def _across(side: str, face: str, col: int) -> str | None:
    """Medial / lateral of a limb drawn on the front or back face, in the anatomical position: on the front
    the patient's right is drawn on the viewer's left, so its medial side (towards the midline) is drawn
    right."""
    if col == 1:
        return None
    medial_right = (side == "sag") == (face == "front")
    return "medial" if (col == 2) == medial_right else "lateral"


def _limb(base: str, side: str, face: str, col: int, row: int) -> str | None:
    if face not in ("front", "back"):
        return None
    across = _across(side, face, col)
    if base == "diz" and face == "back":
        main = ", ".join(t for t in ("popliteal", across) if t)
    elif base == "onkol":
        main = ", ".join(t for t in ("volar" if face == "front" else "dorsal", across) if t)
    else:
        prefix = "antero" if face == "front" else "postero"
        main = f"{prefix}{across}" if across else ("anterior" if face == "front" else "posterior")
    return ", ".join(t for t in (_ALONG[row], main) if t)


def text_tr(spot: Mapping[str, Any]) -> str | None:
    """The signed clinical term of one tapped spot, or None where the table gives nothing (shown: nothing)."""
    leaf, face = str(spot.get("leaf") or ""), str(spot.get("face") or "")
    try:
        col, row = _thirds(spot)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    base, side = _SIDE.sub("", leaf), _side(leaf)
    s = _S.get(side or "", "")
    body = face in ("front", "back")
    if leaf in _ABDOMEN:
        return _ABDOMEN[leaf] if face == "front" else None
    if leaf in _BACK:
        return ", ".join(t for t in (_BACK[leaf], _VERTICAL[row]) if t) if face == "back" else None
    if base == "yan" and s and face == "front":
        return ", ".join(t for t in (f"{s} flank", _PORTION[row]) if t)
    if base == "kalca" and s:
        if face == "front":
            return f"{s} kalça lateral yüzü (trokanterik bölge)"
        return f"{s} gluteal bölge" if face == "back" else None
    if base in _HEAD and body:
        term = _HEAD[base]
        if "{s}" in term:
            return term.replace("{s}", s) if s else None
        return term
    if base == "omuz" and s and body:
        if _across(side or "", face, col) == "lateral":
            return f"{s} omuz, lateral (deltoid bölge)"
        return f"{s} omuz, {'anterior' if face == 'front' else 'posterior'}"
    if base in _LIMBS and s:
        return _limb(base, side or "", face, col, row)
    if _FINGER_LEAVES.match(base) and s and face in _HAND:
        return f"{s} el parmakları, {_HAND[face]}"
    if _HAND_LEAVES.match(base) and face in _HAND:
        return _HAND[face]
    if _TOE_LEAVES.match(base) and s and face in _TOES:
        return f"{s} ayak parmakları, {_TOES[face]}"
    if _HEEL_LEAVES.match(base) and s:
        return f"{s} topuk (kalkaneal bölge)"
    if _FOOT_LEAVES.match(base) and face in _FOOT:
        return _FOOT[face]
    return None


def line_tr(label_tr: str, entry: Mapping[str, Any]) -> str | None:
    """«<label> · işaretlenen yer (yaklaşık): <term>», «<label> · tam yer belirtilmedi», or None."""
    if entry.get("skipped"):
        return f"{label_tr} · {NOT_INDICATED_TR}"
    term = text_tr(entry)
    return f"{label_tr} · {LABEL_TR}: {term}" if term else None


def lines(
    item_id: str, entries: Iterable[Mapping[str, Any]], labels: Mapping[str, str]
) -> list[dict[str, Any]]:
    """The doctor's spot lines of one answer, words only (the raw dot never leaves the stored record):
    ``{item_id, code, status, text_tr, line_tr}``; ``status`` ``indicated`` (a tap the table names) or
    ``not_indicated`` (the step skipped). A card with no step, or a tap with no row, gives no line."""
    out = []
    for e in entries:
        code = str(e.get("code") or "")
        line = line_tr(labels.get(code, code), e)
        if line is None:
            continue
        skipped = bool(e.get("skipped"))
        out.append(
            {
                "item_id": item_id,
                "code": code,
                "status": "not_indicated" if skipped else "indicated",
                "text_tr": None if skipped else text_tr(e),
                "line_tr": line,
            }
        )
    return out
