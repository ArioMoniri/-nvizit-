"""Catalogue item specs as sent by services/api (from the compiled pack)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ItemKind = Literal["yes_no", "single_choice", "multi_choice", "free_text", "number", "scale"]


class Option(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str
    text_tr: str = ""


class Unit(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str
    text_tr: str = ""


class CatalogueItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    item_id: str = Field(min_length=1, max_length=128)
    label_tr: str = ""
    kind: ItemKind = "yes_no"
    options: list[Option] = Field(default_factory=list)
    unit: Unit | None = None
    red_flag: bool = False
    tier: str | None = None

    def prompt_view(self) -> dict[str, object]:
        view: dict[str, object] = {"item_id": self.item_id, "label_tr": self.label_tr, "kind": self.kind}
        if self.options:
            view["options"] = [{"code": o.code, "text_tr": o.text_tr} for o in self.options]
        if self.unit:
            view["unit"] = self.unit.text_tr or self.unit.code
        return view
