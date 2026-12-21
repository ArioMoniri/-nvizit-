"""The page stored in ``previsit_record.html`` (docs/contracts/onprem-v1.md, section 10.4).

The doctor sees it as a small hover window in the hospital's agenda (owner decision 115), so it is a
brief card about 360 to 420 px wide that a typical visit fills without scrolling. It shows, in this
order: the red alert with the labels of its sources (only when the row is red), the questions the
patient passed to the doctor ("Hastanın doktora soruları", first after the red alert: owner decision
106), the important items one line each (red-flag answers, blood thinner, allergies, medicines,
pregnancy, what a child reported: ``_onvizit.important``) and a one-line footer with the time it was
written. A long list shows its first entries and "+N daha". What the appointment service passes
(name, age, sex, appointment time) is in the EHR already and is not on the card (owner decision 118).
In a session not in Turkish each question shows its Turkish machine translation first, the patient's
own words small below it and "makine çevirisi", or the patient's words and "Türkçe çevirisi yok".

Everything else (the form's parts, the owed / told / unanswered lists, the ICD suggestions, the story)
stays in ``content_json``, which this page does not change (owner decision 89), and in the admin
panel's record view.

One self-contained page: inline CSS, no script, no link, no image, no address, nothing that is loaded
or followed. It is rendered from the row's ``content_json`` and the field map that content names (the
page refuses a content built with another map); no identity is given to it, and never the TC number.
Every value shown is a value of the JSON and carries where it came from: ``data-rule`` for a red
source, ``data-kind`` and ``data-item`` for an important item, ``data-source`` for a patient question
and ``data-more`` for the number left out, so the page can be read back and compared with the JSON.
The look is the booth's (the stage's ink, accent and red). Red or not red is the only mark: there is
no colour code and no level.
"""

from __future__ import annotations

from base64 import b64encode
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from html import escape
from importlib.resources import files
from typing import Any

from .form_map import EXTRAS_KEY, FieldMap

