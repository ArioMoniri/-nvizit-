"""The page stored in ``previsit_record.html`` (docs/contracts/onprem-v1.md, section 10.4).

The doctor sees it as a small hover window in the hospital's agenda (owner decision 115), so it is a
brief card about 360 to 420 px wide that a typical visit fills without scrolling. It shows, in this
order: the red alert with the labels of its sources (only when the row is red), one identity line
(name, age, sex, appointment time), the questions the patient passed to the doctor ("Hastanın
doktora soruları", first after the red alert and the identity: owner decision 106), the important
items one line each (red-flag answers, blood thinner, allergies, medicines, pregnancy, what a child
reported: ``_onvizit.important``) and a one-line footer with the time it was written. A long list
shows its first entries and "+N daha".

Everything else (the form's parts, the owed / told / unanswered lists, the ICD suggestions, the story)
stays in ``content_json``, which this page does not change (owner decision 89), and in the admin
panel's record view.

One self-contained page: inline CSS, no script, no link, no image, no address, nothing that is loaded
or followed. It is rendered from the row's ``content_json``, the field map that content names (the
page refuses a content built with another map) and the row's identity columns. The TC number is never
given to it. Every value shown is a value of the JSON and carries where it came from: ``data-rule``
for a red source, ``data-kind`` and ``data-item`` for an important item, ``data-source`` for a
patient question, ``data-header`` for an identity value and ``data-more`` for the number left out,
so the page can be read back and compared with the JSON. The look is the booth's (the stage's ink,
accent and red). Red or not red is the only mark: there is no colour code and no level.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from html import escape
from typing import Any

from .form_map import EXTRAS_KEY, FieldMap

__all__ = [
    "HEADER",
    "IMPORTANT_SHOWN",
    "META_CONTENT",
    "META_MAP",
    "QUESTIONS_SHOWN",
    "RED_SHOWN",
    "render",
]

#: ``<meta name>`` of the hash of the content the page was rendered from, and of its map version.
META_CONTENT = "onvizit-content-sha256"
META_MAP = "onvizit-form-map"
#: The identity values on the card's one line, in order (keys of ``header``); a missing one is a dash.
HEADER = ("name", "age", "sex", "appointment_time")
#: How many entries a list shows before "+N daha": red sources, important items of one kind, questions.
RED_SHOWN = 4
IMPORTANT_SHOWN = 3
QUESTIONS_SHOWN = 3
_LANGUAGES = {"en": "İngilizce", "ar": "Arapça", "ru": "Rusça"}
#: The booth's stage tokens (apps/patient-web/src/app/stage.css): one ink at three strengths, one
#: accent, the "no"/red tone, hairlines; sized for a hover window.
_CSS = (
    ":root{--card:#fff;--ink:#1d1d1f;--ink-2:rgba(29,29,31,.8);--ink-3:rgba(29,29,31,.66);"
    "--accent:#1a66e0;--red:#c22a4a;--red-bg:#fce4e6;--line:rgba(60,60,67,.14)}"
    "*{box-sizing:border-box}"
    "body{margin:0;padding:12px 14px;max-width:420px;background:var(--card);color:var(--ink);"
    'font:13px/1.38 Inter,"SF Pro Text",-apple-system,system-ui,"Segoe UI",Roboto,sans-serif;'
    "-webkit-font-smoothing:antialiased}"
    "p,ul,dl,dd,h2{margin:0}ul{padding:0;list-style:none}"
    ".red{background:var(--red-bg);border:1.5px solid var(--red);border-radius:12px;padding:7px 10px;"
    "margin-bottom:8px}.red h2{color:var(--red);font-size:12px;font-weight:700;letter-spacing:.06em}"
    ".red li{font-weight:600}"
    "header{font-weight:600;padding-bottom:6px;border-bottom:1px solid var(--line)}"
    "header .sep{color:var(--ink-3);font-weight:400}"
    "section{padding:6px 0;border-bottom:1px solid var(--line)}"
    "h2{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--ink-3);"
    "margin-bottom:2px}"
    ".imp div{display:flex;gap:8px;padding:2px 0}.imp dt{flex:0 0 6rem;color:var(--ink-3)}"
    ".imp dd{flex:1;min-width:0}.imp .k-red_flag dt,.imp .k-red_flag strong{color:var(--red)}"
    "strong{font-weight:600}.q{border-left:3px solid var(--accent);padding-left:8px}"
    ".q li{white-space:pre-line;padding:1px 0}.more{color:var(--ink-3);font-size:12px}"
    "footer{padding-top:5px;font-size:11px;color:var(--ink-3)}"
    "@media print{body{max-width:none;padding:0}}"
)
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


def _entries(extras: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    found = extras.get(key)
    return [e for e in found if isinstance(e, Mapping)] if isinstance(found, Sequence) else []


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


def _identity(header: Mapping[str, str]) -> str:
    def value(key: str) -> str:
        return f'<span data-header="{key}">{_e(header.get(key) or "—")}</span>'

    sep = '<span class="sep"> · </span>'
    return (
        f"<header>{value('name')}{sep}{value('age')} yaş{sep}{value('sex')}{sep}"
        f"Randevu {value('appointment_time')}</header>"
    )


def _important(extras: Mapping[str, Any]) -> str:
    """One row per kind, in the kinds' order; under it one line per item, the first few of the kind."""
    entries = _entries(extras, "important")
    rows = []
    for kind, title in _IMPORTANT.items():
        found = [e for e in entries if e.get("kind") == kind]
        if not found:
            continue
        lines = "".join(
            f'<p data-item="{_e(e.get("item_id"))}"><strong>{_e(e.get("label_tr"))}</strong>: '
            f'<span dir="auto">{_e(e.get("value_tr"))}</span></p>'
            for e in found[:IMPORTANT_SHOWN]
        )
        rows.append(
            f'<div class="k-{kind}" data-kind="{kind}"><dt>{_e(title)}</dt>'
            f"<dd>{lines}{_more(len(found) - IMPORTANT_SHOWN, 'p')}</dd></div>"
        )
    if not rows:
        return ""
    return f'<section class="imp" data-block="important"><h2>Önemli</h2><dl>{"".join(rows)}</dl></section>'


