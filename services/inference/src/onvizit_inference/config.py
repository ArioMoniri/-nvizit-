"""Runtime configuration, read once from the environment.

Secrets (API keys, tokens) are read from the environment only; they are never logged and never
returned by any endpoint. In k8s they are projected from OpenBao.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    return int(raw) if raw else default


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    return float(raw) if raw else default


def _env_bounded(name: str, default: float, low: float, high: float) -> float:
    """A float in [low, high]; out-of-range or unparsable values fail startup."""
    raw = _env(name)
    try:
        value = float(raw) if raw else default
    except ValueError as exc:
        raise ValueError(f"{name}: not a number: {raw!r}") from exc
    if not low <= value <= high:
        raise ValueError(f"{name}: {value} is outside [{low}, {high}]")
    return value


def _env_seed(name: str, default: int) -> int:
    raw = _env(name)
    try:
        value = int(raw) if raw else default
    except ValueError as exc:
        raise ValueError(f"{name}: not an integer: {raw!r}") from exc
    if not 0 <= value <= TTS_SEED_MAX:
        raise ValueError(f"{name}: {value} is outside [0, {TTS_SEED_MAX}]")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name).lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name}: not a boolean: {raw!r}")


def _env_choice(name: str, default: str, allowed: tuple[str, ...]) -> str:
    value = _env(name) or default
    if value not in allowed:
        raise ValueError(f"{name}: {value!r} is not one of {', '.join(allowed)}")
    return value


def _env_list(name: str, default: str = "") -> tuple[str, ...]:
    return tuple(p.strip() for p in _env(name, default).split(",") if p.strip())


def _env_map(name: str) -> dict[str, str]:
    """Parse ``key=value,key2=value2`` (region → filesystem name; caller → internal token)."""
    out: dict[str, str] = {}
    for part in _env_list(name):
        key, sep, value = part.partition("=")
        if sep and key.strip() and value.strip():
            out[key.strip()] = value.strip()
    return out


def _default_user_data_template() -> Path:
    """infra/lambda/cloud-init.yaml.tmpl in a checkout, or the copy baked into the image."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "infra" / "lambda" / "cloud-init.yaml.tmpl"
        if candidate.is_file():
            return candidate
    return Path("/app/infra/lambda/cloud-init.yaml.tmpl")


