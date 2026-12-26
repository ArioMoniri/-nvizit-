"""P11: questions and RED scripts are shown verbatim; clip hash equals hash of normalised text_tr."""

from __future__ import annotations

from typing import Any

from hypothesis.stateful import invariant

from onvizit_protocols import onset_subject
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.open_prompts import OPENING_ITEM
from onvizit_protocols.triage import evaluate_predicate
from properties.machine import REGISTRY, SessionMachine
from properties.settings import MACHINE


def _lower_first_tr(label: str) -> str:
    """The signed label as the absent check puts it mid-sentence: its first letter in Turkish lower case."""
    first = {"I": "ı", "İ": "i"}.get(label[:1], label[:1].lower())
    return first + label[1:]


class P11Machine(SessionMachine):
    @invariant()
    def shown_text_is_pack_text(self) -> None:
        q = self.state.question
        if q is not None:
            item = self.p.items[q["item_id"]]
            if q["clarified"]:
                # Pack revision 15 (sign-off item 15): after "Anlamadım" the signed plain-language wording
                # comes first when the item has one, then the clarify template; nothing else.
                rephrasings = [t for t in (item.text_simple_tr, self.p.clarify.get(item.id)) if t]
                assert q["text_tr"] in rephrasings
                expected = q["text_tr"]
            elif self.state.informant == "proxy" and item.text_proxy_tr is not None:
                # Pack revision 20 (sign-off item 7): a relative types; the signed third-person wording.
                expected = item.text_proxy_tr
            elif item.id == OPENING_ITEM and self.p.department_code in REGISTRY.open_prompts.prompts:
                # RB-22 (owner decision 99): the department's signed open prompt is the opening wording.
                expected = REGISTRY.open_prompts.prompts[self.p.department_code]
            else:
                # Pack revision 15 (sign-off item 16): the first signed variant that holds on the confirmed
                # answers and the told values (no brothers and no sisters: the family question leaves the
                # siblings out), else the question.
                told = {
                    f["item_id"]: f["value"]
                    for f in self.state.pending_confirmations or []
                    if not f.get("conflict")
                }
                values = {**told, **{k: v["value"] for k, v in self.state.answers.items()}}
                variants = self.p.variants.get(item.id, ())
                expected = next(
                    (v.text_tr for v in variants if evaluate_predicate(v.when, values)), item.text_tr
                )
            if item.id in onset_subject.ONSET_ITEMS and not q["clarified"]:
                # Kit 3f.2e (SIGNOFF row 42, C-MED and owner signed): the onset question names the
                # complaint; only a wording of the signed onset table is ever shown.
                assert q["text_tr"] in onset_subject.SIGNED_TR, q["text_tr"]
                return
            assert q["text_tr"] == expected
            assert q["clip_sha256"] == clip_sha256(normalise_clip_text(expected))
            assert q["help_tr"] == item.help_tr
            assert q["why_tr"] == item.why_tr
            assert q["options"] == [{"code": o.code, "text_tr": o.text_tr} for o in item.options]
            # Pack revision 10 (F7): the told check is the signed template filled with the signed label
            # and the told value's signed text, never other words.
            told = q.get("told")
            if q.get("confirm_tr") is not None:
                assert told is not None and not q["clarified"]
                if item.kind == "yes_no" and told["value"] == "no":
                    # Pack revision 22 (sign-off item SC8): a told "no" on an item that is no red flag.
                    assert not item.red_flag
                    assert (
                        q["confirm_tr"]
                        == f"Anlattığınıza göre {_lower_first_tr(item.label_tr)} yok, doğru mu?"
                    )
                elif (own := self._told_wording(item, told)) is not None:
                    # Pack revision 33 (owner decision 152, signed in decision 160): a told "yes" is
                    # confirmed in the item's own signed wording (the relative's in a relative's session).
                    assert q["confirm_tr"] == own
                else:
                    assert (
                        q["confirm_tr"]
                        == f"Anlattığınıza göre: {item.label_tr}: {told['value_tr']}. Doğru mu?"
                    )
        red = self.state.red
        if red is not None:
            assert red["text_tr"] == self.p.red_scripts[red["script_id"]]
            assert red["clip_sha256"] == clip_sha256(normalise_clip_text(red["text_tr"]))

    def _told_wording(self, item: Any, told: dict[str, Any]) -> str | None:
        """The signed confirmation of a told "yes" (pack revision 33, decision 152), or None: not a yes/no
        item told "yes", no signed wording, or a child answering (the child's words are signed for the
        question only)."""
        if item.kind != "yes_no" or told.get("value") != "yes" or self.state.answerer == "child":
            return None
        if self.state.informant == "proxy" and item.text_told_proxy_tr:
            return item.text_told_proxy_tr
        return item.text_told_tr


TestP11Machine = P11Machine.TestCase
TestP11Machine.settings = MACHINE


def test_p11_manifest_covers_every_verbatim_text() -> None:
    manifest = REGISTRY.clip_manifest()
    for d in REGISTRY.departments():
        pack = REGISTRY.pack(d.code)
        texts = (
            [i.text_tr for i in pack.items.values()]
            + list(pack.red_scripts.values())
            + list(pack.clarify.values())
        )
        for text in texts:
            h = clip_sha256(normalise_clip_text(text))
            assert manifest[h].text_tr == text or normalise_clip_text(
                manifest[h].text_tr
            ) == normalise_clip_text(text)
