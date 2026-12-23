"""Who speaks a line, and with which voice (owner decision 103).

Three characters speak in the booth. Viva (the host, on screen) and Vida (her colleague) speak only clips
made with their own cloud voices; Viva's lip-sync videos are made from her clips. Vela is a third
character, off screen and never animated, voiced by the on-prem text-to-speech: every line that has no
clip of the intended character's cloud voice is hers (the cloud voice provider is not connected or cannot
be reached, a line the model phrased live, a new wording rendered on the pod). An on-prem voice never
speaks as Viva or Vida.

The voice of each character is pinned when a session starts (:class:`Pin`: provider and voice
fingerprint). Within the session a character's voice never changes: a clip made with other voice settings
is not that character's, and a line whose cloud voice is lost mid-session goes to Vela.

Every stored clip records its provenance: ``speaker``, ``provider`` and the voice (``voice_id`` and
``settings_sha`` in the clip manifest, ``provider`` and ``fingerprint`` on a catalogue asset). This module
holds no I/O beyond reading its own voice catalogue; the clip build, the manifest gate and the API use it
alike.

Each character has a sex and is only ever given a voice of that sex (owner decision 164): Viva is female, Vida
is male, Vela is female (owner decision 172) (:data:`CHARACTER_SEX`). The sex of a voice comes from the voice
catalogue (``voice_catalogue.json`` next to this module: the cloud voice ids and the on-prem voice names, each
with its sex), which a pod extends with the voices installed on it (setting ``voices.on_prem_sexes``).
:func:`check_voice` is the one rule; :func:`choose_voice` is how a voice generator applies it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Literal

Speaker = Literal["viva", "vida", "vela"]
Provider = Literal["cloud", "on_prem"]

SPEAKERS: tuple[Speaker, ...] = ("viva", "vida", "vela")
PROVIDERS: tuple[Provider, ...] = ("cloud", "on_prem")
#: The characters with a cloud voice, and the one voiced on the pod.
CLOUD_SPEAKERS: frozenset[str] = frozenset({"viva", "vida"})
OFFSCREEN: Speaker = "vela"
#: The default name of each character (Viva's and Vida's are the booth's settings; Vela's too).
NAMES: Mapping[str, str] = {"viva": "Viva", "vida": "Vida", "vela": "Vela"}
_ROLES: Mapping[str, Speaker] = {"host": "viva", "colleague": "vida"}
#: Owner decision 202: the told confirmations ("…söylediniz. Doğru anladım mı?", "Anlattığınıza göre: …. Doğru
#: mu?") of every department are said by Vida. They are in no clip list, so on the pod he says them live,
#: with his own male voice of the pod's text-to-speech (``voices.vida.on_prem_voice``); the one exception to
#: "an on-prem voice never speaks as Viva or Vida" above. Without that voice they stay Vela's.
TOLD_CONFIRM_SPEAKER: Speaker = "vida"

Sex = Literal["female", "male"]
SEXES: tuple[Sex, ...] = ("female", "male")
#: Each character's sex (owner decision 164: Viva female, Vida male; owner decision 172: Vela female).
CHARACTER_SEX: Mapping[str, Sex] = {"viva": "female", "vida": "male", "vela": "female"}
#: Turkish names of the sexes, for the admin panel's refusal message.
_SEX_TR: Mapping[str, str] = {"female": "kadın", "male": "erkek"}
CATALOGUE_FILE = Path(__file__).with_name("voice_catalogue.json")


def provider_of(speaker: str) -> Provider:
    if speaker not in SPEAKERS:
        raise ValueError(f"unknown speaker {speaker!r}")
    return "cloud" if speaker in CLOUD_SPEAKERS else "on_prem"


def speaker_for_role(role: str) -> Speaker:
    """The character of a line role: the host's lines are Viva's, the colleague's are Vida's."""
    try:
        return _ROLES[role]
    except KeyError:
        raise ValueError(f"unknown role {role!r}") from None


#: Owner decision 177: the tiers of the main questions, always Viva's (T0 must, T1 core).
MAIN_TIERS: frozenset[str] = frozenset({"T0", "T1"})
#: The pack section of the department's follow-up (detail) questions.
FOLLOWUP_SECTION = "details"


def asker(item: Any, own: bool) -> Speaker:
    """Who asks a signed pack question (owner decision 177). Viva asks the main questions; Vida, after the
    hand-over line, asks the department's prepared follow-up questions: an item written in the department
    pack itself (``own``: not one of the common or differential packs it includes), in its ``details``
    section, of tier T2 or T3, and not a red flag. Every other signed question is Viva's. Who is heard then
    follows :meth:`Pin.resolve`: Vida with his own clip of exactly that text, else Vela (live or her clip)."""
    if not own or bool(getattr(item, "red_flag", False)):
        return "viva"
    if getattr(item, "section", None) != FOLLOWUP_SECTION or getattr(item, "tier", None) in MAIN_TIERS:
        return "viva"
    return "vida"


def _fingerprint(entry: Mapping[str, Any]) -> str:
    return str(entry.get("settings_sha") or entry.get("fingerprint") or "")


def entry_problems(entry: Mapping[str, Any]) -> list[str]:
    """What is wrong with one clip's provenance (closed codes)."""
    speaker, provider = entry.get("speaker"), entry.get("provider")
    if speaker not in SPEAKERS:
        return ["unknown_speaker"]
    if provider not in PROVIDERS:
        return ["unknown_provider"]
    # Owner decision 181: Vela has a cloud voice as well (her shipped clips, under her own clip key); her
    # live lines stay with the on-prem voice.
    if provider != provider_of(str(speaker)) and not (speaker == OFFSCREEN and provider == "cloud"):
        return [f"{speaker}_clip_not_{provider_of(str(speaker))}"]
    # A cloud clip names its voice id (its settings fingerprint may predate pinned settings); an on-prem
    # clip names the fingerprint of the voice that made it.
    if not (entry.get("voice_id") if provider == "cloud" else _fingerprint(entry)):
        return ["no_voice_fingerprint"]
    return []


