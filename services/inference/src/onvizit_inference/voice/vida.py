"""Vida's own male voice of the pod's text-to-speech (owner decision 202).

The told confirmations of every department ("…söylediniz. Doğru anladım mı?", "Anlattığınıza göre: ….
Doğru mu?") are said by Vida, the colleague, who is a man (decision 164). They are in no clip list, so on the
pod he says them live through the in-house speech service, in a male voice of that service:

- ``voices.vida.on_prem_voice`` (admin panel, Settings › Text to speech): the voice name sent as ``voice``;
- empty, or a name the service does not list, or one it lists as a female voice: the service's default male
  voice, the first voice it lists as male (``HttpTts.voices``);
- neither: no male voice is known, Vida has no on-prem voice and his lines stay Vela's (decision 103); the
  health row ``voice.vida_on_prem`` says ``missing``.

:meth:`VidaVoice.state` is that health answer: ``set``, ``default`` or ``missing``. The voice list is asked at
most once per :data:`LIST_TTL_S`; nothing here is patient data.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

#: How long the speech service's voice list is kept before it is asked again.
LIST_TTL_S = 300.0

State = Literal["set", "default", "missing"]


@dataclass(frozen=True)
class Choice:
    """The voice Vida is given now (None: none) and why (``state``); ``fallback``: the default male voice
    to try when the chosen one fails (None: no other)."""

    voice: str | None
    state: State
    fallback: str | None = None


@dataclass
class VidaVoice:
    #: ``voices.vida.on_prem_voice`` (``ONVIZIT_TTS_VOICE_VIDA`` until the panel sets it).
    configured: str = ""
    #: The sex of the on-prem voices the voice catalogue knows (owner decision 164: ``voice_catalogue.json``
    #: and ``voices.on_prem_sexes``); a voice it names as female is never Vida's, one it names as male is a
    #: candidate where the speech service lists none.
    sexes: Callable[[], Mapping[str, str]] = field(default=lambda: {}, repr=False)
    _listed: list[tuple[str, str | None]] | None = field(default=None, repr=False)
    _at: float = field(default=-1e18, repr=False)

    def set(self, voice: str) -> None:
        self.configured = voice.strip()

    async def listed(self, adapter: Any, *, now: float | None = None) -> list[tuple[str, str | None]]:
        """The speech service's voices, ``(name, sex or None)``; [] when it lists none or cannot be asked."""
        at = time.monotonic() if now is None else now
        if self._listed is None or at - self._at >= LIST_TTL_S:
            lister = getattr(adapter, "voices", None)
            try:
                self._listed = list(await lister()) if lister is not None else []
            except Exception:  # noqa: BLE001 - a service that lists nothing is one with no list
                self._listed = []
            self._at = at
        return self._listed

    async def choose(self, adapter: Any) -> Choice:
        listed = await self.listed(adapter)
        known = dict(self.sexes())
        sexes = {name: sex or known.get(name) for name, sex in listed}
        male = next((name for name, sex in sexes.items() if sex == "male"), None)
        if male is None and not listed:
            male = next((name for name, sex in sorted(known.items()) if sex == "male"), None)
        mine = self.configured
        # The set voice, unless the service lists voices and it is not among them, or it is a female voice.
        female = (sexes.get(mine) if listed else known.get(mine)) == "female"
        if mine and not female and (not listed or mine in sexes):
            return Choice(mine, "set", male if male != mine else None)
        if male is not None:
            return Choice(male, "default")
        return Choice(None, "missing")

    async def state(self, adapter: Any) -> State:
        return (await self.choose(adapter)).state


_MALE = frozenset({"male", "m", "man", "erkek", "masculine"})
_FEMALE = frozenset({"female", "f", "woman", "kadın", "kadin", "feminine"})


def parse_voice_list(body: Any) -> list[tuple[str, str | None]]:
    """A speech service's voice list, as the common shapes give it: a list (or ``voices`` / ``data`` /
    ``items`` of an object) of names, or of objects with a name (``name``, ``id``, ``voice_id``, ``voice``)
    and a sex (``gender`` or ``sex``). At most 256 voices; names of at most 64 characters."""
    if isinstance(body, dict):
        body = next((body[k] for k in ("voices", "data", "items") if isinstance(body.get(k), list)), None)
    if not isinstance(body, list):
        return []
    out: list[tuple[str, str | None]] = []
    for entry in body[:256]:
        name: Any = entry
        sex: str | None = None
        if isinstance(entry, dict):
            name = next(
                (entry[k] for k in ("name", "id", "voice_id", "voice") if isinstance(entry.get(k), str)), None
            )
            raw = str(entry.get("gender") or entry.get("sex") or "").strip().lower()
            sex = "male" if raw in _MALE else "female" if raw in _FEMALE else None
        if isinstance(name, str) and 0 < len(name.strip()) <= 64:
            out.append((name.strip(), sex))
    return out
