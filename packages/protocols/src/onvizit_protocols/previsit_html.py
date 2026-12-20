"""The page stored in ``previsit_record.html`` (docs/contracts/onprem-v1.md, section 10.4).

One self-contained page: inline CSS, no script, no link, no image, nothing that is loaded or followed.
The only addresses on it are WHO's, printed as text beside an ICD-11 suggestion. It is rendered from
three things and nothing else: the row's ``content_json``, the field map that content names (for the
labels and the option texts: the JSON holds only ids and option values, and a jsonb column does not
keep key order, so the order is the map's too) and the row's identity columns (name, age, sex,
department, doctor, appointment time). The TC number is never given to it.

Every value shown is a value of the JSON: a filled field appears once, with its label, under its part;
an empty field does not appear. Each carries its field id (``data-field``) and, for a choice, the
option value (``data-value``), so the page can be read back and compared with the JSON.

The order is the doctor's (owner decision 89): the red banner (only when the row is red), the identity
lines, the patient's questions for the doctor (owner decision 106, only when asked), the important items
(red-flag answers, blood thinner, allergies, medicines, pregnancy, what a
child reported), the form's parts in the map's order (the general parts, then the department's own),
the lists of what is owed or unconfirmed, the ICD suggestions with the WHO citation, and the story
last. The look is the booth's (the stage's neutral page, one ink, one accent, white cards); it prints
on one column. Red or not red is the only mark: there is no colour code and no level.
"""

from __future__ import annotations

from collections.abc import Mapping
from html import escape
from typing import Any

from .form_map import EXTRAS_KEY, Field, FieldMap
from .icd_import import WHO_CITATION, WHO_LICENCE_URL
from .story import NOTE_HEADINGS

__all__ = ["HEADER", "ICD_MARK", "META_CONTENT", "META_MAP", "render"]

#: ``<meta name>`` of the hash of the content the page was rendered from, and of its map version.
META_CONTENT = "onvizit-content-sha256"
META_MAP = "onvizit-form-map"
#: The identity lines, in order: key of ``header`` and the label shown.
HEADER = (
    ("name", "Hasta"),
    ("age", "Yaş"),
    ("sex", "Cinsiyet"),
    ("department", "Bölüm"),
    ("doctor", "Doktor"),
    ("appointment_time", "Randevu saati"),
)
_LANGUAGES = {"en": "İngilizce", "ar": "Arapça", "ru": "Rusça"}
_UNANSWERED = {"skipped": "Atlandı", "not_asked": "Sorulmadı"}
_NOTE_MODES = {"model": "model", "mixed": "model ve şablon", "template": "şablon"}
#: The booth's stage tokens (apps/patient-web/src/app/stage.css): neutral page, one ink at three
#: strengths, one accent, the "no"/red tone; white cards with the stage's rounded corners.
_CSS = (
    ":root{--page:#f5f5f3;--card:#fff;--ink:#1d1d1f;--ink-2:rgba(29,29,31,.8);--ink-3:rgba(29,29,31,.66);"
    "--accent:#1a66e0;--red:#c22a4a;--red-bg:#fce4e6;--line:rgba(60,60,67,.14);--r:18px}"
    "*{box-sizing:border-box}"
    "body{margin:0;padding:24px;background:var(--page);color:var(--ink);font:15px/1.45 Inter,"
    '"SF Pro Text",-apple-system,system-ui,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}'
    "body>*{max-width:60rem;margin-left:auto;margin-right:auto}"
    "header,main>section,footer{background:var(--card);border-radius:var(--r);padding:16px 20px;"
    "margin-bottom:12px;box-shadow:0 1px 2px rgba(0,0,0,.04)}"
    "h1{font-size:20px;font-weight:700;letter-spacing:-.01em;margin:0 0 8px}"
    "h2{font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--ink-3);"
    "margin:0 0 8px}"
    "dl{margin:0}dl div{display:flex;gap:12px;padding:6px 0;border-top:1px solid var(--line);"
    "break-inside:avoid}dl div:first-child{border-top:0}"
    "dt{flex:0 0 15rem;color:var(--ink-2)}dd{margin:0;flex:1;font-weight:500}p{margin:2px 0}"
    "ul{margin:0;padding-left:1.1em}li{margin:2px 0}"
    "header dl{display:flex;flex-wrap:wrap;gap:4px 24px}header dl div{border:0;padding:0;gap:6px}"
    "header dt{flex:none;color:var(--ink-3)}"
    ".red{background:var(--red-bg);border:2px solid var(--red);border-radius:var(--r);padding:14px 20px;"
    "margin-bottom:12px}.red h2{color:var(--red);font-size:16px;letter-spacing:.06em;margin:0 0 4px}"
    ".imp{border-left:4px solid var(--accent)}.imp li{list-style:none;margin:0;padding:4px 0}"
    ".imp ul{padding:0}.imp .k-red_flag strong{color:var(--red)}"
    ".imp strong{font-weight:600}.imp .kind{color:var(--ink-3);font-size:13px;margin-right:6px}"
    ".icd li{margin:8px 0;break-inside:avoid}.icd .pair{display:flex;gap:20px;flex-wrap:wrap}"
    ".icd .pair span{flex:1 1 18rem}.mark,.cite{font-size:12px;color:var(--ink-3)}"
    "footer{font-size:12px;color:var(--ink-3)}"
    "@media print{body{background:#fff;padding:0;font-size:10.5pt}"
    "header,main>section,footer{box-shadow:none;border:1px solid var(--line);padding:8px 12px}"
    "section{break-inside:avoid-page}}"
)
#: The important items' kinds (``previsit.IMPORTANT_KINDS``) as the doctor reads them.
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


