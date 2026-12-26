"""The page stored in ``previsit_record.html`` (docs/contracts/onprem-v1.md, section 10.4).

The doctor sees it as a small hover window in the hospital's agenda (owner decision 115): they hover the
pre-visit icon of a patient to learn why the patient came today and what is red about them (owner
decision 119). So it is a brief card about 360 to 420 px wide that a typical visit fills without
scrolling, and it shows, in this order:

1. the reason for today's visit (``data-block="reason"``): the chief complaint in the patient's words
   (the form field the booth item ``chief_complaint`` filled, found through ``_onvizit.sources``), cut
   after three lines, and when it began (the fields the map's ``onset`` rule filled: how many, the
   unit, the date);
2. the red alert with the labels of its sources, only when the row is red, as a banner across the
   window right under the reason;
3. the questions the patient passed to the doctor ("Hastanın doktora soruları", owner decision 106):
   how many, and the first two;
4. one chip per must-know kind of ``_onvizit.important`` (blood thinner, allergy, pregnancy, what a
   child reported): the kind and the value of one item, the first that says more than yes / no;
5. a one-line footer with the time it was written.

A pre-visit stopped before its end (``_onvizit.completion``, RB-63) carries a small "Tamamlanmadı" mark
under the reason (``data-completion="incomplete"``); where it stopped stays in the JSON. A visit that ran
without the model (``_onvizit.degraded.model``, site N7) gets a line above the reason, signed by owner
decision 162 (``data-degraded="model"``); the reason is then the patient's own words.

A long list shows its first entries and "+N daha". The red-flag answers (the red alert names them), the
medicines and the other important items stay in ``content_json``, as does everything else (the form's
parts, the owed / told / unanswered lists, the ICD suggestions, the story), which this page does not
change (owner decision 89); the admin panel's record view shows them. What the appointment service
passes (name, age, sex, appointment time) is in the EHR already and is not on the card (owner decision
118). In a session not in Turkish each question shows its Turkish machine translation first, the
patient's own words small below it and "makine çevirisi", or the patient's words and "Türkçe çevirisi
yok".

One self-contained page: inline CSS, no script, no link, no image, no address, nothing that is loaded
or followed. It is rendered from the row's ``content_json`` and the field map that content names (the
page refuses a content built with another map); no identity is given to it, and never the TC number.
Every value shown is a value of the JSON and carries where it came from: ``data-reason`` for the
reason (the booth item, or ``onset``), ``data-rule`` for a red source, ``data-kind`` and ``data-item``
for an important item, ``data-source`` for a patient question and ``data-more`` for the number left
out, so the page can be read back and compared with the JSON. The look is "Calm health" with banners
across the window (owner decision 119): the booth's ink, one accent and red. Red or not red is the only
mark: there is no colour code and no level.
"""

from __future__ import annotations

import re
from base64 import b64encode
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from html import escape
from importlib.resources import files
from typing import Any

from .form_map import EXTRAS_KEY, FieldMap

__all__ = [
    "CHIP_KINDS",
    "INCOMPLETE",
    "META_CONTENT",
    "META_MAP",
    "QUESTIONS_SHOWN",
    "RED_SHOWN",
    "render",
]

#: ``<meta name>`` of the hash of the content the page was rendered from, and of its map version.
META_CONTENT = "onvizit-content-sha256"
META_MAP = "onvizit-form-map"
#: How many entries a list shows before "+N daha": red sources, the patient's questions.
RED_SHOWN = 4
QUESTIONS_SHOWN = 2
_TR = timezone(timedelta(hours=3))
_LANGUAGES = {"en": "İngilizce", "ar": "Arapça", "ru": "Rusça"}
#: Owner decision 118: the note under a question of a session not in Turkish.
_MACHINE = "makine çevirisi"
_NO_TURKISH = "Türkçe çevirisi yok"
#: The only addresses in the page: the card's own font and the Vivax mark, embedded as ``data:`` URLs
#: (card_assets/README.md), so nothing is loaded or followed.
DATA_URL_PREFIXES = ("url(data:font/woff2;base64,", "url(data:image/png;base64,")


def _data_url(name: str, mime: str) -> str:
    raw = (files(__package__) / "card_assets" / name).read_bytes()
    return f"url(data:{mime};base64,{b64encode(raw).decode()})"