@dataclass(frozen=True)
class Settings:
    # Runtime profile (ONVIZIT_DEPLOYMENT, the same variable services/api reads): ``cloud`` or
    # ``onprem``. Here it only picks the defaults of the model pool settings below and of the ranker.
    deployment: str = "cloud"
    # services/api
    api_base_url: str = "http://api:8000"
    # This service's own token, presented to services/api (MEDLOG writes, model registry).
    internal_token: str = ""
    # Inbound: caller -> token (ONVIZIT_INTERNAL_TOKENS="api=…,booth_bff=…,metrics=…"). The caller name
    # is the role; it is never taken from a request header.
    internal_tokens: dict[str, str] = field(default_factory=dict)
    # LLM env fallback (used when the registry is unreachable or has no entry for a lane)
    llm_base_url: str = ""
    llm_api_key: str = ""
    # The model name sent as ``model`` (``model.name`` in the panel). No built-in name: empty = no model call
    # at all (the lanes take their rules path, as when the model is down).
    llm_model: str = ""
    # ``model.allowed_names``: when set, the only names a call may carry (ONVIZIT_LLM_ALLOWED_NAMES,
    # comma-separated). Empty = no limit on the name (model/guard.py).
    llm_allowed_names: tuple[str, ...] = ()
    # ``model.thinking``: ``off`` (default) sends ``chat_template_kwargs.enable_thinking: false`` with every
    # call.
    llm_thinking: str = "off"
    llm_extra_allowed_hosts: tuple[str, ...] = ()
    # ``[network] allowed_hosts`` of the bootstrap file (ONVIZIT_NETWORK_ALLOWED_HOSTS): when set, the only
    # host names an endpoint address set in the panel may use (onvizit_obs.onnet). Empty: any name that
    # resolves to the pod network only.
    network_allowed_hosts: tuple[str, ...] = ()
    llm_timeout_ms: int = 20000
    # Per-lane model call timeouts (``model.timeout_ms.planner`` / ``.extraction`` / ``.summary`` in the
    # panel): sized for a model that takes about 6 s to answer, with room for a long prompt. The api waits
    # 3 s longer than the lane, so the lane's own answer (a fallback) arrives first.
    llm_timeout_ms_planner: int = 20000
    llm_timeout_ms_extraction: int = 25000
    llm_timeout_ms_summary: int = 45000
    # How a chat_completions endpoint is asked for JSON (``model.json_mode``, llm.py): json_schema,
    # json_object or off; a 400 steps an endpoint down by itself.
    llm_json_mode: str = "json_schema"
    # Wire format of the env-fallback endpoint: openai_compatible (chat completions) or
    # openai_responses (POST …/responses with {model, instructions, input}; the on-prem endpoint).
    llm_provider: str = "openai_compatible"
    # Model calls in flight at once, all lanes together (1..256).
    llm_max_parallel: int = 64
    # Retries of a call that got no answer (connection error, 429, 502, 503), with backoff
    # llm_backoff_ms x 2^n and jitter. A timeout is not retried.
    llm_retries: int = 1
    llm_backoff_ms: int = 200
    # One repair call when a structured answer fails validation (openai_responses and new jobs).
    llm_repair: bool = True
    # The model pool (onvizit_inference.model.pool). The defaults here are the cloud profile's and
    # change nothing: background calls retry like every other call, no reserve, no bound on the wait,
    # no breaker, no usage rows. The on-prem profile takes the contract defaults in load_settings
    # (2 retries and a timeout retry, 16, 1500/30000 ms, 5 failures/15 s, on).
    # Retries of a background call (report writing); None = llm_retries.
    llm_retries_background: int | None = None
    # A background call is tried once more after a timeout. An interactive call never is.
    llm_timeout_retry_background: bool = False
    # Slots background work may not take (0..64, kept below llm_max_parallel).
    llm_background_reserve: int = 0
    # Longest wait for a slot per priority class in ms; 0 = no bound.
    llm_queue_timeout_ms_interactive: int = 0
    llm_queue_timeout_ms_background: int = 0
    # Consecutive transport, 5xx or timeout failures that open an endpoint's breaker (0 = off), and
    # how long it stays open.
    llm_breaker_failures: int = 0
    llm_breaker_open_s: int = 15
    # Sim review r31 F6: 4xx answers of the model endpoint per lane; this many within the window puts the
    # lane in the warning state (``onvizitctl health``, the panel) with one ERROR line per window.
    llm_client_error_alert_after: int = 5
    llm_client_error_window_s: int = 300
    # Sim review r31 F2: output token budgets (``model.max_output.extraction`` / ``.summary``). A reply's
    # extraction answer is a handful of facts (median 15 tokens on the pod's model); a runaway answer of
    # 1,100–1,500 tokens took 20–70 s and caused every extraction timeout of the round.
    llm_max_tokens_extraction: int = 256
    llm_max_tokens_summary: int = 1500
    # Sim review r31 F3: whether the doctor's note asks the model (``model.note.model_text``): ``on``,
    # ``off`` (the signed template text, no model wait) or ``auto`` (the model while it keeps sentences:
    # after NOTE_AUTO_SEEN notes on this process with under half of their model sentences kept, the next
    # NOTE_AUTO_PAUSE notes are template only, then the model is tried again).
    note_model_text: str = "on"
    # One usage row per model call to services/api (job, outcome, times, tokens; never text).
    llm_usage_rows: bool = False
    # ICD suggestion lane (lanes/icd.py). Defaults of the live settings icd.* that the caller sends
    # with each request; the table directory holds MANIFEST.json and the tables (knowledge/codes).
    icd_tables_dir: str = ""
    # On-prem with no table directory named: where the version activated in the admin panel is kept
    # after it was fetched from services/api (a fresh temporary directory when empty).
    icd_cache_dir: str = ""
    icd_enabled: bool = False
    icd_seats: int = 3
    icd_quorum: int = 2
    icd_max_suggestions: int = 3
    # Test tables (manifest "synthetic": true) may be used: tests, evals and development only.
    icd_allow_synthetic: bool = False
    # The ranker lane. Off by default in the on-prem profile.
    ranker_enabled: bool = True
    registry_ttl_s: float = 15.0
    # ElevenLabs
    elevenlabs_api_key: str = ""
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    elevenlabs_ws_url: str = "wss://api.elevenlabs.io/v1/speech-to-text/realtime"
    tts_model_id: str = "eleven_v4"
    tts_voice_id: str = "NNn9dv8zq2kUo7d3JSGG"  # Derya, native Turkish (owner pick 2026-12-11)
    tts_output_format: str = "mp3_44100_128"
    # Owner decision 110 (voice/quality.py): the quality a clip's master is asked for (standard, high or
    # studio; the admin panel's ``media.voice.quality`` overrides it per regeneration) and the provider
    # output format of each quality. The playback copy stays ``tts_output_format``.
    tts_quality: str = "studio"
    tts_quality_formats: str = "standard=mp3_44100_128,high=mp3_44100_192,studio=pcm_44100"
    # Ask the provider for each clip's letter timing (``/with-timestamps``, voice/alignment.py) and keep it
    # next to the clip for the booth's read-along. Same audio, same price.
    tts_timestamps: bool = True
    tts_seed: int = 20260101
    # Voice settings pinned on every synthesis (clipbuild and on-demand alike), so every line has the
    # same calm, even delivery instead of the voice's stored defaults. High stability = little
    # prosody/pitch/energy drift between separate requests; style 0 = no exaggeration; speed 1.0 (the
    # booth speeds playback up client-side). They are part of the clip fingerprint: changing any of
    # them makes the rendered clips stale (re-render with clipbuild).
    tts_stability: float = 0.5
    tts_similarity_boost: float = 0.75
    tts_style: float = 0.0
    tts_speaker_boost: bool = True
    tts_speed: float = 1.0
    stt_model_id: str = "scribe_v2_realtime"
    stt_language: str = "tr"
    # Speech adapters (voice/adapters). ``elevenlabs`` is the cloud deployment's provider and the
    # default; the on-prem pod sets ``http`` (an endpoint on the pod) or ``fake`` (in process, calls
    # nothing: the state before the endpoints are handed over). Runtime-settings names in brackets.
    stt_adapter: str = "elevenlabs"  # [stt.adapter]
    stt_url: str = ""  # [stt.url] full endpoint address; empty = not set
    stt_mode: str = "buffered"  # [stt.mode] buffered | streaming
    stt_wire: str = "contract"  # [stt.wire] contract | multipart | raw (voice/adapters/http_stt.py)
    stt_timeout_ms: int = 8000  # [stt.timeout_ms]
    stt_silence_commit_ms: int = 700  # [stt.silence_commit_ms]
    hearing_interim_ms: int = 0  # [hearing.interim_ms] 0 = no interim transcripts (voice/stt.py)
    stt_api_key: str = ""  # [stt.api_key] only when the endpoint needs one
    tts_adapter: str = "elevenlabs"  # [tts.adapter]
    tts_url: str = ""  # [tts.url] full endpoint address; empty = not set
    tts_wire: str = "contract"  # [tts.wire] contract | audio_speech | template (voice/adapters/http_tts.py)
    tts_strict_fields: bool = True  # [tts.strict_fields] audio_speech sends only the fields that were set
    tts_secondary_url: str = ""  # [tts.secondary_url] tried when ``tts.url`` fails; empty = none
    tts_voice: str = "default"  # [tts.voice] sent as ``voice``
    #: Owner decision 183: Viva's own female voice of the on-prem text-to-speech
    #: (``voices.viva.on_prem_voice``), for her live lines on the pod (the summary read-back, a host line with
    #: no clip). Empty: none, and her live lines are Vela's there.
    tts_voice_viva: str = ""
    #: Owner decision 202: Vida's own male voice of the on-prem text-to-speech
    #: (``voices.vida.on_prem_voice``), for his live told confirmations on the pod. Empty: the
    #: service's default male voice (voice/vida.py).
    tts_voice_vida: str = ""
    tts_format: str = "mp3"  # [tts.format] mp3 | wav
    tts_timeout_ms: int = 4000  # [tts.timeout_ms]
    tts_live_deadline_ms: int = 2500  # [tts.live_deadline_ms]
    tts_api_key: str = ""  # [tts.api_key] only when the endpoint needs one
    # Video for the question catalogue (media.py). On the pod: the endpoint of ``mascot.generator_url``
    # (mascot/http_generator.py). The cloud video provider (mascot/higgsfield.py) is on while its key
    # (``higgsfield.api_key`` in the admin panel, or this start value) and ``media.video.cloud_model``
    # are set.
    mascot_generator_url: str = ""  # [mascot.generator_url]
    mascot_generator_key: str = ""  # [mascot.generator_key] only when the endpoint needs one
    higgsfield_base_url: str = "https://api.higgsfield.ai"
    higgsfield_api_key: str = ""  # "<key id>:<key secret>"
    media_video_cloud_model: str = ""  # [media.video.cloud_model]
    # Where the pod keeps the character's plates and the videos rendered here, with their index.
    media_video_root: str = "/var/lib/onvizit/mascot"
    # The booth's line-video folder (``<media>/mascot/lines``, served by the gateway); when set, a
    # regenerated voice marks its now unmatched lip-sync video stale there (owner decision 110).
    media_booth_lines_dir: str = ""
    mascot_character_rev: str = "m1"
    # Live speech of a visit that never closed is removed after this long (voice/live.py).
    live_speech_ttl_s: float = 7200.0
    # Patient languages the booth offers (ONVIZIT_BOOTH_LANGUAGES); /tts and STT accept these.
    booth_languages: tuple[str, ...] = ("tr",)
    # Research voice anonymiser (ElevenLabs Speech-to-Speech). Empty voice id = the TTS voice.
    research_voice_id: str = ""
    voice_anonymise_model_id: str = "eleven_multilingual_sts_v2"
    voice_anonymise_output_format: str = "mp3_44100_128"
    voice_anonymise_max_bytes: int = 10 * 1024 * 1024
    voice_anonymise_timeout_s: float = 120.0
    # Clip store
    clip_store: str = "fs"  # fs | s3
    clip_fs_root: str = "/var/lib/onvizit/clips"
    clip_bucket: str = ""
    clip_prefix: str = "clips/"
    s3_endpoint_url: str = ""
    s3_region: str = "eu-central-1"
    clip_url_prefix: str = "/api/v1/clips/"
    # The clip manifest the pod's shipped clips (release or media pack) were checked against: who speaks each
    # (owner decision 103). Empty: not on a pod, or not told.
    clips_manifest: str = ""
    # Clips rendered on demand (session text) are deleted after this many days; static clips never.
    session_clip_retention_days: int = 30
    clip_purge_interval_s: float = 3600.0
    # ONVIZIT_JOB_STATE_DIR: where each clip purge leaves its last run (var/run/jobs/session_clips.json,
    # onvizit_obs.jobruns) for the ``retention.session_clips`` check of `onvizitctl health`. Empty: none.
    job_state_dir: str = ""
    # Lambda Cloud GPU lifecycle
    lambda_api_key: str = ""
    lambda_base_url: str = "https://cloud.lambdalabs.com"
    gpu_instance_types: tuple[str, ...] = (
        "gpu_1x_a10",
        "gpu_1x_a100",
        "gpu_1x_a100_sxm4",
        "gpu_1x_h100_pcie",
    )
    gpu_regions: tuple[str, ...] = ("us-east-1", "us-west-1", "us-west-2", "us-south-2", "us-west-3")
    gpu_filesystems: dict[str, str] = field(default_factory=dict)
    gpu_ssh_key_name: str = "onvizit-llm"
    gpu_filesystem_name: str = "onvizit-models"
    gpu_firewall_ruleset_name: str = "onvizit-llm-https"
    gpu_source_network: str = "0.0.0.0/0"
    gpu_schedule_hold: bool = False
    gpu_image_id: str = ""
    gpu_name_prefix: str = "onvizit-llm"
    gpu_idle_minutes: int = 20
    gpu_max_runtime_hours_per_day: float = 11.0
    gpu_load_timeout_s: int = 1500
    gpu_cold_start_typical_s: int = 510  # ETA before the first observed cold start
    gpu_schedule: str = ""  # e.g. "mon-fri 08:00-17:30"
    gpu_prewarm_lead_minutes: int = 15
    gpu_timezone: str = "Europe/Istanbul"
    gpu_state_path: str = "/var/lib/onvizit/gpu-state.json"
    gpu_tick_s: float = 10.0
    gpu_user_data_template: str = ""
    gpu_vllm_api_key: str = ""
    # ONVIZIT_GPU_CHECKPOINTS: what vLLM loads per weight format (gpu/profiles.py), e.g.
    # ``int4=<org>/<repo>@<revision>,fp8=<org>/<repo>@<revision>``. No built-in checkpoint: a weight
    # format without an entry is never launched (fail closed).
    gpu_checkpoints: dict[str, str] = field(default_factory=dict)
    # Lane limits
    rank_default_deadline_ms: int = 800
    # Background rank plan (POST /internal/rank/plan): its own generous deadline, never the ranker's.
    rank_plan_deadline_ms: int = 15000
    plan_max_additions: int = 5
    extract_max_chars: int = 4000
    # Extraction fan-out: a catalogue longer than this many items is read in parallel chunks of at
    # most this size against the same text (0 = one call, as in the cloud profile; on-prem 60).
    extract_fanout_items: int = 0
    # Chunks that have not answered by then are left out (0 = each call's own timeout only, which is
    # ``model.timeout_ms.extraction``: the api waits that long plus 3 s, so nothing is cut before it).
    # On-prem this was 7000: with a ~4 s model that serves a few calls at a time, the later chunks were
    # cut at 7 s and the visit got a "partial" answer the api never saw as one.
    extract_fanout_deadline_ms: int = 0
    # Booth latency (site run 2026-12-22: 21-25 s per call with several chunks at once, three cut at 25 s):
    # at most this many chunks of one reading are asked at once; the rest wait their turn. On a busy two-slot
    # server the parallel chunks only queue behind each other and every one of them comes late (0 = no cap).
    extract_fanout_parallel: int = 2
    # Red check and context flags: the longest either lane waits for the model before it answers
    # with an empty result. Nobody at the booth waits for these.
    sweep_deadline_ms: int = 6000
    # Provider keys re-read from OpenBao at runtime (onvizit_inference.provider_keys): a key changed in
    # the ops panel applies without a redeploy. Empty address or token file: the start-up env only.
    openbao_addr: str = ""
    openbao_token_file: str = ""
    openbao_kv_mount: str = "secret"
    secrets_ttl_s: float = 60.0
    # Ops panel sync with services/api (onvizit_inference.ops_sync): model lines, usage, GPU policy.
    ops_sync_interval_s: float = 15.0
    # Runtime settings pulled from services/api (onvizit_inference.runtime_settings); on-prem profile only.
    runtime_settings_interval_s: float = 15.0

    @property
    def user_data_template_path(self) -> Path:
        return (
            Path(self.gpu_user_data_template)
            if self.gpu_user_data_template
            else _default_user_data_template()
        )

    @property
    def research_voice(self) -> str:
        return self.research_voice_id or self.tts_voice_id

    @property
    def gpu_enabled(self) -> bool:
        return bool(self.lambda_api_key)


