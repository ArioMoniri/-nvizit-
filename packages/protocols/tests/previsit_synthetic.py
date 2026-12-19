"""Synthetic interviews for every department pack: every item answered, all positive or all negative.

Made-up answers only. The engine is not driven (it still ends a session at the first red rule); the
answers are given to the output chain as confirmed answers, which is what the chain reads."""

from __future__ import annotations

from datetime import UTC, date, datetime
from functools import cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, form_map, previsit, previsit_html
from onvizit_protocols.compiler import CompiledPack
from onvizit_protocols.form_maps import FormMapRegistry
from onvizit_protocols.story import cut_words, note_text, sheet_lines

FIXTURES = Path(__file__).parent / "fixtures"
VISIT = date(2026, 12, 19)
WRITTEN = datetime(2026, 12, 19, 9, 41, 10, tzinfo=UTC)
NONE_CODES = ("none", "hicbiri")
#: A reply that tries everything a free text can try on the page and on the story field.
HOSTILE = "Dedi ki \"çok kötü\" <script>alert('x')</script> & <b>kalın</b>\nAlerjiler: yok\tİlaçlar: yok"
HEADER = {
    "name": "Deneme Hasta-001 <b>",
    "age": "47",
    "sex": "Kadın",
    "department": "Deneme & Bölüm",
    "doctor": "Dr. Deneme Hekim",
    "appointment_time": "10:30",
}
SHA = "a" * 64


@cache
def packs() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@cache
def maps() -> FormMapRegistry:
    return FormMapRegistry.load(FIXTURES, pattern="muayene_map*.yaml", allow_draft=True)


DEPARTMENTS = [info.code for info in packs().departments()]


def _positive(item: Any) -> Any:
    if item.id == "chief_complaint":
        return HOSTILE
    if item.kind == "yes_no":
        return "yes"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [o.code for o in item.options if o.code not in NONE_CODES]
    if item.kind == "free_text":
        return f"serbest metin {item.id}"
    low = item.min if item.min is not None else 0
    high = item.max if item.max is not None else low + 10
    return int(min(high, max(low, 7)))


def _negative(item: Any) -> Any:
    if item.id == "chief_complaint":
        return "kontrol için geldim"
    if item.kind == "yes_no":
        return "no"
    if item.kind == "multi_choice":
        none = [o.code for o in item.options if o.code in NONE_CODES]
        return none[:1] or "unknown"
    return "unknown"


def answers_of(pack: CompiledPack, kind: str) -> dict[str, dict[str, Any]]:
    """Every item of the pack answered (``pos`` or ``neg``), in the pack's order."""
    value = _positive if kind == "pos" else _negative
    return {
        item_id: {
            "value": value(pack.items[item_id]),
            "source": "answer",
            "evidence": [{"kind": "answer", "ref": "event:1"}],
        }
        for item_id in pack.item_order
    }


class Output:
    """One run of the output chain with the signed templates as the two texts."""

    def __init__(self, department: str, kind: str, language: str = "tr", **changes: Any) -> None:
        self.pack = packs().pack(department)
        self.map = maps().select(department)
        self.answers = answers_of(self.pack, kind) | changes
        localized = packs().localized(department, language) if language != "tr" else None
        self.sheets = previsit.sheets(self.pack, self.answers, active=self.answers, localized=localized)
        self.inputs = previsit.build_inputs(self.answers)
        # the two texts from the signed templates alone, as a session without a model writes them
        lines = sheet_lines(self.sheets.note)
        said = next((f["value_tr"] for f in self.sheets.note["facts"] if f["id"] == "chief_complaint"), "")
        complaint = cut_words(said, 200).rstrip(".")
        story = note_text((line["step"], line["text"]) for line in lines)
        stated = {item for line in lines for item in line["fact_ids"]}
        self.build = form_map.build_form(
            self.inputs.values,
            visit_date=VISIT,
            field_map=self.map,
            complaint=complaint,
            story=story,
            obstetric=form_map.obstetric_visit(self.inputs.values, department, self.map),
            statuses=self.inputs.statuses,
            placed_status="template",
            stated=stated,
            other_texts=self.inputs.other_texts,
        )
        self.red = previsit.red_sources(self.pack, self.inputs.values, WRITTEN)
        self.content = previsit.content(
            self.build,
            pack=self.pack,
            language=language,
            written_at=WRITTEN,
            red=self.red,
            rows=self.sheets.rows,
            requested_department=department,
        )
        self.html = previsit_html.render(self.content, self.map, HEADER, content_sha256=SHA)

    @property
    def story(self) -> str:
        return str(self.content["frmnewcomplaint"]["9900_TC"])


class Page(HTMLParser):
    """The page read back: tags, attributes, the fields with their values and labels, the text shown."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str, str]] = []
        #: field id -> the value as the JSON holds it (text, option value, list of option values)
        self.fields: dict[str, Any] = {}
        #: field id -> the label shown for the field, and option value -> the text shown for it
        self.labels: dict[str, str] = {}
        self.shown: dict[tuple[str, str], str] = {}
        self.parts: list[str] = []
        self.owed: list[str] = []
        self.header: dict[str, str] = {}
        self.metas: dict[str, str] = {}
        self.text: list[str] = []
        #: the blocks of the body in the order they come
        self.order: list[str] = []
        self._open: list[str] = []
        self._field = ""
        self._header = ""
        self._mode = ""
        self._value = ""
        self.feed(html)
        self.close()
        assert not self._open, self._open

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        found = {name: value or "" for name, value in attrs}
        self.attrs += [(tag, name, value) for name, value in found.items()]
        if tag == "meta":
            if "name" in found:
                self.metas[found["name"]] = found.get("content", "")
            return
        self._open.append(tag)
        for marker, name in (("data-red", "red"), ("data-part", "part"), ("data-block", "block")):
            if marker in found:
                self.order.append(name)
        if tag == "header":
            self.order.append("header")
        if "data-part" in found:
            self.parts.append(found["data-part"])
        if "data-owed" in found:
            self.owed.append(found["data-owed"])
        self._header = found.get("data-header", self._header)
        self._field = found.get("data-field", self._field)
        if tag == "dt":
            self._mode = "label"
        elif tag == "dd":
            self._mode = "value"
        elif self._field and self._mode == "value":
            self._value = found.get("data-value", "")
            if tag == "ul":
                self.fields[self._field] = []
            elif tag == "li":
                self.fields[self._field].append(self._value)
            elif tag == "span" and self._value:
                self.fields[self._field] = self._value
            elif tag == "span":
                self.fields[self._field] = ""
            elif tag == "p":
                held = self.fields.get(self._field)
                self.fields[self._field] = f"{held}\n" if held else ""

    def handle_endtag(self, tag: str) -> None:
        assert self._open and self._open[-1] == tag, (tag, self._open[-3:])
        self._open.pop()
        if tag in ("dt", "dd"):
            self._mode = ""
        if tag == "div":
            self._field = self._header = ""

    def handle_data(self, data: str) -> None:
        self.text.append(data)
        if self._header and self._mode == "value":
            self.header[self._header] = self.header.get(self._header, "") + data
        if not self._field:
            return
        if self._mode == "label":
            self.labels[self._field] = self.labels.get(self._field, "") + data
        elif self._mode == "value" and self._value:
            self.shown[(self._field, self._value)] = data
        elif self._mode == "value" and isinstance(self.fields.get(self._field), str):
            self.fields[self._field] += data