_FONT_FACES = (
    '@font-face{font-family:"Vivax Inter";font-style:normal;font-weight:300 550;font-display:block;src:'
    f'{_data_url("inter-450.woff2", "font/woff2")} format("woff2")}}'
    '@font-face{font-family:"Vivax Inter";font-style:normal;font-weight:551 900;font-display:block;src:'
    f'{_data_url("inter-650.woff2", "font/woff2")} format("woff2")}}'
)
_MARK = _data_url("vivax-mark.png", "image/png")
#: Owner decision 119, "Calm health" with banners across the window: a white band on top (the Vivax mark
#: and name, then the reason for the visit, the complaint large), the red alert as a solid banner from
#: edge to edge right under it, then on a soft grey ground the questions as one white card with inset
#: hairlines and the must-know kinds as white pills. One accent (the booth's blue) and red, two weights
#: of the embedded Inter, no shadows, gradients or glass. In print the banners become red outlines.
_CSS = (
    _FONT_FACES
    + ":root{--bg:#f2f3f7;--card:#fff;--ink:#1c1c1e;--ink-2:#48484d;--ink-3:#8a8a90;--line:#e3e3e8;"
    "--accent:#1a66e0;--red:#c4232f;--red-ink:#9b1620}"
    "*{box-sizing:border-box}"
    "body{margin:0;padding:0 0 14px;max-width:420px;background:var(--bg);color:var(--ink);"
    'font:14px/1.42 "Vivax Inter",Inter,-apple-system,"Segoe UI","Noto Sans","Noto Sans Arabic",Tahoma,'
    "sans-serif;-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums;"
    "display:grid;grid-template-columns:1fr auto;align-content:start}"
    "body>*{grid-column:1/-1}p,ul,dl,dd,dt,h2{margin:0}ul{padding:0;list-style:none}"
    # the white band: the mark and the name, the card's kind, then the reason
    'body::before{content:"Vivax";grid-row:1;grid-column:1;padding:12px 0 6px 44px;font-size:16px;'
    "font-weight:650;letter-spacing:-.015em;line-height:22px;"
    f"background:var(--card) {_MARK} 16px 12px/22px 22px no-repeat}}"
    'body::after{content:"Ön vizit";grid-row:1;grid-column:2;padding:12px 16px 6px;font-size:13px;'
    "line-height:22px;color:var(--ink-3);background:var(--card)}"
    "h2{margin:0 4px 6px;font-size:15px;font-weight:650;letter-spacing:-.01em;color:var(--ink)}"
    "h2 .n{margin-left:6px;font-weight:450;color:var(--ink-3)}"
    ".more{color:var(--accent);font-size:13px}"
    ".why{padding:6px 16px 14px;background:var(--card);border-bottom:1px solid var(--line)}"
    ".why h2{margin:0 0 3px;font-size:12.5px;letter-spacing:0;color:var(--accent)}"
    ".cc{font-size:17px;line-height:1.36;font-weight:650;letter-spacing:-.014em;"
    "display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;line-clamp:3;overflow:hidden}"
    ".onset{margin-top:6px;font-size:13px;color:var(--ink-2)}"
    # red: a solid banner from edge to edge, a white disc, the sources in white
    ".red{display:grid;grid-template-columns:24px 1fr;gap:0 10px;align-items:start;padding:10px 16px 11px;"
    "background:var(--red);color:#fff}"
    '.red::before{content:"!";grid-row:span 2;width:24px;height:24px;margin-top:2px;border-radius:50%;'
    "background:#fff;color:var(--red);font-size:14px;font-weight:650;line-height:24px;text-align:center}"
    ".red h2{margin:0;font-size:11.5px;letter-spacing:0;text-transform:lowercase;color:rgba(255,255,255,.86)}"
    ".red h2::first-letter{text-transform:uppercase}"
    ".red li{font-size:15px;font-weight:650;line-height:1.35}"
    ".red .more{font-weight:450;color:rgba(255,255,255,.86)}"
    # Owner decision 148: a red flag told, then denied: next to the severity, a non-red attention band
    # (the ink, a warning sign), never red and never yellow
    ".att{display:grid;grid-template-columns:24px 1fr;gap:0 10px;align-items:start;padding:10px 16px 11px;"
    "background:var(--card);border-left:4px solid var(--ink);border-bottom:1px solid var(--line)}"
    '.att::before{content:"\\26A0";grid-row:span 2;font-size:18px;line-height:24px;color:var(--ink)}'
    ".att h2{margin:0;font-size:11.5px;color:var(--ink-2)}"
    ".att li{font-size:15px;font-weight:650;line-height:1.35}"
    "main{display:grid;gap:14px;margin:14px 14px 0}main:empty{display:none}"
    # the questions: one white card, inset hairlines between them
    ".q ul{background:var(--card);border-radius:14px;padding:0 14px}"
    ".q li{padding:10px 0;white-space:pre-line;line-height:1.42}.q li+li{border-top:1px solid var(--line)}"
    ".q li>span{display:block}.q .orig{margin-top:3px;font-size:13px;color:var(--ink-2)}"
    ".q .mt{margin-top:3px;font-size:12px;color:var(--ink-3)}"
    # must-know: white pills, the kind in the accent, then the value
    ".imp dl{display:flex;flex-wrap:wrap;gap:6px}"
    ".imp div{display:inline-flex;align-items:baseline;gap:6px;max-width:100%;padding:6px 12px;"
    "background:var(--card);border-radius:999px}"
    ".imp dt{font-size:12.5px;font-weight:650;color:var(--accent);white-space:nowrap}"
    ".imp dd,.imp p{display:inline;min-width:0}.imp strong{display:none}"
    ".imp p span{font-size:13.5px;overflow-wrap:anywhere}"
    ".k-child_reported strong{display:inline;color:var(--ink-3);margin-right:5px}"
    # RB-63: a slim strip under the reason when the pre-visit stopped before its end
    ".inc{padding:5px 16px 6px;background:var(--card);border-bottom:1px solid var(--line);font-size:12px;"
    "font-weight:650;color:var(--ink-2)}"
    '.inc::before{content:"";display:inline-block;width:7px;height:7px;margin-right:7px;border-radius:50%;'
    "border:1.5px solid var(--ink-3);vertical-align:1px}"
    # v1.0.1: the body-map spot of a picked card, text only (never a picture), in the white band
    ".spot{padding:5px 16px 7px;background:var(--card);border-bottom:1px solid var(--line);font-size:13px;"
    "color:var(--ink-2)}"
    "footer{margin:12px 18px 0;font-size:12px;color:var(--ink-3)}"
    "@media print{body{max-width:none;padding:0;background:#fff}"
    ".why,.q ul,.imp div{border:1px solid var(--line)}"
    ".cc{display:block;-webkit-line-clamp:none;overflow:visible}"
    ".red{background:#fff;color:var(--red-ink);border:1.5px solid var(--red)}"
    ".red h2,.red .more{color:var(--red)}"
    ".red::before{background:none;color:var(--red);border:1.5px solid var(--red)}}"
)
#: Owner decision 119: the kinds the card shows as chips, one item each; the rest of ``important``
#: stays in the JSON.
CHIP_KINDS = ("blood_thinner", "allergy", "pregnancy", "child_reported")
#: Values that say only yes / no: a chip prefers an item that says more (the allergy list, the drug).
_BARE = {"Evet", "Hayır", "Bilmiyorum", "Emin değilim"}
#: The important items' kinds (``previsit.IMPORTANT_KINDS``) as the doctor reads them, in that order.
_IMPORTANT = {
    "red_flag": "Kırmızı bayrak",
    "blood_thinner": "Kan sulandırıcı",
    "allergy": "Alerji",
    "medicine": "İlaç",
    "pregnancy": "Gebelik",
    "child_reported": "Çocuğun kendi yanıtı",
}