def _patient_questions(extras: Mapping[str, Any]) -> str:
    """Owner decision 106: the patient's own words, line breaks kept."""
    found = [q for q in _entries(extras, "patient_questions") if str(q.get("text") or "").strip()]
    if not found:
        return ""
    items = "".join(
        f'<li data-source="{_e(q.get("source"))}" dir="auto">{_e(q.get("text"))}</li>'
        for q in found[:QUESTIONS_SHOWN]
    )
    return (
        '<section class="q" data-block="patient_questions"><h2>Hastanın doktora soruları</h2>'
        f"<ul>{items}{_more(len(found) - QUESTIONS_SHOWN, 'li')}</ul></section>"
    )


def _footer(extras: Mapping[str, Any]) -> str:
    text = f"Yazılma zamanı: {_e(extras.get('written_at', ''))}"
    language = _LANGUAGES.get(str(extras.get("language")))
    if language:
        text += (
            f'<span data-language="{_e(extras["language"])}">. Görüşme dili: {language}.'
            " Hastanın kendi sözleri çevrilmeden yazılmıştır.</span>"
        )
    return f"<footer>{text}</footer>"


def render(
    content: Mapping[str, Any], field_map: FieldMap, header: Mapping[str, str], *, content_sha256: str
) -> str:
    """The card of ``content`` (a ``content_json``) built with ``field_map`` (the map it names).

    ``header`` holds the row's identity columns; the card shows the keys of :data:`HEADER` (a missing
    one shows a dash). ``content_sha256`` is the hash the row stores for this content: the page carries
    it, so a page and a JSON that do not belong together can be told apart."""
    if content.get("form_map_version") != field_map.version:
        raise ValueError("the content was not built with this field map")
    extras = content.get(EXTRAS_KEY)
    extras = extras if isinstance(extras, Mapping) else {}
    return (
        '<!DOCTYPE html>\n<html lang="tr" dir="ltr"><head><meta charset="utf-8">'
        f'<meta name="{META_CONTENT}" content="{_e(content_sha256)}">'
        f'<meta name="{META_MAP}" content="{_e(field_map.version)}">'
        f"<title>Ön vizit özeti</title><style>{_CSS}</style></head><body>"
        f"{_red(extras)}{_identity(header)}"
        f"<main>{_patient_questions(extras)}{_important(extras)}</main>"
        f"{_footer(extras)}</body></html>\n"
    )
