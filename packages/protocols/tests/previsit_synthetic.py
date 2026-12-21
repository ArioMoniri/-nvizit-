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
            facts=self.sheets.note["facts"],
        )
        self.html = previsit_html.render(self.content, self.map, content_sha256=SHA)

    @property
    def story(self) -> str:
        return str(self.content["frmnewcomplaint"]["9900_TC"])


class Page(HTMLParser):
    """The card read back: tags, attributes, what each list shows and leaves out, the text shown."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str, str]] = []
        self.metas: dict[str, str] = {}
        self.text: list[str] = []
        #: the blocks of the body in the order they come: reason, red, patient_questions, important, footer
        self.order: list[str] = []
        #: the reason for the visit: what each part says (``chief_complaint``, ``onset``)
        self.reason: dict[str, str] = {}
        #: the red sources shown (their rule or item id) and their labels
        self.red: list[tuple[str, str]] = []
        #: kind -> the important items shown (item id, label, value)
        self.important: dict[str, list[tuple[str, str, str]]] = {}
        #: the patient's questions shown (source, the text shown first: Turkish when there is a translation)
        self.questions: list[tuple[str, str]] = []
        #: per question: the patient's own words shown below a translation, and the note
        #: ("makine çevirisi", "Türkçe çevirisi yok"); empty for a Turkish session's question
        self.originals: list[tuple[str, str]] = []
        #: block (red, a kind of important item, patient_questions) -> the number "+N daha" says
        self.more: dict[str, int] = {}
        self.footer = ""
        self._open: list[str] = []
        self._at: list[str] = []  # where the text being read goes
        self._block = ""
        self._kind = ""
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
        self._at.append("")
        if "data-red" in found:
            self._block = "red"
            self.order.append("red")
        elif tag == "footer":
            self._block = tag
            self.order.append(tag)
        elif "data-block" in found:
            self._block = found["data-block"]
            self.order.append(self._block)
        if "data-kind" in found:
            self._kind = found["data-kind"]
            self.important[self._kind] = []
        if "data-reason" in found:
            self.reason[found["data-reason"]] = ""
            self._at[-1] = f"reason:{found['data-reason']}"
        elif "data-more" in found:
            self.more[self._kind if self._block == "important" else self._block] = int(found["data-more"])
            self._at[-1] = "more"
        elif "data-rule" in found:
            self.red.append((found["data-rule"], ""))
            self._at[-1] = "red"
        elif "data-item" in found:
            self.important[self._kind].append((found["data-item"], "", ""))
            self._at[-1] = "item"
        elif "data-source" in found:
            self.questions.append((found["data-source"], ""))
            self.originals.append(("", ""))
            self._at[-1] = "question"
        elif tag == "span" and self._where() == "question" and found.get("class") in ("orig", "mt"):
            self._at[-1] = f"question:{found['class']}"
        elif tag == "strong" and self._where() == "item":
            self._at[-1] = "item:label"
        elif tag == "span" and self._where() == "item":
            self._at[-1] = "item:value"

    def _where(self) -> str:
        return next((at for at in reversed(self._at) if at), "")

    def handle_endtag(self, tag: str) -> None:
        assert self._open and self._open[-1] == tag, (tag, self._open[-3:])
        self._open.pop()
        self._at.pop()

    def handle_data(self, data: str) -> None:
        self.text.append(data)
        at = self._where()
        if "footer" in self._open:
            self.footer += data
        if at.startswith("reason:"):
            self.reason[at.split(":", 1)[1]] += data
        elif at == "red":
            rule, label = self.red[-1]
            self.red[-1] = (rule, label + data)
        elif at in ("item:label", "item:value"):
            item, label, value = self.important[self._kind][-1]
            self.important[self._kind][-1] = (
                (item, label + data, value) if at == "item:label" else (item, label, value + data)
            )
        elif at == "question":
            source, text = self.questions[-1]
            self.questions[-1] = (source, text + data)
        elif at.startswith("question:"):
            original, note = self.originals[-1]
            self.originals[-1] = (original + data, note) if at == "question:orig" else (original, note + data)
