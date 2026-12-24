"""Who speaks each line of a session, and with which voice (owner decisions 103, 104): the single source.

The rule is :meth:`onvizit_protocols.voices.Pin.resolve`. Here the API pins each character's voice when a
session starts (``voices`` in the ``session_started`` payload: provider and voice fingerprint per
character, and who speaks the lines that have no clip), looks up where a stored clip came from (a clip
rendered on this pod by the question catalogue, else the shipped clip manifest), and decides per line:
``speaker`` (``viva``, ``vida`` or ``vela``) and whether its stored clip may be played. A line whose clip
is not its speaker's pinned voice is spoken live, by Vela, so a voice never changes within a session and
an on-prem voice never speaks as Viva or Vida.

Nothing here is patient data: the event holds providers, fingerprints and voice ids only.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from onvizit_protocols import voices
from onvizit_protocols.voices import Line, Pin, Provenance, Voice

from onvizit_api.catalogue import shipped_clips

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded

PINNED = "voices"
#: The fingerprint of the clips a booth without a clip manifest is given (the cloud test and dev stack:
#: every Turkish clip is taken as shipped, see ``BoothService.clip_url_for``).
UNLISTED = "shipped"


def _cloud_voice(entries: Mapping[str, Any], speaker: str) -> Voice | None:
    """The cloud voice a character's shipped clips were made with (the most common, should there be more)."""
    seen = Counter(
        (str(e.get("voice_id") or ""), str(e.get("settings_sha") or ""))
        for e in entries.values()
        if isinstance(e, Mapping)
        and Provenance.of_entry(e).speaker == speaker
        and Provenance.of_entry(e).provider == "cloud"
    )
    if not seen:
        return None
    (voice_id, fingerprint), _ = seen.most_common(1)[0]
    return Voice("cloud", fingerprint, voice_id)


def build_pin(svc: BoothService) -> Pin:
    """Each character's voice now. Viva and Vida: the voice of their shipped clips (else, for Viva, of the
    clips rendered on this pod by the cloud provider); Vela: the on-prem voice of the latest clip rendered
    on this pod. Live lines are Viva's only where live speech is her own cloud voice (the cloud profile)."""
    manifest = svc.s.settings.clips_manifest
    entries = shipped_clips(manifest)
    assets = svc.s.catalogue.voice_assets if svc.s.catalogue is not None else {}
    viva = _cloud_voice(entries, "viva") if manifest else Voice("cloud", UNLISTED)
    if viva is None:
        cloud = [a for a in assets.values() if a[0] == "cloud"]
        viva = Voice("cloud", max(cloud, key=lambda a: a[2])[1]) if cloud else None
    on_prem = [a for a in assets.values() if a[0] == "on_prem"]
    # Owner decision 181: on the cloud profile Vela's shipped cloud clips are hers (pinned like Viva's);
    # on the pod she stays the on-prem live voice (decision 103).
    cloud_profile = getattr(svc.s.settings, "deployment", "cloud") == "cloud"
    cloud_vela = _cloud_voice(entries, "vela") if cloud_profile else None
    vela = cloud_vela or Voice("on_prem", max(on_prem, key=lambda a: a[2])[1] if on_prem else "")
    live = "viva" if cloud_profile and viva is not None else "vela"
    return Pin(viva=viva, vida=_cloud_voice(entries, "vida"), vela=vela, live=live)


def pin_of(svc: BoothService, loaded: Loaded) -> Pin:
    """The voices pinned at the session's start; a log from before pinning gets today's."""
    start = loaded.events[0].payload if loaded.events else {}
    return Pin.from_payload(start.get(PINNED)) or build_pin(svc)


def provenance(svc: BoothService, clip_sha256: str) -> Provenance:
    """Where the clip of this key came from: a clip rendered on this pod, else the shipped one."""
    catalogue = svc.s.catalogue
    asset = catalogue.voice_assets.get(clip_sha256) if catalogue is not None else None
    if asset is not None:
        return Provenance.of_asset(asset[0], asset[1])
    manifest = svc.s.settings.clips_manifest
    if not manifest:
        return Provenance("viva", "cloud", UNLISTED)
    entry = shipped_clips(manifest).get(clip_sha256)
    return Provenance.of_entry(entry) if isinstance(entry, Mapping) else Provenance("viva", "cloud", "")


def line(
    svc: BoothService,
    pin: Pin,
    clip_sha256: Any,
    language: str,
    *,
    intended: str = "viva",
    model_phrased: bool = False,
    clip_url: str | None = None,
) -> tuple[Line, str | None]:
    """The speaker of one line and the clip URL the booth may play for it (None: spoken live)."""
    url = clip_url or svc.clip_url_for(clip_sha256, language)
    clip = provenance(svc, clip_sha256) if url and isinstance(clip_sha256, str) else None
    decided = pin.resolve(intended, clip, model_phrased=model_phrased)
    # Voice P0 (kit 3f): a cloud clip of the host rendered on this pod with other voice settings than the
    # shipped clips is still her own voice. Where the shipped clip of that key is hers under the pin, the line
    # stays hers (her clip, her lip sync) instead of going to Vela, live. A pod render by the on-prem voice
    # is never taken for hers.
    if not decided.clip and clip is not None and clip.provider == "cloud" and isinstance(clip_sha256, str):
        shipped = _shipped(svc, clip_sha256)
        if shipped is not None and shipped != clip:
            again = pin.resolve(intended, shipped, model_phrased=model_phrased)
            if again.clip:
                decided = again
    return decided, url if decided.clip else None


def _shipped(svc: BoothService, clip_sha256: str) -> Provenance | None:
    """The shipped manifest's provenance of this key, when the manifest lists it."""
    manifest = svc.s.settings.clips_manifest
    entry = shipped_clips(manifest).get(clip_sha256) if manifest else None
    return Provenance.of_entry(entry) if isinstance(entry, Mapping) else None


def session_line(
    svc: BoothService,
    loaded: Loaded,
    clip_sha256: Any,
    language: str,
    *,
    intended: str = "viva",
    model_phrased: bool = False,
) -> tuple[Line, str | None]:
    """:func:`line` with the voices pinned for this session: the one entry for lines outside the pack's
    questions (side replies, the check of an earlier yes, the closing question)."""
    return line(
        svc, pin_of(svc, loaded), clip_sha256, language, intended=intended, model_phrased=model_phrased
    )


def utterance_audio(session_id: Any, clip_url: str | None) -> dict[str, Any]:
    """The ``audio`` of an utterance: its resolved clip, else live speech by the session endpoint."""
    if clip_url:
        return {"kind": "clip", "url": clip_url}
    return {"kind": "live", "url": f"/api/v1/sessions/{session_id}/tts"}


def names(values: Mapping[str, Any]) -> dict[str, str]:
    """The characters' names as the booth shows them (Vida's and Vela's are settings)."""
    return {
        "viva": voices.NAMES["viva"],
        "vida": str(values.get("colleague.name") or "").strip() or voices.NAMES["vida"],
        "vela": str(values.get("vela.name") or "").strip() or voices.NAMES["vela"],
    }
