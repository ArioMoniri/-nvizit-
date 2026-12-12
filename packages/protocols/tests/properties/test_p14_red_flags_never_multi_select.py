"""P14: red-flag items are never rendered as multi-select; the compiler rejects such packs."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols import PackCompileError
from onvizit_protocols.compiler import compile_pack
from onvizit_protocols.dsl import PackSpec
from properties.machine import REGISTRY, REPO_PACKS

COMMONS = {
    name: PackSpec.model_validate(yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")))
    for name in ("common", "ddx_chest_pain", "ddx_headache", "ddx_abdominal_pain", "ddx_obgyn")
}
DEPTS = [d.code for d in REGISTRY.departments()]


def raw(dept: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((REPO_PACKS / f"{dept}.yaml").read_text(encoding="utf-8"))
    return data


# Packs with red-flag items of their own, built on the adult core only.
ATTACKABLE = [
    d
    for d in DEPTS
    if (raw(d).get("includes") or [None])[0] == "common"
    and "common_genel" not in raw(d).get("includes", [])
    and any(i.get("red_flag") for i in raw(d).get("items", []))
]


@settings(max_examples=60, deadline=None)
@given(dept=st.sampled_from(ATTACKABLE), data=st.data())
def test_p14_red_flag_in_multi_select_group_is_rejected(dept: str, data: st.DataObject) -> None:
    r = raw(dept)
    r.setdefault("groups", []).append({"id": "g_attack", "title_tr": "Grup", "multi_select": True})
    flags = [i for i in r["items"] if i.get("red_flag")]
    target = data.draw(st.sampled_from(flags))
    how = data.draw(st.sampled_from(["group", "kind", "both"]))
    if how in {"group", "both"}:
        target["group_id"] = "g_attack"
    if how in {"kind", "both"}:
        target["kind"] = "multi_choice"
        target["options"] = [{"code": "a", "text_tr": "A"}, {"code": "b", "text_tr": "B"}]
    with pytest.raises(PackCompileError, match="P14"):
        compile_pack(PackSpec.model_validate(r), COMMONS)


def test_p14_no_compiled_question_is_multi_select_red_flag() -> None:
    for d in DEPTS:
        pack = REGISTRY.pack(d)
        for item in pack.items.values():
            if item.red_flag:
                assert item.kind != "multi_choice"
                assert item.group_id is None or not pack.groups[item.group_id].multi_select