def _story(text: str) -> str:
    known = set(NOTE_HEADINGS.values())
    out = []
    for line in text.splitlines():
        head, _, rest = line.partition(": ")
        if head in known and rest:
            out.append(f'<p data-heading="{_e(head)}" dir="auto"><strong>{_e(head)}:</strong> {_e(rest)}</p>')
        else:
            out.append(f'<p data-heading="" dir="auto">{_e(line)}</p>')
    return "".join(out)


def _value(field: Field, value: Any) -> str:
    labels = {option.value: option.label for option in field.options}
    if field.kind == "multi":
        items = "".join(f'<li data-value="{_e(v)}">{_e(labels.get(v, v))}</li>' for v in value)
        return f"<ul>{items}</ul>"
    if field.kind == "single":
        return f'<span data-value="{_e(value)}">{_e(labels.get(value, value))}</span>'
    if field.source is not None and field.source.rule == "story":
        return _story(value)
    return f'<span dir="auto">{_e(value)}</span>'


def _is_story(field: Field) -> bool:
    return field.source is not None and field.source.rule == "story"


def _row(field: Field, value: Any) -> str:
    return f'<div data-field="{_e(field.id)}"><dt>{_e(field.label)}</dt><dd>{_value(field, value)}</dd></div>'


def _parts(content: Mapping[str, Any], field_map: FieldMap) -> str:
    out = []
    for part in field_map.parts:
        block = content.get(part.id)
        block = block if isinstance(block, Mapping) else {}
        rows = "".join(
            _row(field, block[field.id])
            for field in part.fields
            if block.get(field.id) and not _is_story(field)
        )
        if rows:
            out.append(
                f'<section data-part="{_e(part.id)}"><h2>{_e(part.label)}</h2><dl>{rows}</dl></section>'
            )
    return "".join(out)


def _story_block(content: Mapping[str, Any], field_map: FieldMap) -> str:
    """The story field, last on the page (its sub-headings: Şikâyet, Özgeçmiş, Soygeçmiş, ...)."""
    for part in field_map.parts:
        block = content.get(part.id)
        for field in part.fields:
            if _is_story(field) and isinstance(block, Mapping) and block.get(field.id):
                return (
                    f'<section data-block="story"><h2>{_e(field.label)}</h2>'
                    f"<dl>{_row(field, block[field.id])}</dl></section>"
                )
    return ""


def _important(extras: Mapping[str, Any]) -> str:
    entries = [e for e in extras.get("important") or [] if isinstance(e, Mapping)]
    items = [
        f'<li data-item="{_e(e.get("item_id"))}" class="k-{_e(e.get("kind"))}">'
        f'<span class="kind">{_e(_IMPORTANT.get(str(e.get("kind")), ""))}</span>'
        f'<strong>{_e(e.get("label_tr"))}</strong>: <span dir="auto">{_e(e.get("value_tr"))}</span></li>'
        for e in entries
        if e.get("kind") in _IMPORTANT
    ]
    if not items:
        return ""
    return f'<section class="imp" data-block="important"><h2>Önemli</h2><ul>{"".join(items)}</ul></section>'


