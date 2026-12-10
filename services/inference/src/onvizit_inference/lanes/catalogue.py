"""Catalogue item specs as sent by services/api (from the compiled pack)."""

from __future__ import annotations

from typing import Literal

from onvizit_protocols.answer_support import ItemTerms
from pydantic import BaseModel, ConfigDict, Field

ItemKind = Literal["yes_no", "single_choice", "multi_choice", "free_text", "number", "scale"]


class Option(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str
    text_tr: str = ""
    # The option text in the other patient languages (evidence words for the answer-support check).
    texts: list[str] = Field(default_factory=list, max_length=8)


class Unit(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str
    text_tr: str = ""


class CatalogueItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    item_id: str = Field(min_length=1, max_length=128)
    label_tr: str = ""
    label_texts: list[str] = Field(default_factory=list, max_length=8)
    kind: ItemKind = "yes_no"
    options: list[Option] = Field(default_factory=list)
    unit: Unit | None = None
    red_flag: bool = False
    tier: str | None = None

    def terms(self) -> ItemTerms:
        """Every wording of the label and options, for ``onvizit_protocols.answer_support``."""
        return ItemTerms(
            item_id=self.item_id,
            kind=self.kind,
            labels=tuple(t for t in [self.label_tr, *self.label_texts] if t),
            options={o.code: tuple(t for t in [o.text_tr, *o.texts] if t) for o in self.options},
            unit=self.unit.code if self.unit else None,
            red_flag=self.red_flag,
        )

    def prompt_view(self) -> dict[str, object]:
        view: dict[str, object] = {"item_id": self.item_id, "label_tr": self.label_tr, "kind": self.kind}
        if self.options:
            view["options"] = [{"code": o.code, "text_tr": o.text_tr} for o in self.options]
        if self.unit:
            view["unit"] = self.unit.text_tr or self.unit.code
        return view