__all__ = [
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
#: How many entries a list shows before "+N daha": red sources, important items of one kind, questions.
RED_SHOWN = 4
IMPORTANT_SHOWN = 3
QUESTIONS_SHOWN = 3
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
#: The booth's stage tokens (apps/patient-web/src/app/stage.css: one ink at three strengths, one accent,
#: the "no"/red tone, hairlines), set for a hover window: a 14 px base, values stronger than their
#: labels, one tinted tag per kind of important item, the patient's questions as speech bubbles.
_CSS = (
    _FONT_FACES
    + ":root{--card:#fff;--soft:#f5f6f8;--ink:#1d1d1f;--ink-2:rgba(29,29,31,.82);--ink-3:rgba(29,29,31,.62);"
    "--accent:#1a66e0;--accent-bg:#eef4fe;--red:#c22a4a;--red-bg:#fdecef;--line:rgba(60,60,67,.12);"
    "--amber:#9a5b00;--amber-bg:#fff3df;--violet:#5b45c7;--violet-bg:#f1eefe;--pink:#b0306d;"
    "--pink-bg:#fdeef5;--green:#25744a;--green-bg:#e9f6ef}"
    "*{box-sizing:border-box}"
    "body{margin:0;padding:14px;max-width:420px;background:var(--card);color:var(--ink);"
    'font:14px/1.45 "Vivax Inter",Inter,"SF Pro Text",-apple-system,system-ui,"Segoe UI",Roboto,sans-serif;'
    "-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums}"
    "p,ul,dl,dd,h2{margin:0}ul{padding:0;list-style:none}main{display:grid;gap:12px}"
    "h2{font-size:11.5px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-3);"
    "margin-bottom:6px}"
    ".red{display:grid;grid-template-columns:28px 1fr;gap:0 10px;align-items:start;background:var(--red-bg);"
    "border:1px solid rgba(194,42,74,.35);border-radius:14px;padding:10px 12px}"
    '.red::before{content:"!";grid-row:span 2;width:28px;height:28px;border-radius:50%;background:var(--red);'
    "color:#fff;font-weight:800;font-size:16px;line-height:28px;text-align:center}"
    ".red h2{color:var(--red);margin:3px 0 2px}.red li{font-weight:650;color:#7d1530;font-size:15px}"
    ".q{background:var(--accent-bg);border-radius:14px;padding:10px 12px}.q h2{color:var(--accent)}"
    ".q ul{display:grid;gap:6px}"
    ".q li{white-space:pre-line;background:#fff;border-radius:4px 12px 12px 12px;padding:7px 10px;"
    "box-shadow:0 1px 2px rgba(26,102,224,.12)}"
    # Rows as in the health apps' summaries: the kind as a tinted tag, then label (muted, left) and value
    # (strong, right) on hairline-divided rows.
    ".imp dl{display:grid;gap:12px}.imp div{display:grid}"
    ".imp dt{justify-self:start;white-space:nowrap;font-size:11.5px;font-weight:650;letter-spacing:.01em;"
    "border-radius:10px;corner-shape:squircle;padding:2px 9px;margin-bottom:2px;"
    "background:var(--soft);color:var(--ink-2)}"
    ".imp dd{display:grid;min-width:0}"
    ".imp p{display:flex;justify-content:space-between;align-items:baseline;gap:14px;padding:6px 2px;"
    "border-top:1px solid var(--line)}.imp p:first-child{border-top:0}"
    ".imp strong{font-size:13px;font-weight:450;color:var(--ink-3)}"
    ".imp p span{font-weight:650;color:var(--ink);text-align:right;overflow-wrap:anywhere}"
    ".imp .more{padding:4px 2px 0;border:0}"
    ".k-red_flag dt{background:var(--red-bg);color:var(--red)}.k-red_flag p span{color:var(--red)}"
    ".k-blood_thinner dt{background:var(--amber-bg);color:var(--amber)}"
    ".k-allergy dt{background:var(--amber-bg);color:var(--amber)}"
    ".k-medicine dt{background:var(--violet-bg);color:var(--violet)}"
    ".k-pregnancy dt{background:var(--pink-bg);color:var(--pink)}"
    ".k-child_reported dt{background:var(--green-bg);color:var(--green)}"
    ".more{color:var(--ink-3);font-size:12.5px;font-weight:500}"
    ".q .more{background:none;box-shadow:none;padding:0 4px}"
    ".q li span{display:block}.q .orig{margin-top:3px;font-size:12.5px;color:var(--ink-3)}"
    ".q .mt{justify-self:start;display:inline-block;margin-top:5px;font-size:11px;font-weight:600;"
    "color:var(--ink-3);background:var(--soft);border-radius:999px;padding:1px 8px}"
    "h2 .n{display:inline-block;margin-left:6px;min-width:18px;padding:0 6px;border-radius:999px;"
    "background:rgba(29,29,31,.08);color:var(--ink-2);font-size:11px;line-height:17px;text-align:center;"
    "letter-spacing:0}.q h2 .n{background:#fff;color:var(--accent)}"
    "footer{margin-top:12px;padding-top:8px;border-top:1px solid var(--line);font-size:11.5px;"
    "color:var(--ink-3)}"
    # A small report in liquid glass (owner, 2026-12-21): the Vivax mark and the title on top (CSS
    # only: no image, no extra markup), frosted translucent squircle cards over a soft tinted backdrop.
    "body{display:grid;grid-template-columns:1fr auto;gap:10px 8px;align-content:start;"
    "padding:14px 14px 12px;"
    "background:linear-gradient(160deg,#eaf1fd 0%,#f4f0fb 55%,#eef5f1 100%)}"
    "body>*{grid-column:1/-1;margin:0}"
    'body::before{content:"Vivax";grid-row:1;grid-column:1;align-self:center;justify-self:start;'
    "padding-right:27px;font-size:17px;font-weight:600;letter-spacing:-.015em;line-height:22px;"
    f"color:#2b2b2e;background:{_MARK} right center/22px 22px no-repeat}}"
    'body::after{content:"Ön vizit raporu";grid-row:1;grid-column:2;align-self:center;font-size:10.5px;'
    "font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3);"
    "background:rgba(255,255,255,.6);border:1px solid rgba(255,255,255,.85);border-radius:999px;"
    "padding:3px 9px}"
    ".red,.q,.imp{background:rgba(255,255,255,.6);-webkit-backdrop-filter:blur(18px) saturate(170%);"
    "backdrop-filter:blur(18px) saturate(170%);border:1px solid rgba(255,255,255,.8);border-radius:22px;"
    "corner-shape:squircle;padding:12px 14px;"
    "box-shadow:0 10px 28px rgba(28,40,90,.09),0 1px 2px rgba(28,40,90,.06),"
    "inset 0 1px 0 rgba(255,255,255,.95)}"
    ".red{background:linear-gradient(135deg,rgba(253,232,237,.92),rgba(255,255,255,.6));"
    "border-color:rgba(194,42,74,.28)}"
    ".q{background:linear-gradient(135deg,rgba(232,241,254,.95),rgba(255,255,255,.6))}"
    ".q li{background:rgba(255,255,255,.88);border-radius:16px;corner-shape:squircle;"
    "box-shadow:0 2px 8px rgba(26,102,224,.1),inset 0 1px 0 #fff}"
    "footer{border-top:0;padding:0 4px;margin-top:0}"
    # Eye-catching layer (owner, 2026-12-21): a brand gradient band on top, a solid red alert, bold
    # sentence-case titles, quoted speech bubbles and one tinted mini-card per kind of important item.
    "body::before{grid-column:1/-1;grid-row:1;justify-self:stretch;"
    "margin:-14px -14px 4px;padding:16px 18px 34px;"
    "color:#fff;font-size:18px;font-weight:650;border-radius:0 0 26px 26px;corner-shape:squircle;"
    "background:radial-gradient(circle at 92% -20%,rgba(255,255,255,.35),transparent 45%),"
    "linear-gradient(135deg,#4f46e5 0%,#2563eb 55%,#0d9488 100%)}"
    "body::before{background-image:radial-gradient(circle at 92% -20%,rgba(255,255,255,.35),transparent 45%),"
    f"{_MARK.replace('url(', 'url(', 1)},linear-gradient(135deg,#4f46e5 0%,#2563eb 55%,#0d9488 100%);"
    "background-repeat:no-repeat;background-size:auto,22px 22px,auto;"
    "background-position:0 0,82px 17px,0 0;padding-right:18px}"
    "body::after{grid-row:1;grid-column:2;align-self:start;margin-top:3px;color:#fff;"
    "background:rgba(255,255,255,.18);border-color:rgba(255,255,255,.45)}"
    ".red,.q,.imp{position:relative}"
    ".red{margin-top:-30px;background:linear-gradient(135deg,#e11d48,#be123c);border:0;color:#fff;"
    "box-shadow:0 12px 30px rgba(225,29,72,.35),inset 0 1px 0 rgba(255,255,255,.25)}"
    ".red::before{background:#fff;color:#be123c}.red h2{color:rgba(255,255,255,.85)}"
    ".red li{color:#fff;font-size:16px}"
    "h2{font-size:14px;font-weight:700;letter-spacing:-.005em;text-transform:none;color:var(--ink);"
    "margin-bottom:8px}.q h2{color:#1e40af}.red h2{font-size:11.5px;"
    "letter-spacing:.08em;text-transform:uppercase}"
    "main{margin-top:-30px;position:relative}.red+main{margin-top:0}"
    ".q li{position:relative;padding-left:16px}"
    '.q li::before{content:"";position:absolute;left:7px;top:9px;bottom:9px;width:3px;border-radius:2px;'
    "background:linear-gradient(#4f46e5,#0d9488)}"
    ".imp dl{gap:10px}.imp div{border-radius:16px;corner-shape:squircle;padding:8px 10px 6px 14px;"
    "background:rgba(255,255,255,.7);box-shadow:inset 4px 0 0 var(--bar,#9aa3b2)}"
    ".k-red_flag{--bar:#e11d48}.k-blood_thinner{--bar:#d97706}.k-allergy{--bar:#ea580c}"
    ".k-medicine{--bar:#7c3aed}.k-pregnancy{--bar:#db2777}.k-child_reported{--bar:#16a34a}"
    ".imp dt{background:none!important;padding:0;font-size:12px;font-weight:700;letter-spacing:.02em;"
    "color:var(--bar,#5b6474)!important;text-transform:uppercase}"
    "@media print{body{max-width:none;padding:0;background:none}body::before{color:var(--ink);"
    "background:none;margin:0;padding:0 0 6px}body::after{color:var(--ink-3);"
    "background:none}.red{color:var(--red);margin-top:0}.red li{color:var(--red)}"
    "main{margin-top:0}body::after{border:1px solid var(--line)}"
    ".red,.q,.imp{background:#fff;box-shadow:none;-webkit-backdrop-filter:none;backdrop-filter:none;"
    "border:1px solid var(--line)}.red::before{border:1px solid var(--red);color:var(--red);"
    "background:none}}"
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


def _count(n: int) -> str:
    """How many a section holds, beside its title (the card shows the first few)."""
    return f'<span class="n">{n}</span>' if n > 1 else ""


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


def _important(extras: Mapping[str, Any]) -> str:
    """One row per kind, in the kinds' order; under it one line per item, the first few of the kind."""
    entries = _entries(extras, "important")
    rows = []
    for kind, title in _IMPORTANT.items():
        found = [e for e in entries if e.get("kind") == kind]
        if not found:
            continue
        lines = "".join(
            f'<p data-item="{_e(e.get("item_id"))}"><strong>{_e(e.get("label_tr"))}</strong>'
            f'<span dir="auto">{_e(e.get("value_tr"))}</span></p>'
            for e in found[:IMPORTANT_SHOWN]
        )
        rows.append(
            f'<div class="k-{kind}" data-kind="{kind}"><dt>{_e(title)}</dt>'
            f"<dd>{lines}{_more(len(found) - IMPORTANT_SHOWN, 'p')}</dd></div>"
        )
    if not rows:
        return ""
    shown = sum(e.get("kind") in _IMPORTANT for e in entries)
    return (
        f'<section class="imp" data-block="important"><h2>Önemli{_count(shown)}</h2>'
        f"<dl>{''.join(rows)}</dl></section>"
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
        f"{_red(extras)}"
        f"<main>{_patient_questions(extras)}{_important(extras)}</main>"
        f"{_footer(extras)}</body></html>\n"
    )