def manifest_problems(manifest: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Across a whole manifest: each cloud character has one voice, and no two characters share one."""
    by_speaker: dict[str, set[str]] = {}
    for entry in manifest.values():
        if (
            entry.get("provider") == "cloud"
            and entry.get("speaker") in CLOUD_SPEAKERS
            and entry.get("voice_id")
        ):
            by_speaker.setdefault(str(entry["speaker"]), set()).add(str(entry["voice_id"]))
    problems = [f"{s} has {len(ids)} cloud voices" for s, ids in sorted(by_speaker.items()) if len(ids) > 1]
    for first in SPEAKERS:
        for second in SPEAKERS[SPEAKERS.index(first) + 1 :]:
            for shared in sorted(by_speaker.get(first, set()) & by_speaker.get(second, set())):
                problems.append(f"{first} and {second} share voice {shared}")
    return problems


@dataclass(frozen=True)
class Provenance:
    """Who a stored clip speaks as, the provider that made it and its voice fingerprint."""

    speaker: Speaker
    provider: Provider
    fingerprint: str

    @classmethod
    def of_entry(cls, entry: Mapping[str, Any]) -> Provenance:
        """A clip manifest entry. An entry from before provenance was recorded is a cloud clip of the
        host's voice: every clip the build rendered until then was."""
        speaker = entry.get("speaker") if entry.get("speaker") in SPEAKERS else "viva"
        provider = entry.get("provider") if entry.get("provider") in PROVIDERS else provider_of(str(speaker))
        return cls(speaker, provider, _fingerprint(entry))  # type: ignore[arg-type]

    @classmethod
    def of_asset(cls, provider: str, fingerprint: str) -> Provenance:
        """A catalogue asset: a question wording, the host's line; rendered on the pod it is Vela's."""
        if provider == "cloud":
            return cls("viva", "cloud", fingerprint)
        return cls("vela", "on_prem", fingerprint)


@dataclass(frozen=True)
class Voice:
    provider: Provider
    fingerprint: str
    voice_id: str = ""


@dataclass(frozen=True)
class Line:
    """Who says a line, and whether its stored clip may be played (else it is spoken live)."""

    speaker: Speaker
    clip: bool


@dataclass(frozen=True)
class Pin:
    """Each character's voice for one session, fixed at its start. ``None``: no voice of that character
    exists (her lines go to Vela). ``live``: who speaks the lines that have no clip: Viva where live
    speech is her own cloud voice (the cloud profile), Vela on the pod."""

    viva: Voice | None
    vida: Voice | None
    vela: Voice
    live: Speaker

    def voice(self, speaker: str) -> Voice | None:
        return {"viva": self.viva, "vida": self.vida, "vela": self.vela}.get(speaker)

    def owns(self, clip: Provenance) -> bool:
        """The clip was made with its character's pinned voice."""
        pinned = self.voice(clip.speaker)
        return (
            pinned is not None
            and pinned.provider == clip.provider
            and bool(clip.fingerprint)
            and clip.fingerprint == pinned.fingerprint
        )

    def resolve(self, intended: str, clip: Provenance | None, *, model_phrased: bool = False) -> Line:
        """The single rule. The intended character's own clip: hers. Otherwise Vela: with her clip when
        it was made with her pinned voice, else live. A line with no clip at all is the live speaker's,
        except a line the model phrased and a line of a character with no live voice, which are Vela's."""
        if (
            clip is not None
            and clip.speaker == intended
            and clip.speaker in CLOUD_SPEAKERS
            and self.owns(clip)
        ):
            return Line(clip.speaker, True)
        if clip is not None and clip.speaker == OFFSCREEN and self.owns(clip):
            return Line(OFFSCREEN, True)
        if clip is None and not model_phrased and intended == self.live:
            return Line(self.live, False)
        return Line(OFFSCREEN, False)

    def payload(self) -> dict[str, Any]:
        def one(v: Voice | None) -> dict[str, str] | None:
            return (
                None
                if v is None
                else {"provider": v.provider, "fingerprint": v.fingerprint, "voice_id": v.voice_id}
            )

        return {"viva": one(self.viva), "vida": one(self.vida), "vela": one(self.vela), "live": self.live}

    @classmethod
    def from_payload(cls, raw: Any) -> Pin | None:
        def one(v: Any) -> Voice | None:
            if not isinstance(v, Mapping) or v.get("provider") not in PROVIDERS:
                return None
            return Voice(v["provider"], str(v.get("fingerprint") or ""), str(v.get("voice_id") or ""))

        if not isinstance(raw, Mapping) or raw.get("live") not in SPEAKERS:
            return None
        vela = one(raw.get("vela"))
        if vela is None:
            return None
        return cls(one(raw.get("viva")), one(raw.get("vida")), vela, raw["live"])


# --- each character's voice by the character's sex (owner decision 164) -----------------------------------


@dataclass(frozen=True)
class Catalogue:
    """The sex of each known voice, per provider: cloud voice ids and on-prem voice names."""

    cloud: Mapping[str, Sex] = field(default_factory=dict)
    on_prem: Mapping[str, Sex] = field(default_factory=dict)

    def sex_of(self, provider: str, voice: str) -> Sex | None:
        return (self.cloud if provider == "cloud" else self.on_prem).get(voice)

    def with_on_prem(self, extra: Mapping[str, Any] | None) -> Catalogue:
        """This catalogue plus the on-prem voices a pod lists (``voices.on_prem_sexes``), which win."""
        more = {str(k): v for k, v in (extra or {}).items() if v in SEXES}
        return Catalogue(dict(self.cloud), {**self.on_prem, **more})


def _sexes(raw: Any) -> dict[str, Sex]:
    out: dict[str, Sex] = {}
    for voice, entry in (raw or {}).items():
        sex = entry.get("sex") if isinstance(entry, Mapping) else entry
        if sex not in SEXES:
            raise ValueError(f"voice catalogue: {voice!r} has no sex of {SEXES}")
        out[str(voice)] = sex
    return out


def parse_catalogue(raw: Mapping[str, Any]) -> Catalogue:
    return Catalogue(_sexes(raw.get("cloud")), _sexes(raw.get("on_prem")))


@cache
def catalogue() -> Catalogue:
    """The shipped voice catalogue (``voice_catalogue.json``)."""
    return parse_catalogue(json.loads(CATALOGUE_FILE.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class VoiceCheck:
    """One finding about a character's voice. ``severity`` is ``error`` (refused) or ``warning``."""

    character: str
    provider: str
    voice: str
    code: str
    severity: str
    character_sex: str
    voice_sex: str | None

    @property
    def message(self) -> str:
        who = NAMES.get(self.character, self.character)
        if self.code == "voice_sex_mismatch":
            return (
                f"{who} is {self.character_sex}; the {self.provider} voice {self.voice!r} is "
                f"{self.voice_sex}. "
                f"Choose a {self.character_sex} voice for {who}."
            )
        return (
            f"The {self.provider} voice {self.voice!r} of {who} has no known sex; add it to the voice "
            "catalogue "
            "(on-prem voices: setting voices.on_prem_sexes)."
        )

    @property
    def message_tr(self) -> str:
        who = NAMES.get(self.character, self.character)
        if self.code == "voice_sex_mismatch":
            want, got = _SEX_TR[str(self.character_sex)], _SEX_TR[str(self.voice_sex)]
            return (
                f"{who} {want} bir karakter; seçilen ses ({self.voice}) bir {got} sesi. "
                f"{who} için {want} bir ses seçin."
            )
        return f"{who} için seçilen sesin ({self.voice}) cinsiyeti bilinmiyor; ses kataloğuna ekleyin."


def check_voice(character: str, provider: str, voice: str, cat: Catalogue | None = None) -> VoiceCheck | None:
    """What is wrong with giving ``character`` this ``voice`` of ``provider``: a voice of the other sex (an
    error) or a voice of unknown sex (a warning). None: nothing, or no voice set (the character then has none,
    which is not a sex question)."""
    if character not in SPEAKERS:
        raise ValueError(f"unknown speaker {character!r}")
    if not voice:
        return None
    want = CHARACTER_SEX[character]
    got = (cat or catalogue()).sex_of(provider, voice)
    if got is None:
        return VoiceCheck(character, provider, voice, "voice_sex_unknown", "warning", want, got)
    if got != want:
        return VoiceCheck(character, provider, voice, "voice_sex_mismatch", "error", want, got)
    return None


class VoiceSexError(ValueError):
    """A voice generator was asked to speak as a character in a voice of the other sex."""

    def __init__(self, check: VoiceCheck) -> None:
        super().__init__(check.message)
        self.check = check


def choose_voice(character: str, provider: str, voice: str, cat: Catalogue | None = None) -> str:
    """``voice`` for ``character``, as a generator uses it: refused (:class:`VoiceSexError`) when the voice is
    known to be of the other sex. A voice of unknown sex passes (verify and acceptance warn about it)."""
    found = check_voice(character, provider, voice, cat)
    if found is not None and found.severity == "error":
        raise VoiceSexError(found)
    return voice


def sex_problems(manifest: Mapping[str, Mapping[str, Any]], cat: Catalogue | None = None) -> list[VoiceCheck]:
    """Across a clip manifest: each cloud voice of a character once, checked against the character's sex."""
    seen: dict[tuple[str, str], VoiceCheck | None] = {}
    for entry in manifest.values():
        speaker, voice = entry.get("speaker"), str(entry.get("voice_id") or "")
        if entry.get("provider") == "cloud" and speaker in CLOUD_SPEAKERS and voice:
            key = (str(speaker), voice)
            if key not in seen:
                seen[key] = check_voice(str(speaker), "cloud", voice, cat)
    return [c for _, c in sorted(seen.items()) if c is not None]