def _e(value: Any) -> str:
    return escape(str(value), quote=True)


def _more(left: int, tag: str) -> str:
    return f'<{tag} class="more" data-more="{left}">+{left} daha</{tag}>' if left > 0 else ""


def _count(n: int) -> str:
    """How many a section holds, beside its title (the card shows the first few)."""
    return f'<span class="n">{n}</span>' if n > 1 else ""


def _entries(extras: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    found = extras.get(key)
    return [e for e in found if isinstance(e, Mapping)] if isinstance(found, Sequence) else []


def _doctor_attention(extras: Mapping[str, Any]) -> str:
    """K3E-STAFFLINES: the pack's signed "Doktor dikkatine" lines (``d_*`` rule ids) and (kit 3e.1) the
    signed medicine checks (``medcheck_*``) the row carries, in the row's order, right after the
    told-denied lines. Never red, never a level. Absent when none.

    Form audit 2026-12-24 (C-FORM item 5): a line with no ``rule_id`` (a pack's signed pattern note, as
    "Kafa içi basınç artışı bulguları: …", or the unanswered red-flag note of decision 145) is shown here
    too, in the row's order: before, it never reached the card."""
    lines = [
        x
        for x in _entries(extras, "staff_lines")
        if str(x.get("rule_id") or "").startswith(("d_", "medcheck_")) or not str(x.get("rule_id") or "")
    ]
    if not lines:
        return ""
    items = "".join(f'<li data-rule="{_e(x.get("rule_id"))}">{_e(x.get("text_tr"))}</li>' for x in lines)
    return f'<section class="att" data-block="doctor_attention"><h2>Dikkat</h2><ul>{items}</ul></section>'


def _red(extras: Mapping[str, Any]) -> str:
    red = extras.get("red")
    if not (isinstance(red, Mapping) and red.get("value") is True):
        return ""
    sources = _entries(red, "sources")
    items = "".join(
        f'<li data-rule="{_e(s.get("rule_id") or s.get("item_id") or "")}">'
        f"{_e(s.get('label_tr') or s.get('rule_id') or s.get('item_id') or '')}</li>"
        for s in sources[:RED_SHOWN]
    )
    more = _more(len(sources) - RED_SHOWN, "li")
    return f'<section class="red" data-red="true"><h2>KIRMIZI BULGU</h2><ul>{items}{more}</ul></section>'


def _attention(extras: Mapping[str, Any]) -> str:
    """Owner decision 148: each red flag the story told and the patient then denied, in its signed staff
    line, right after the severity (the red band, or its place on a non-red card). Absent when none."""
    lines = [
        x for x in _entries(extras, "staff_lines") if str(x.get("rule_id") or "").startswith("told_denied_")
    ]
    if not lines:
        return ""
    items = "".join(
        f'<li data-item="{_e((x.get("item_ids") or [""])[0])}">{_e(x.get("text_tr"))}</li>' for x in lines
    )
    return f'<section class="att" data-block="told_denied"><h2>Dikkat</h2><ul>{items}</ul></section>'


def _chip_item(found: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    """The item a chip shows: the first that says more than yes / no or a bare number, else the first."""
    for e in found:
        value = str(e.get("value_tr") or "").strip()
        if value and value not in _BARE and not value.isdigit():
            return e
    return found[0]


def _important(extras: Mapping[str, Any]) -> str:
    """Owner decision 119: one chip per must-know kind, in the kinds' order: the kind and one item's value."""
    entries = _entries(extras, "important")
    chips = []
    for kind in CHIP_KINDS:
        found = [e for e in entries if e.get("kind") == kind]
        if not found:
            continue
        e = _chip_item(found)
        chips.append(
            f'<div class="k-{kind}" data-kind="{kind}"><dt>{_e(_IMPORTANT[kind])}</dt>'
            f'<dd><p data-item="{_e(e.get("item_id"))}"><strong>{_e(e.get("label_tr"))}</strong>'
            f'<span dir="auto">{_e(e.get("value_tr"))}</span></p></dd></div>'
        )
    if not chips:
        return ""
    return f'<section class="imp" data-block="important"><h2>Önemli</h2><dl>{"".join(chips)}</dl></section>'


def _field_values(content: Mapping[str, Any], field_map: FieldMap) -> dict[str, tuple[Any, Any]]:
    """field id -> (the map's field, the value the content holds for it)."""
    out: dict[str, tuple[Any, Any]] = {}
    for p in field_map.parts:
        part = content.get(p.id)
        if isinstance(part, Mapping):
            for f in p.fields:
                out.setdefault(f.id, (f, part.get(f.id)))
    return out


def _hours_said(fields: Mapping[str, tuple[Any, Any]]) -> str:
    """An onset in hours as the story states it ("3 saat önce", "bu sabah"), or "": the story field's
    first clause the deterministic duration reader reads in hours."""
    from .understand import parse_duration  # lazy: the renderer stays light for its other callers

    for field, value in fields.values():
        if field.source is None or field.source.rule != "story" or not isinstance(value, str):
            continue
        for clause in re.split(r"[.,;:\n]", value):
            d = parse_duration(clause)
            if d is None or d.unit != "hour":
                continue
            if d.amount == 0.5:
                return "yarım saat önce"
            if d.amount is not None and not d.is_range:
                amount = int(d.amount) if d.amount == int(d.amount) else str(d.amount).replace(".", ",")
                return f"{amount} saat önce"
            quote = " ".join(w for w in d.quote.split() if not w.lower().startswith(("başla", "basla")))
            if quote and len(quote.split()) <= 3:
                return quote  # "bu sabah"
    return ""


def _reason(content: Mapping[str, Any], field_map: FieldMap, extras: Mapping[str, Any]) -> str:
    """Owner decision 119: why the patient came today. The chief complaint as the patient said it (the
    field the booth item ``chief_complaint`` filled, per ``_onvizit.sources``) and when it began (the
    fields the map's ``onset`` rule filled: how many, the unit, the date)."""
    sources = extras.get("sources")
    sources = sources if isinstance(sources, Mapping) else {}
    fields = _field_values(content, field_map)
    filled = [fid for fid, src in sources.items() if isinstance(src, Mapping) and fid in fields]
    complaint = next(
        (
            str(fields[fid][1]).strip()
            for fid in filled
            if sources[fid].get("item") == "chief_complaint" and str(fields[fid][1] or "").strip()
        ),
        "",
    )
    if not complaint:
        return ""
    onset: dict[str, str] = {}
    for fid in filled:
        field, value = fields[fid]
        source = field.source
        if source is None or source.rule != "onset" or not str(value or "").strip():
            continue
        if source.slot == "unit":
            value = next((o.label for o in field.options if o.value == value), value)
        onset.setdefault(source.slot, str(value).strip())
    when = ""
    if onset.get("count") and onset.get("unit"):
        when = f"{onset['count']} {onset['unit'].lower()} önce"
    if not when and onset.get("date") and (hours := _hours_said(fields)):
        # Kit 3f.2e: the form has no hour unit (the map's "today": the date only); the staff still read
        # the patient's own words: "Başlangıç: 3 saat önce (bugün) · 24.12.2026".
        when = f"{hours} (bugün)"
    if onset.get("date"):
        when = f"{when} · {onset['date']}" if when else onset["date"]
    line = f'<p class="onset" data-reason="onset">Başlangıç: {_e(when)}</p>' if when else ""
    return (
        '<section class="why" data-block="reason"><h2>Başvuru nedeni</h2>'
        f'<p class="cc" data-reason="chief_complaint" dir="auto">{_e(complaint)}</p>{line}</section>'
    )


def _question(q: Mapping[str, Any], foreign: bool) -> str:
    """One question, line breaks kept. Owner decision 118: in a session not in Turkish the Turkish
    translation first, the patient's own words small and muted below it and "makine çevirisi"; without
    a (marked) translation the patient's words and "Türkçe çevirisi yok"."""
    source, said = _e(q.get("source")), _e(q.get("text"))
    if not foreign:
        return f'<li data-source="{source}" dir="auto">{said}</li>'
    turkish = q.get("text_tr")
    if q.get("machine_translated") is True and isinstance(turkish, str) and turkish.strip():
        return (
            f'<li data-source="{source}"><span dir="auto">{_e(turkish)}</span>'
            f'<span class="orig" dir="auto">{said}</span><span class="mt">{_MACHINE}</span></li>'
        )
    return (
        f'<li data-source="{source}"><span dir="auto">{said}</span><span class="mt">{_NO_TURKISH}</span></li>'
    )


def _patient_questions(extras: Mapping[str, Any]) -> str:
    """Owner decision 106: the questions the patient passed to the doctor."""
    found = [q for q in _entries(extras, "patient_questions") if str(q.get("text") or "").strip()]
    if not found:
        return ""
    foreign = str(extras.get("language")) in _LANGUAGES
    items = "".join(_question(q, foreign) for q in found[:QUESTIONS_SHOWN])
    return (
        '<section class="q" data-block="patient_questions">'
        f"<h2>Hastanın doktora soruları{_count(len(found))}</h2>"
        f"<ul>{items}{_more(len(found) - QUESTIONS_SHOWN, 'li')}</ul></section>"
    )


#: RB-63: the doctor's mark of a pre-visit stopped before its end (new wording, listed for sign-off).
INCOMPLETE = "Tamamlanmadı"


def _completion(extras: Mapping[str, Any]) -> str:
    found = extras.get("completion")
    if not (isinstance(found, Mapping) and found.get("status") == "incomplete"):
        return ""
    return f'<p class="inc" data-completion="incomplete">{INCOMPLETE}</p>'


#: Site N7: the doctor's line for a visit that ran without the model. Signed by owner decision 162
#: (2026-12-23); shown only while the switch is on, and the row says so either way
#: (``_onvizit.degraded.model``).
DEGRADED_MODEL_NOTICE = (
    "Bu görüşme model olmadan tamamlandı: şikâyet özeti yok, hastanın kendi sözleri aşağıda."
)
DEGRADED_MODEL_NOTICE_SIGNED = True


def _spots(extras: Mapping[str, Any]) -> str:
    """v1.0.1: the signed body-map spot lines (``_onvizit.spots``), text only, under the reason. Absent when
    none; the raw dot is never in the JSON, so never here."""
    lines = _entries(extras, "spots")
    if not lines:
        return ""
    items = "".join(
        f'<li data-item="{_e(x.get("item_id"))}" data-code="{_e(x.get("code"))}" '
        f'data-status="{_e(x.get("status"))}">{_e(x.get("line_tr"))}</li>'
        for x in lines
    )
    return f'<section class="spot" data-block="spot"><ul>{items}</ul></section>'


def _degraded(extras: Mapping[str, Any]) -> str:
    found = extras.get("degraded")
    if not (DEGRADED_MODEL_NOTICE_SIGNED and isinstance(found, Mapping) and found.get("model") is True):
        return ""
    return f'<p class="inc" data-degraded="model">{DEGRADED_MODEL_NOTICE}</p>'


def _when(written_at: Any) -> str:
    """The time the row was written, as the doctor reads it: Türkiye time (UTC+3, no daylight saving).
    The exact timestamp stays in ``_onvizit.written_at``."""
    raw = str(written_at or "")
    try:
        at = datetime.fromisoformat(raw)
    except ValueError:
        return _e(raw)
    if at.tzinfo is not None:
        at = at.astimezone(_TR)
    return f"{at:%d.%m.%Y %H:%M}"


def _footer(extras: Mapping[str, Any]) -> str:
    text = f"Yazılma zamanı: {_when(extras.get('written_at'))}"
    language = _LANGUAGES.get(str(extras.get("language")))
    if language:
        text += (
            f'<span data-language="{_e(extras["language"])}">. Görüşme dili: {language}.'
            " Önemli bölümündeki hasta yanıtları çevrilmeden yazılmıştır.</span>"
        )
    return f"<footer>{text}</footer>"


def render(content: Mapping[str, Any], field_map: FieldMap, *, content_sha256: str) -> str:
    """The card of ``content`` (a ``content_json``) built with ``field_map`` (the map it names).

    ``content_sha256`` is the hash the row stores for this content: the page carries it, so a page and
    a JSON that do not belong together can be told apart."""
    if content.get("form_map_version") != field_map.version:
        raise ValueError("the content was not built with this field map")
    extras = content.get(EXTRAS_KEY)
    extras = extras if isinstance(extras, Mapping) else {}
    return (
        '<!DOCTYPE html>\n<html lang="tr" dir="ltr"><head><meta charset="utf-8">'
        f'<meta name="{META_CONTENT}" content="{_e(content_sha256)}">'
        f'<meta name="{META_MAP}" content="{_e(field_map.version)}">'
        f"<title>Ön vizit özeti</title><style>{_CSS}</style></head><body>"
        f"{_degraded(extras)}{_reason(content, field_map, extras)}{_completion(extras)}{_spots(extras)}"
        f"{_red(extras)}"
        f"{_attention(extras)}{_doctor_attention(extras)}"
        f"<main>{_patient_questions(extras)}{_important(extras)}</main>"
        f"{_footer(extras)}</body></html>\n"
    )
