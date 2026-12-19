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
_CSS = (
    "body{font-family:sans-serif;font-size:11pt;line-height:1.4;color:#111;margin:1.5em;max-width:60em}"
    "h1{font-size:15pt;margin:0 0 .4em}h2{font-size:12pt;margin:1.2em 0 .3em;border-bottom:1px solid #999}"
    "dl{margin:0}dl div{display:flex;gap:.8em;padding:.15em 0;break-inside:avoid}"
    "dt{flex:0 0 16em;font-weight:bold}dd{margin:0;flex:1}p{margin:.2em 0}"
    "ul{margin:.2em 0;padding-left:1.2em}"
    ".red{border:3px solid #b00020;padding:.5em .8em;margin-bottom:1em}"
    ".red h2{color:#b00020;border:0;margin:0}"
    "header dl div{display:inline-flex;margin-right:1.5em}header dt{flex:none}"
    "footer{margin-top:1.5em;font-size:9pt;color:#444}"
    ".icd{border:1px dashed #666;padding:.4em .8em}.icd h2{border:0}"
    ".icd li{margin:.4em 0;break-inside:avoid}.icd .pair{display:flex;gap:1.5em;flex-wrap:wrap}"
    ".icd .pair span{flex:1 1 18em}.icd .mark,.icd .cite{font-size:9pt;color:#444}"
    "@media print{body{margin:0;max-width:none}section{break-inside:avoid-page}}"
)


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


def _parts(content: Mapping[str, Any], field_map: FieldMap) -> str:
    out = []
    for part in field_map.parts:
        block = content.get(part.id)
        block = block if isinstance(block, Mapping) else {}
        rows = "".join(
            f'<div data-field="{_e(field.id)}"><dt>{_e(field.label)}</dt>'
            f"<dd>{_value(field, block[field.id])}</dd></div>"
            for field in part.fields
            if block.get(field.id)
        )
        if rows:
            out.append(
                f'<section data-part="{_e(part.id)}"><h2>{_e(part.label)}</h2><dl>{rows}</dl></section>'
            )
    return "".join(out)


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
        cite = (
            f'<p class="cite" data-icd="citation">{_e(WHO_CITATION)} Lisans: {_e(WHO_LICENCE_URL)}</p>'
        )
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
        f"<main>{_parts(content, field_map)}{_blocks(extras, field_map)}{_icd(extras)}</main>"
        f"{_footer(content, extras)}</body></html>\n"
    )
