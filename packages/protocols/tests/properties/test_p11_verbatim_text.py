"""P11: questions and RED scripts are shown verbatim; clip hash equals hash of normalised text_tr."""

from __future__ import annotations

from hypothesis.stateful import invariant

from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from properties.machine import REGISTRY, SessionMachine
from properties.settings import MACHINE


class P11Machine(SessionMachine):
    @invariant()
    def shown_text_is_pack_text(self) -> None:
        q = self.state.question
        if q is not None:
            item = self.p.items[q["item_id"]]
            expected = self.p.clarify[item.id] if q["clarified"] else item.text_tr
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
                assert (
                    q["confirm_tr"] == f"Anlattığınıza göre: {item.label_tr}: {told['value_tr']}. Doğru mu?"
                )
        red = self.state.red
        if red is not None:
            assert red["text_tr"] == self.p.red_scripts[red["script_id"]]
            assert red["clip_sha256"] == clip_sha256(normalise_clip_text(red["text_tr"]))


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
