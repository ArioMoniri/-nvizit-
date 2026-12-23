"""Each character's voice, chosen by the character's sex (owner decision 164).

Viva (female) and Vida (male) speak cloud voices only; Vela speaks the on-prem text-to-speech (owner decision
103). Both generators ask this for the voice of the character they render, and both refuse a voice the
catalogue (``onvizit_protocols.voices``) knows to be of the other sex: the cloud provider gets the
character's voice id (``voices.viva.cloud_voice_id``, ``voices.vida.cloud_voice_id``), the on-prem endpoint
the character's voice name (``voices.vela.on_prem_voice``, else ``tts.voice``; Viva's own female on-prem
voice for her live lines on the pod, ``voices.viva.on_prem_voice``, owner decision 183). The on-prem engine's
API lists no sex, so the voices installed on a pod are named in ``voices.on_prem_sexes``.

Until the admin panel sets a key, the voices are the ones this process was started with: Viva's cloud voice
``ONVIZIT_TTS_VOICE_ID``, Vela's ``tts.voice``, Vida none.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from onvizit_protocols import voices

from onvizit_inference.config import Settings

log = logging.getLogger(__name__)


@dataclass
class CharacterVoices:
    cloud: dict[str, str] = field(default_factory=dict)
    on_prem: dict[str, str] = field(default_factory=dict)
    #: The on-prem voice used for a character with none of its own (``tts.voice``).
    on_prem_default: str = "default"
    on_prem_sexes: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_settings(cls, settings: Settings) -> CharacterVoices:
        on_prem = {"viva": settings.tts_voice_viva} if settings.tts_voice_viva else {}
        return cls(cloud={"viva": settings.tts_voice_id}, on_prem=on_prem, on_prem_default=settings.tts_voice)

    def catalogue(self) -> voices.Catalogue:
        return voices.catalogue().with_on_prem(self.on_prem_sexes)

    def cloud_voice(self, character: str) -> str:
        """The character's cloud voice id ("" when none). Raises :class:`voices.VoiceSexError` for a voice of
        the other sex."""
        return voices.choose_voice(character, "cloud", self.cloud.get(character, ""), self.catalogue())

    def on_prem_voice(self, character: str = voices.OFFSCREEN, default: str | None = None) -> str:
        """The character's on-prem voice name; ``default`` (else ``tts.voice``) when it has none of its own.
        Raises :class:`voices.VoiceSexError` for a voice of the other sex."""
        voice = self.on_prem.get(character) or (self.on_prem_default if default is None else default)
        return voices.choose_voice(character, "on_prem", voice, self.catalogue())

    def viva_on_prem(self) -> str:
        """Viva's own on-prem voice for her live lines on the pod (owner decision 183); "" when none is set
        (her live lines are then Vela's). Raises :class:`voices.VoiceSexError` for a male voice."""
        return voices.choose_voice("viva", "on_prem", self.on_prem.get("viva", ""), self.catalogue())

    def live_voice(self, adapter: Any, voice: str) -> str:
        """The voice of a live line (``LiveSpeech.choose``). Through the cloud provider live lines are Viva's
        (the cloud profile); through the on-prem endpoint they are Vela's (owner decision 103), whose voice
        is her own or, without one, ``voice`` (``tts.voice`` as the panel set it)."""
        if getattr(adapter, "name", "") == "elevenlabs":
            return self.cloud_voice("viva") or voice
        return self.on_prem_voice("vela", default=voice)

    def apply(self, values: Mapping[str, Any]) -> None:
        """The keys set from the panel (``changed``); an absent key keeps its value."""
        for character in ("viva", "vida"):
            key = f"voices.{character}.cloud_voice_id"
            if isinstance(values.get(key), str):
                self.cloud[character] = values[key]
        for character in ("viva", "vela"):
            key = f"voices.{character}.on_prem_voice"
            if isinstance(values.get(key), str):
                self.on_prem[character] = values[key]
        if isinstance(values.get("tts.voice"), str) and values["tts.voice"]:
            self.on_prem_default = values["tts.voice"]
        if isinstance(values.get("voices.on_prem_sexes"), Mapping):
            self.on_prem_sexes = {str(k): str(v) for k, v in values["voices.on_prem_sexes"].items()}
        for character, provider, voice in (
            ("viva", "cloud", self.cloud.get("viva", "")),
            ("vida", "cloud", self.cloud.get("vida", "")),
            ("vela", "on_prem", self.on_prem.get("vela") or self.on_prem_default),
            ("viva", "on_prem", self.on_prem.get("viva", "")),
        ):
            found = voices.check_voice(character, provider, voice, self.catalogue())
            if found is not None and found.severity == "error":
                # The api refuses such a value when it is saved; a stored one is never used to speak.
                log.warning("voice refused: %s", found.message)