PATIENT_LANGUAGES = ("tr", "en", "ar", "ru")
LLM_PROVIDERS = ("openai_compatible", "openai_responses")
#: ``model.json_mode`` (llm.JSON_MODES; kept here so the settings need no import of the client).
JSON_MODES = ("json_schema", "json_object", "off")
DEPLOYMENTS = ("cloud", "onprem")
NOTE_MODEL_TEXT = ("on", "off", "auto")
SPEECH_ADAPTERS = ("elevenlabs", "http", "fake")
LLM_MAX_PARALLEL_LIMIT = 256
# ElevenLabs limits: seed is 0..4294967295; voice_settings.speed is honoured in 0.7..1.2.
TTS_SEED_MAX = 4294967295
TTS_SPEED_MIN, TTS_SPEED_MAX = 0.7, 1.2


def booth_languages(raw: str) -> tuple[str, ...]:
    """Comma-separated codes; Turkish is always offered. Unknown codes fail startup."""
    codes = [c.strip().lower() for c in raw.split(",") if c.strip()]
    unknown = sorted(set(codes) - set(PATIENT_LANGUAGES))
    if unknown:
        raise ValueError(f"ONVIZIT_BOOTH_LANGUAGES: unknown language(s) {', '.join(unknown)}")
    return tuple(c for c in PATIENT_LANGUAGES if c == "tr" or c in codes)