def _patient_questions(extras: Mapping[str, Any]) -> str:
    """Owner decision 106: "Hastanın doktora soruları", first in the page after the red banner; the
    patient's own words, line breaks kept."""
    items = [
        f'<li data-source="{_e(q.get("source"))}">{_e(q.get("text")).replace(chr(10), "<br>")}</li>'
        for q in extras.get("patient_questions") or []
        if isinstance(q, Mapping) and str(q.get("text") or "").strip()
    ]
    return _list("patient_questions", "Hastanın doktora soruları", items)


def _red(extras: Mapping[str, Any]) -> str:
    red = extras.get("red")
    if not (isinstance(red, Mapping) and red.get("value") is True):
        return ""
    items = "".join(
        f'<li data-rule="{_e(s.get("rule_id") or s.get("item_id") or "")}">'
        f"{_e(s.get('label_tr') or s.get('rule_id') or s.get('item_id') or '')}</li>"
        for s in red.get("sources") or []
        if isinstance(s, Mapping)
    )
    return f'<section class="red" data-red="true"><h2>KIRMIZI BULGU</h2><ul>{items}</ul></section>'


def _list(block: str, title: str, items: list[str]) -> str:
    return (
        f'<section data-block="{block}"><h2>{_e(title)}</h2><ul>{"".join(items)}</ul></section>'
        if items
        else ""
    )


def _blocks(extras: Mapping[str, Any], field_map: FieldMap) -> str:
    labels = {field.id: field.label for field in field_map.fields()}
    owed = [
        f'<li data-owed="{_e(field_id)}">{_e(labels.get(field_id, field_id))}</li>'
        for field_id in extras.get("unfilled_required") or []
    ]
    told = [
        f'<li data-item="{_e(row.get("item_id"))}" dir="auto">'
        f"{_e(row.get('label_tr'))}: {_e(row.get('value_tr'))}</li>"
        for row in extras.get("unconfirmed_told") or []
    ]
    unanswered = [
        f'<li data-item="{_e(row.get("item_id"))}">{_e(row.get("label_tr"))}'
        f" ({_e(_UNANSWERED.get(str(row.get('status')), ''))})</li>"
        for row in extras.get("unanswered") or []
    ]
    return (
        _list("owed", "Doktorun tamamlayacağı zorunlu alanlar", owed)
        + _list("told", "Hastanın anlattığı, doğrulanmamış bilgiler", told)
        + _list("unanswered", "Yanıtlanmayan sorular", unanswered)
    )


_ICD_TITLE = "Tanı kodu önerileri (ICD-10 ve ICD-11)"
#: Shown on the section and on every item (contract section 11): a suggestion, never a diagnosis.
ICD_MARK = "Öneri: hekim onayı gerekir"
_ICD_NOTICE = (
    f"{ICD_MARK}. Bu kodlar tanı değildir; hastanın bu görüşmede onayladığı bilgilerden üretilmiş "
    "önerilerdir ve hastaya gösterilmemiştir."
)
_ICD_SYSTEMS = (("icd10", "ICD-10"), ("icd11", "ICD-11"))
_ICD_GROUPS = {"symptom": "Belirti", "stated_condition": "Hastanın bildirdiği hastalık"}


def _icd_code(system: str, name: str, entry: Mapping[str, Any]) -> str:
    uri = f" ({_e(entry['uri'])})" if entry.get("uri") else ""
    return (
        f'<span data-system="{system}" data-code="{_e(entry.get("code"))}">'
        f"<strong>{name} {_e(entry.get('code'))}</strong> {_e(entry.get('title'))}{uri}</span>"
    )


def _icd(extras: Mapping[str, Any]) -> str:
    """The suggestions, in a section of their own: an ICD-10 and an ICD-11 code side by side where the
    map pairs them, else the one code. Nothing when ICD is off, unavailable or suggested nothing."""
    icd = extras.get("icd_suggestions")
    if not (isinstance(icd, Mapping) and icd.get("status") == "ok"):
        return ""
    items = [item for item in icd.get("items") or [] if isinstance(item, Mapping)]
    if not items:
        return ""
    rows = []
    for n, item in enumerate(items, start=1):
        codes = "".join(
            _icd_code(system, name, item[system])
            for system, name in _ICD_SYSTEMS
            if isinstance(item.get(system), Mapping)
        )
        notes = [_ICD_GROUPS.get(str(item.get("group")), "")]
        if item.get("level") == "category":
            notes.append("üst kategori")
        if item.get("side"):
            notes.append(f"Taraf: {item['side']}")
        notes.append(ICD_MARK)
        rows.append(
            f'<li data-icd-item="{n}" data-mapped="{"true" if item.get("mapped") is True else "false"}"'
            f' data-group="{_e(item.get("group"))}"><div class="pair">{codes}</div>'
            f'<p class="mark">{_e(" · ".join(note for note in notes if note))}</p></li>'
        )
    tables = icd.get("tables") if isinstance(icd.get("tables"), Mapping) else {}
    editions = "; ".join(str(tables[system]) for system, _ in _ICD_SYSTEMS if tables.get(system))
    cite = ""
    if any(isinstance(item.get("icd11"), Mapping) for item in items):
        cite = f'<p class="cite" data-icd="citation">{_e(WHO_CITATION)} Lisans: {_e(WHO_LICENCE_URL)}</p>'
    return (
        f'<section class="icd" data-block="icd"><h2>{_ICD_TITLE}</h2>'
        f'<p data-icd="notice">{_ICD_NOTICE}</p><ul>{"".join(rows)}</ul>'
        f'<p class="mark" data-icd="tables">Kod tabloları: {_e(editions)}</p>{cite}</section>'
    )


def _footer(content: Mapping[str, Any], extras: Mapping[str, Any]) -> str:
    lines = []
    language = _LANGUAGES.get(str(extras.get("language")))
    if language:
        lines.append(
            f'<p data-language="{_e(extras["language"])}">Görüşme dili: {language}.'
            " Hastanın kendi sözleri çevrilmeden yazılmıştır.</p>"
        )
    note = extras.get("note")
    if isinstance(note, Mapping) and note.get("mode") in _NOTE_MODES:
        lines.append(f"<p>Yakınma ve öykü metni: {_NOTE_MODES[note['mode']]}.</p>")
    approval = extras.get("approval")
    if isinstance(approval, Mapping):
        lines.append(
            "<p>Hasta kendi öyküsünü onayladı.</p>"
            if approval.get("story_approved")
            else "<p>Hasta kendi öyküsünü onaylamadı.</p>"
        )
    pack = extras.get("pack") if isinstance(extras.get("pack"), Mapping) else {}
    lines.append(
        f"<p>Yazılma zamanı: {_e(extras.get('written_at', ''))}. Soru seti: {_e(pack.get('department', ''))}."
        f" Form haritası: {_e(content.get('form_map_version', ''))}.</p>"
    )
    return f"<footer>{''.join(lines)}</footer>"


def render(
    content: Mapping[str, Any], field_map: FieldMap, header: Mapping[str, str], *, content_sha256: str
) -> str:
    """The page of ``content`` (a ``content_json``) with ``field_map`` (the map it names).

    ``header`` holds the row's identity columns under the keys of :data:`HEADER`; a missing one shows a
    dash. ``content_sha256`` is the hash the row stores for this content: the page carries it, so a
    page and a JSON that do not belong together can be told apart."""
    if content.get("form_map_version") != field_map.version:
        raise ValueError("the content was not built with this field map")
    extras = content.get(EXTRAS_KEY)
    extras = extras if isinstance(extras, Mapping) else {}
    identity = "".join(
        f'<div data-header="{key}"><dt>{label}</dt><dd>{_e(header.get(key) or "—")}</dd></div>'
        for key, label in HEADER
    )
    return (
        '<!DOCTYPE html>\n<html lang="tr" dir="ltr"><head><meta charset="utf-8">'
        f'<meta name="{META_CONTENT}" content="{_e(content_sha256)}">'
        f'<meta name="{META_MAP}" content="{_e(field_map.version)}">'
        f"<title>Ön vizit özeti</title><style>{_CSS}</style></head><body>"
        f"{_red(extras)}"
        f"<header><h1>Ön vizit özeti</h1><dl>{identity}</dl></header>"
        f"<main>{_patient_questions(extras)}{_important(extras)}{_parts(content, field_map)}"
        f"{_blocks(extras, field_map)}{_icd(extras)}"
        f"{_story_block(content, field_map)}</main>"
        f"{_footer(content, extras)}</body></html>\n"
    )