def load_settings() -> Settings:
    deployment = _env_choice("ONVIZIT_DEPLOYMENT", "cloud", DEPLOYMENTS)
    onprem = deployment == "onprem"
    return Settings(
        deployment=deployment,
        api_base_url=_env("ONVIZIT_API_BASE_URL", "http://api:8000"),
        internal_token=_env("ONVIZIT_INTERNAL_TOKEN"),
        internal_tokens=_env_map("ONVIZIT_INTERNAL_TOKENS"),
        llm_base_url=_env("ONVIZIT_LLM_BASE_URL"),
        llm_api_key=_env("ONVIZIT_LLM_API_KEY"),
        llm_model=_env("ONVIZIT_LLM_MODEL"),
        llm_allowed_names=_env_list("ONVIZIT_LLM_ALLOWED_NAMES"),
        llm_thinking=_env_choice("ONVIZIT_LLM_THINKING", "off", ("off", "on")),
        llm_extra_allowed_hosts=_env_list("ONVIZIT_LLM_ALLOWED_HOSTS"),
        network_allowed_hosts=_env_list("ONVIZIT_NETWORK_ALLOWED_HOSTS"),
        llm_timeout_ms=_env_int("ONVIZIT_LLM_TIMEOUT_MS", 20000),
        llm_timeout_ms_planner=int(_env_bounded("ONVIZIT_LLM_TIMEOUT_MS_PLANNER", 20000, 1000, 120000)),
        llm_timeout_ms_extraction=int(_env_bounded("ONVIZIT_LLM_TIMEOUT_MS_EXTRACTION", 25000, 1000, 120000)),
        llm_timeout_ms_summary=int(_env_bounded("ONVIZIT_LLM_TIMEOUT_MS_SUMMARY", 45000, 1000, 120000)),
        llm_json_mode=_env_choice("ONVIZIT_LLM_JSON_MODE", "json_schema", JSON_MODES),
        llm_provider=_env_choice("ONVIZIT_LLM_PROVIDER", "openai_compatible", LLM_PROVIDERS),
        llm_max_parallel=int(_env_bounded("ONVIZIT_LLM_MAX_PARALLEL", 64, 1, LLM_MAX_PARALLEL_LIMIT)),
        llm_retries=int(_env_bounded("ONVIZIT_LLM_RETRIES", 1, 0, 5)),
        llm_backoff_ms=int(_env_bounded("ONVIZIT_LLM_BACKOFF_MS", 200, 0, 5000)),
        llm_repair=_env_bool("ONVIZIT_LLM_REPAIR", True),
        llm_retries_background=(
            int(_env_bounded("ONVIZIT_LLM_RETRIES_BACKGROUND", 2, 0, 5))
            if onprem or _env("ONVIZIT_LLM_RETRIES_BACKGROUND")
            else None
        ),
        llm_timeout_retry_background=_env_bool("ONVIZIT_LLM_TIMEOUT_RETRY_BACKGROUND", onprem),
        llm_background_reserve=int(
            _env_bounded("ONVIZIT_LLM_BACKGROUND_RESERVE", 16 if onprem else 0, 0, 64)
        ),
        llm_queue_timeout_ms_interactive=int(
            _env_bounded("ONVIZIT_LLM_QUEUE_TIMEOUT_MS_INTERACTIVE", 1500 if onprem else 0, 0, 60000)
        ),
        llm_queue_timeout_ms_background=int(
            _env_bounded("ONVIZIT_LLM_QUEUE_TIMEOUT_MS_BACKGROUND", 30000 if onprem else 0, 0, 60000)
        ),
        llm_breaker_failures=int(_env_bounded("ONVIZIT_LLM_BREAKER_FAILURES", 5 if onprem else 0, 0, 50)),
        llm_breaker_open_s=int(_env_bounded("ONVIZIT_LLM_BREAKER_OPEN_S", 15, 1, 300)),
        llm_client_error_alert_after=int(_env_bounded("ONVIZIT_LLM_CLIENT_ERROR_ALERT_AFTER", 5, 1, 1000)),
        llm_client_error_window_s=int(_env_bounded("ONVIZIT_LLM_CLIENT_ERROR_WINDOW_S", 300, 10, 86400)),
        llm_max_tokens_extraction=int(_env_bounded("ONVIZIT_LLM_MAX_TOKENS_EXTRACTION", 256, 64, 4096)),
        llm_max_tokens_summary=int(_env_bounded("ONVIZIT_LLM_MAX_TOKENS_SUMMARY", 1500, 64, 4096)),
        note_model_text=_env_choice("ONVIZIT_NOTE_MODEL_TEXT", "auto" if onprem else "on", NOTE_MODEL_TEXT),
        llm_usage_rows=_env_bool("ONVIZIT_LLM_USAGE_ROWS", onprem),
        ranker_enabled=_env_bool("ONVIZIT_RANKER_ENABLED", not onprem),
        icd_tables_dir=_env("ONVIZIT_ICD_TABLES_DIR"),
        icd_cache_dir=_env("ONVIZIT_ICD_CACHE_DIR"),
        icd_enabled=_env_bool("ONVIZIT_ICD_ENABLED", False),
        icd_seats=int(_env_bounded("ONVIZIT_ICD_SEATS", 3, 3, 9)),
        icd_quorum=int(_env_bounded("ONVIZIT_ICD_QUORUM", 2, 2, 9)),
        icd_max_suggestions=int(_env_bounded("ONVIZIT_ICD_MAX_SUGGESTIONS", 3, 1, 3)),
        icd_allow_synthetic=_env_bool("ONVIZIT_ICD_ALLOW_SYNTHETIC", False),
        registry_ttl_s=_env_float("ONVIZIT_REGISTRY_TTL_S", 15.0),
        elevenlabs_api_key=_env("ELEVENLABS_API_KEY"),
        elevenlabs_base_url=_env("ELEVENLABS_BASE_URL", "https://api.elevenlabs.io"),
        elevenlabs_ws_url=_env("ELEVENLABS_STT_WS_URL", "wss://api.elevenlabs.io/v1/speech-to-text/realtime"),
        tts_model_id=_env("ONVIZIT_TTS_MODEL_ID", "eleven_v4"),
        tts_voice_id=_env("ONVIZIT_TTS_VOICE_ID", "NNn9dv8zq2kUo7d3JSGG"),
        tts_output_format=_env("ONVIZIT_TTS_OUTPUT_FORMAT", "mp3_44100_128"),
        tts_quality=_env_choice("ONVIZIT_TTS_QUALITY", "studio", ("standard", "high", "studio")),
        tts_quality_formats=_env(
            "ONVIZIT_TTS_QUALITY_FORMATS", "standard=mp3_44100_128,high=mp3_44100_192,studio=pcm_44100"
        ),
        tts_timestamps=_env_bool("ONVIZIT_TTS_TIMESTAMPS", True),
        tts_seed=_env_seed("ONVIZIT_TTS_SEED", 20260101),
        tts_stability=_env_bounded("ONVIZIT_TTS_STABILITY", 0.5, 0.0, 1.0),
        tts_similarity_boost=_env_bounded("ONVIZIT_TTS_SIMILARITY_BOOST", 0.75, 0.0, 1.0),
        tts_style=_env_bounded("ONVIZIT_TTS_STYLE", 0.0, 0.0, 1.0),
        tts_speaker_boost=_env_bool("ONVIZIT_TTS_SPEAKER_BOOST", True),
        tts_speed=_env_bounded("ONVIZIT_TTS_SPEED", 1.0, TTS_SPEED_MIN, TTS_SPEED_MAX),
        stt_model_id=_env("ONVIZIT_STT_MODEL_ID", "scribe_v2_realtime"),
        stt_language=_env("ONVIZIT_STT_LANGUAGE", "tr"),
        stt_adapter=_env_choice("ONVIZIT_STT_ADAPTER", "elevenlabs", SPEECH_ADAPTERS),
        stt_url=_env("ONVIZIT_STT_URL"),
        stt_mode=_env_choice("ONVIZIT_STT_MODE", "buffered", ("buffered", "streaming")),
        stt_wire=_env_choice("ONVIZIT_STT_WIRE", "contract", ("contract", "multipart", "raw")),
        stt_timeout_ms=int(_env_bounded("ONVIZIT_STT_TIMEOUT_MS", 8000, 500, 30000)),
        stt_silence_commit_ms=int(_env_bounded("ONVIZIT_STT_SILENCE_COMMIT_MS", 700, 300, 2000)),
        hearing_interim_ms=int(_env_bounded("ONVIZIT_HEARING_INTERIM_MS", 0, 0, 10000)),
        stt_api_key=_env("ONVIZIT_STT_API_KEY"),
        tts_adapter=_env_choice("ONVIZIT_TTS_ADAPTER", "elevenlabs", SPEECH_ADAPTERS),
        tts_url=_env("ONVIZIT_TTS_URL"),
        tts_wire=_env_choice("ONVIZIT_TTS_WIRE", "contract", ("contract", "audio_speech", "template")),
        tts_strict_fields=_env_bool("ONVIZIT_TTS_STRICT_FIELDS", True),
        tts_secondary_url=_env("ONVIZIT_TTS_SECONDARY_URL"),
        tts_voice=_env("ONVIZIT_TTS_VOICE", "default"),
        tts_voice_viva=_env("ONVIZIT_TTS_VOICE_VIVA"),
        tts_voice_vida=_env("ONVIZIT_TTS_VOICE_VIDA"),
        tts_format=_env_choice("ONVIZIT_TTS_FORMAT", "mp3", ("mp3", "wav")),
        tts_timeout_ms=int(_env_bounded("ONVIZIT_TTS_TIMEOUT_MS", 4000, 500, 30000)),
        tts_live_deadline_ms=int(_env_bounded("ONVIZIT_TTS_LIVE_DEADLINE_MS", 2500, 300, 10000)),
        tts_api_key=_env("ONVIZIT_TTS_API_KEY"),
        mascot_generator_url=_env("ONVIZIT_MASCOT_GENERATOR_URL"),
        mascot_generator_key=_env("ONVIZIT_MASCOT_GENERATOR_KEY"),
        higgsfield_api_key=_env("ONVIZIT_HIGGSFIELD_API_KEY"),
        media_video_cloud_model=_env("ONVIZIT_MEDIA_VIDEO_CLOUD_MODEL"),
        media_video_root=_env("ONVIZIT_MEDIA_VIDEO_ROOT", "/var/lib/onvizit/mascot"),
        media_booth_lines_dir=_env("ONVIZIT_MEDIA_BOOTH_LINES_DIR"),
        mascot_character_rev=_env("ONVIZIT_MASCOT_CHARACTER_REV", "m1"),
        live_speech_ttl_s=_env_bounded("ONVIZIT_LIVE_SPEECH_TTL_S", 7200.0, 60.0, 86400.0),
        booth_languages=booth_languages(_env("ONVIZIT_BOOTH_LANGUAGES", "tr")),
        research_voice_id=_env("ONVIZIT_RESEARCH_VOICE_ID"),
        voice_anonymise_model_id=_env("ONVIZIT_VOICE_ANONYMISE_MODEL_ID", "eleven_multilingual_sts_v2"),
        voice_anonymise_output_format=_env("ONVIZIT_VOICE_ANONYMISE_OUTPUT_FORMAT", "mp3_44100_128"),
        voice_anonymise_max_bytes=_env_int("ONVIZIT_VOICE_ANONYMISE_MAX_BYTES", 10 * 1024 * 1024),
        voice_anonymise_timeout_s=_env_float("ONVIZIT_VOICE_ANONYMISE_TIMEOUT_S", 120.0),
        clip_store=_env("ONVIZIT_CLIP_STORE", "fs"),
        clip_fs_root=_env("ONVIZIT_CLIP_FS_ROOT", "/var/lib/onvizit/clips"),
        clip_bucket=_env("ONVIZIT_CLIP_BUCKET"),
        clip_prefix=_env("ONVIZIT_CLIP_PREFIX", "clips/"),
        s3_endpoint_url=_env("ONVIZIT_S3_ENDPOINT_URL"),
        s3_region=_env("ONVIZIT_S3_REGION", "eu-central-1"),
        clip_url_prefix=_env("ONVIZIT_CLIP_URL_PREFIX", "/api/v1/clips/"),
        clips_manifest=_env("ONVIZIT_CLIPS_MANIFEST"),
        session_clip_retention_days=int(_env_bounded("ONVIZIT_SESSION_CLIP_RETENTION_DAYS", 30, 1, 3650)),
        clip_purge_interval_s=_env_bounded("ONVIZIT_CLIP_PURGE_INTERVAL_S", 3600.0, 60.0, 86400.0),
        job_state_dir=_env("ONVIZIT_JOB_STATE_DIR"),
        lambda_api_key=_env("LAMBDA_API_KEY"),
        lambda_base_url=_env("LAMBDA_BASE_URL", "https://cloud.lambdalabs.com"),
        gpu_instance_types=_env_list(
            "ONVIZIT_GPU_INSTANCE_TYPES", "gpu_1x_a10,gpu_1x_a100,gpu_1x_a100_sxm4,gpu_1x_h100_pcie"
        ),
        gpu_regions=_env_list("ONVIZIT_GPU_REGIONS", "us-east-1,us-west-1,us-west-2,us-south-2,us-west-3"),
        gpu_filesystems=_env_map("ONVIZIT_GPU_FILESYSTEMS"),
        gpu_ssh_key_name=_env("ONVIZIT_GPU_SSH_KEY_NAME", "onvizit-llm"),
        gpu_filesystem_name=_env("ONVIZIT_GPU_FILESYSTEM_NAME", "onvizit-models"),
        gpu_firewall_ruleset_name=_env("ONVIZIT_GPU_FIREWALL_RULESET_NAME", "onvizit-llm-https"),
        gpu_source_network=_env("ONVIZIT_GPU_SOURCE_NETWORK", "0.0.0.0/0"),
        gpu_schedule_hold=_env("ONVIZIT_GPU_SCHEDULE_HOLD").lower() in {"1", "true", "yes"},
        gpu_image_id=_env("ONVIZIT_GPU_IMAGE_ID"),
        gpu_name_prefix=_env("ONVIZIT_GPU_NAME_PREFIX", "onvizit-llm"),
        gpu_idle_minutes=_env_int("ONVIZIT_GPU_IDLE_MINUTES", 20),
        gpu_max_runtime_hours_per_day=_env_float("ONVIZIT_GPU_MAX_RUNTIME_HOURS_PER_DAY", 11.0),
        gpu_load_timeout_s=_env_int("ONVIZIT_GPU_LOAD_TIMEOUT_S", 1500),
        gpu_cold_start_typical_s=_env_int("ONVIZIT_GPU_COLD_START_TYPICAL_S", 510),
        gpu_schedule=_env("ONVIZIT_GPU_SCHEDULE"),
        gpu_prewarm_lead_minutes=_env_int("ONVIZIT_GPU_PREWARM_LEAD_MINUTES", 15),
        gpu_timezone=_env("ONVIZIT_GPU_TIMEZONE", "Europe/Istanbul"),
        gpu_state_path=_env("ONVIZIT_GPU_STATE_PATH", "/var/lib/onvizit/gpu-state.json"),
        gpu_tick_s=_env_float("ONVIZIT_GPU_TICK_S", 10.0),
        gpu_user_data_template=_env("ONVIZIT_GPU_USER_DATA_TEMPLATE"),
        gpu_vllm_api_key=_env("ONVIZIT_GPU_VLLM_API_KEY"),
        gpu_checkpoints=_env_map("ONVIZIT_GPU_CHECKPOINTS"),
        rank_default_deadline_ms=_env_int("ONVIZIT_RANK_DEADLINE_MS", 800),
        rank_plan_deadline_ms=_env_int("ONVIZIT_RANK_PLAN_DEADLINE_MS", 15000),
        plan_max_additions=_env_int("ONVIZIT_PLAN_MAX_ADDITIONS", 5),
        extract_max_chars=_env_int("ONVIZIT_EXTRACT_MAX_CHARS", 4000),
        extract_fanout_items=int(_env_bounded("ONVIZIT_EXTRACT_FANOUT_ITEMS", 60 if onprem else 0, 0, 500)),
        extract_fanout_deadline_ms=int(_env_bounded("ONVIZIT_EXTRACT_FANOUT_DEADLINE_MS", 0, 0, 120000)),
        extract_fanout_parallel=int(_env_bounded("ONVIZIT_EXTRACT_FANOUT_PARALLEL", 2, 0, 64)),
        sweep_deadline_ms=int(_env_bounded("ONVIZIT_SWEEP_DEADLINE_MS", 6000, 100, 60000)),
        openbao_addr=_env("ONVIZIT_OPENBAO_ADDR"),
        openbao_token_file=_env("ONVIZIT_OPENBAO_TOKEN_FILE"),
        openbao_kv_mount=_env("ONVIZIT_OPENBAO_KV_MOUNT", "secret"),
        secrets_ttl_s=_env_float("ONVIZIT_SECRETS_TTL_S", 60.0),
        ops_sync_interval_s=_env_float("ONVIZIT_OPS_SYNC_INTERVAL_S", 15.0),
        runtime_settings_interval_s=_env_float("ONVIZIT_RUNTIME_SETTINGS_INTERVAL_S", 15.0),
    )
