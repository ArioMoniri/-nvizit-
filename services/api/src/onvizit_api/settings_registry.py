"""The runtime settings registry: every value that can change after the move, as one typed key.

A key has a type, bounds (a JSON-schema fragment, the same one as in
``docs/contracts/schemas/runtime-settings.schema.json``), a default, the admin page it is edited on, when a
change takes effect and the process that applies it. The contract document (section 8), that schema and
this module list the same keys; ``tests/test_settings_registry.py`` fails when they differ. Values live in
``runtime_settings`` (:mod:`onvizit_api.settings_store`); a key with no row has its default.

Secrets are not settings (:data:`SECRET_NAMES`): they are write-only and never pass through here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from onvizit_obs import onnet
from onvizit_protocols import voices

API, INFERENCE, GATEWAY, BOOTH = "api", "inference", "gateway", "booth"
#: The scheduled database backup of the installer tool (``onvizitctl``); it reads its keys at each round.
BACKUP = "backup"
#: The process that reads a key and acts on it.
PROCESSES = (API, INFERENCE, GATEWAY, BOOTH, BACKUP)
LIVE = "live"
GATEWAY_RESTART = "gateway restart"
API_RESTART = "api restart, automatic rollback"
TAKES_EFFECT = (LIVE, GATEWAY_RESTART, API_RESTART)

#: Write-only values kept outside the settings table (contract section 9).
SECRET_NAMES = (
    "database.password",
    "model.api_key",
    "stt.api_key",
    "tts.api_key",
    "appointments.api_key",
    "previsit_query.token",
    "mascot.generator_key",
    "elevenlabs.api_key",
    "higgsfield.api_key",
)
#: The only placeholder a spoken line may carry.
COLLEAGUE_PLACEHOLDER = "{colleague_name}"
_PLACEHOLDER = re.compile(r"[{}]")


class SettingRefused(Exception):
    """``code`` is ``unknown_key``, ``out_of_bounds`` or ``model_not_allowed`` (a ``model.name`` that is not
    on ``model.allowed_names``); ``key`` names the setting, never its value. ``message_tr``, when not empty,
    says why in words the panel shows (a voice of the other sex)."""

    def __init__(self, code: str, key: str, *, message_tr: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.key = key
        self.message_tr = message_tr


@dataclass(frozen=True)
class Spec:
    key: str
    type: str
    bounds: str
    page: str
    takes_effect: str
    applied_by: str
    schema: dict[str, Any]

    @property
    def default(self) -> Any:
        return _copy(self.schema["default"])

    def public(self) -> dict[str, Any]:
        """What the admin panel builds a field from."""
        return {
            "key": self.key,
            "type": self.type,
            "bounds": self.bounds,
            "default": self.default,
            "page": self.page,
            "takes_effect": self.takes_effect,
            "applied_by": self.applied_by,
        }


def _copy(value: Any) -> Any:
    if isinstance(value, list):
        return [_copy(v) for v in value]
    if isinstance(value, dict):
        return {k: _copy(v) for k, v in value.items()}
    return value


def _spec(
    key: str, type_: str, bounds: str, page: str, takes_effect: str, applied_by: str, schema: dict[str, Any]
) -> Spec:
    return Spec(key, type_, bounds, page, takes_effect, applied_by, schema)


#: The host's introduction as the owner approved it (decision 45). The third line waits for the name.
_INTRO_LINES = (
    "Merhaba, hoş geldiniz! Ben Viva.",
    "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; "
    "doktorunuz her şeyi baştan sormak zorunda kalmasın.",
    "Bu da ekip arkadaşım {colleague_name}. Arada onun da aklına bir soru gelirse araya girer, "
    "şaşırmayın. Hazırsanız başlayalım mı?",
)

#: The host's and the colleague's signed default lines in en, ar and ru (owner decision 144: AI translations,
#: to be reviewed by a native speaker). Keyed by the signed Turkish line: a line an administrator rewrote has
#: no translation, so an en/ar/ru session skips it (an intro line) or says the signed default's translation
#: (the colleague's two lines, which the turn needs), never the Turkish. Vida, the colleague, is a man (owner
#: decision 164): intro line 3 (en/ar/ru) and the hand-over line (ar/ru) use masculine forms (decision 171).
HOST_LINE_TRANSLATIONS: dict[str, dict[str, str]] = {
    _INTRO_LINES[0]: {
        "en": "Hello, welcome! I'm Viva.",
        "ar": "مرحبًا، أهلًا وسهلًا بكم! أنا فيفا.",
        "ru": "Здравствуйте, добро пожаловать! Я Вива.",
    },
    _INTRO_LINES[1]: {
        "en": "Until your doctor calls you, let's have a little chat together. You tell me and I take notes,"
        " so your doctor does not have to ask everything again from the start.",
        "ar": "إلى أن يناديكم طبيبكم، لنتحدث قليلًا معًا."
        " تحدثوا أنتم وأنا أدوّن الملاحظات، حتى لا يضطر طبيبكم إلى أن يسأل عن كل شيء من البداية.",
        "ru": "Пока Ваш врач Вас не вызвал, давайте немного побеседуем."
        " Вы рассказываете, а я записываю, чтобы врачу не пришлось расспрашивать обо всём заново.",
    },
    _INTRO_LINES[2]: {
        "en": "And this is my teammate {colleague_name}. If a question comes to his mind along the way,"
        " he will step in, so don't be surprised. Shall we begin if you are ready?",
        "ar": "وهذا زميلي في الفريق {colleague_name}."
        " إذا خطر له سؤال في أثناء ذلك فسيتدخل، فلا تتفاجؤوا. هل نبدأ إن كنتم مستعدين؟",
        "ru": "А это мой коллега {colleague_name}."
        " Если у него по ходу возникнет вопрос, он вмешается, не удивляйтесь. Если Вы готовы, начнём?",
    },
    "Meslektaşımın size bir sorusu var.": {
        "en": "My colleague has a question for you.",
        "ar": "لدى زميلي سؤال لكم.",
        "ru": "У моего коллеги есть к Вам вопрос.",
    },
    "Teşekkürler, not aldım. Devam edelim.": {
        "en": "Thank you, I have noted that. Let's continue.",
        "ar": "شكرًا، دوّنت ذلك. لنتابع.",
        "ru": "Спасибо, я записала. Продолжим.",
    },
}
_HANDOVER_TR = "Meslektaşımın size bir sorusu var."
_RETURN_TR = "Teşekkürler, not aldım. Devam edelim."

#: Patterns of the speech endpoints' shape settings (the speech service checks the same ones).
_FIELD = "^[A-Za-z_][A-Za-z0-9_.-]{0,63}$"
_HEADER = "^[A-Za-z0-9-]{1,64}$"
_MIME = "^(|[a-z]+/[A-Za-z0-9.+-]+)$"
_PATH = "^(|[A-Za-z0-9_]+(\\[\\])?(\\.[A-Za-z0-9_]+(\\[\\])?)*)$"
_FOLDER = "^(|/[^\\r\\n\\x00]*)$"
#: A folder on this server: absolute, one line; never a URL (``smb://``, ``//host/share``), never a user name
#: or password (``@``), never a step up (``..``).
_SERVER_FOLDER = "^(|/(?!/)(?!.*(?:://|@))(?!(?:.*/)?\\.\\.(?:/|$))[^\\r\\n\\x00\\\\]*)$"
_TEMPLATE: dict[str, Any] = {
    "type": "object",
    "additionalProperties": {"type": ["string", "number", "boolean"], "maxLength": 256},
    "maxProperties": 16,
}
TEXT_MARK = "{text}"
#: A model or format name sent to an endpoint as it is: one line, no spaces, no braces.
_NAME = "^[^\\s{}<>]*$"
_LANGUAGE = "^(|[a-z]{2,3}(-[A-Za-z0-9]{2,8})?)$"
_SPEED_MIN = 0.25
#: The model jobs ``model.thinking_lanes`` and ``model.max_output`` may name (services/inference
#: ``model.guard.GUARD_JOBS``; the closed set of usage-row purposes without ``probe`` and ``other``).
MODEL_JOBS = frozenset(
    {
        "ranker",
        "rank_plan",
        "planner",
        "extraction",
        "interpret",
        "list_name",
        "context_flags",
        "context_questions",
        "red_check",
        "followup",
        "side_reply",
        "translate",
        "why",
        "summary",
        "note",
        "story",
        "judge",
        "icd",
        "icd_verify",
    }
)
#: Fields of a model request an extra body may not set (the client writes them; the model name above all).
MODEL_RESERVED_FIELDS = frozenset({"model", "messages", "instructions", "input", "stream", "prompt"})
MODEL_EXTRA_MAX_BYTES = 4096
#: Keys whose values an audit row or a printed value never shows (``model.extra_body``).
_SECRET_FIELD = re.compile(r"key|token|secret|passw|auth|credential", re.IGNORECASE)
_CODE = "^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$"
#: An object keyed by booth language (``stt.languages``, ``tts.languages``, ``tts.voices``).
_BY_LANGUAGE: dict[str, Any] = {
    "type": "object",
    "propertyNames": {"enum": ["tr", "en", "ar", "ru"]},
    "maxProperties": 4,
    "default": {},
}

# RB-67: the rest of each endpoint's request (model, language, speed, answer format, the model's key header)
# and the booth's timers and switches that lived only in code or the environment. Blank defaults: nothing new
# is sent and nothing on the booth changes until the administrator sets it.
_RB67 = (
    _spec(
        "stt.model",
        "string",
        "≤ 128 chars, no spaces; sent as `model`; empty = not sent",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": _NAME, "default": ""},
    ),
    _spec(
        "stt.language",
        "string",
        "language code (`tr-TR`, `en-GB`), sent for visits in its own language only; "
        "empty = the visit's language",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 12, "pattern": _LANGUAGE, "default": ""},
    ),
    _spec(
        "stt.response_format",
        "string",
        "≤ 32 chars, no spaces; sent as `response_format`; empty = not sent",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 32, "pattern": _NAME, "default": ""},
    ),
    _spec(
        "tts.model",
        "string",
        "≤ 128 chars, no spaces; sent as `model`; empty = not sent",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": _NAME, "default": ""},
    ),
    _spec(
        "tts.speed",
        "number",
        "0 = not sent, else 0.25–4.0; sent as `speed`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "number", "minimum": 0, "maximum": 4, "default": 0},
    ),
    _spec(
        "tts.language",
        "string",
        "language code (`tr-TR`, `en-GB`), sent for visits in its own language only; "
        "empty = the visit's language",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 12, "pattern": _LANGUAGE, "default": ""},
    ),
    # The code and the voice per booth language: every visit is heard and spoken in its own language.
    _spec(
        "stt.languages",
        "object",
        "booth language (`tr`, `en`, `ar`, `ru`) → language code sent (`en-GB`); a language not listed sends "
        "its own code (or `stt.language` when that is of its language)",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        _BY_LANGUAGE | {"additionalProperties": {"type": "string", "pattern": _CODE}},
    ),
    _spec(
        "tts.languages",
        "object",
        "booth language (`tr`, `en`, `ar`, `ru`) → language code sent (`en-GB`); a language not listed sends "
        "its own code (or `tts.language` when that is of its language)",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        _BY_LANGUAGE | {"additionalProperties": {"type": "string", "pattern": _CODE}},
    ),
    _spec(
        "tts.voices",
        "object",
        "booth language (`tr`, `en`, `ar`, `ru`) → voice (1–64 chars, no spaces); a language not listed is "
        "spoken with `tts.voice` and the speech probe notes it",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        _BY_LANGUAGE | {"additionalProperties": {"type": "string", "pattern": "^[^\\s{}<>]{1,64}$"}},
    ),
    _spec(
        "model.auth_header",
        "string",
        "HTTP header name, 1–64 chars; carries `model.api_key`",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "string", "minLength": 1, "maxLength": 64, "pattern": _HEADER, "default": "Authorization"},
    ),
    # "What we heard": the stage shows the transcript for the patient to correct or send. Its words are
    # signed and it is on at install (owner decision 127, docs/review/rb67-strings.md).
    _spec(
        "voice.confirm_heard",
        "boolean",
        "true or false",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    # The safety net of a spoken answer (patient-web stage/turn.ts): no sound (a monitor's beep, an alarm)
    # holds an answer open longer than this.
    _spec(
        "voice.answer_max_s",
        "integer",
        "5–120 seconds; a spoken answer ends after this long whatever is heard (the open story four times)",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "integer", "minimum": 5, "maximum": 120, "default": 20},
    ),
    # #429, owner decision 208: with "what we heard" off, a spoken option is shown pressed this long before
    # it is sent, so an older patient has time to see it and tap another.
    _spec(
        "voice.heard_pick_ms",
        "integer",
        "500–5000 ms",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "integer", "minimum": 500, "maximum": 5000, "default": 1500},
    ),
    # #443, owner decision 210: while Viva speaks, the patient's voice (the booth's voice activity) stops
    # her once the microphone's level (0..1) clears this bar; the browser's echo cancelling takes her own
    # voice out.
    _spec(
        "voice.barge_level",
        "number",
        "0.03–0.6 (microphone level, 0..1)",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "number", "minimum": 0.03, "maximum": 0.6, "default": 0.12},
    ),
    # Owner feature (v1.0.1, 2026-12-26): when the patient sneezes, Viva says «Çok yaşayın!» over the open
    # question (services/inference voice/sneeze.py; only when the speech service heard no words in it).
    # On at install.
    _spec(
        "voice.bless_sneeze",
        "boolean",
        "true or false; Viva says «Çok yaşayın!» when the patient sneezes (owner feature, v1.0.1)",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "booth.idle_s",
        "integer",
        "30–1800, above `booth.idle_warn_s`",
        "Settings › Limits",
        "live",
        BOOTH,
        {"type": "integer", "minimum": 30, "maximum": 1800, "default": 120},
    ),
    _spec(
        "booth.idle_warn_s",
        "integer",
        "10–120, below `booth.idle_s`",
        "Settings › Limits",
        "live",
        BOOTH,
        {"type": "integer", "minimum": 10, "maximum": 120, "default": 30},
    ),
    _spec(
        "booth.done_reset_s",
        "integer",
        "10–600",
        "Settings › Limits",
        "live",
        BOOTH,
        {"type": "integer", "minimum": 10, "maximum": 600, "default": 45},
    ),
    # Fewer confirmation taps at the read-back (signed 2026-12-12); the pod has run without it so far.
    _spec(
        "readback.lean_confirm",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        BOOTH,
        {"type": "boolean", "default": False},
    ),
    _spec(
        "options.icons",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
)

_SPECS = (
    _spec(
        "access.public_host",
        "string",
        "IPv4 address or host name, ≤ 253 chars; empty = address detected at install",
        "Access",
        "gateway restart",
        GATEWAY,
        {"type": "string", "maxLength": 253, "default": ""},
    ),
    _spec(
        "access.scheme",
        "enum",
        "one of `https`, `http`",
        "Access",
        "gateway restart",
        GATEWAY,
        {"enum": ["https", "http"], "default": "https"},
    ),
    _spec(
        "access.booth_port",
        "integer",
        "1024–65535, differs from `access.admin_port`",
        "Access",
        "gateway restart",
        GATEWAY,
        {"type": "integer", "minimum": 1024, "maximum": 65535, "default": 8443},
    ),
    _spec(
        "access.admin_port",
        "integer",
        "1024–65535, differs from `access.booth_port`",
        "Access",
        "gateway restart",
        GATEWAY,
        {"type": "integer", "minimum": 1024, "maximum": 65535, "default": 8444},
    ),
    _spec(
        "database.host",
        "string",
        "host name or address, 1–253 chars",
        "Database",
        "api restart, automatic rollback",
        API,
        {"type": "string", "minLength": 1, "maxLength": 253, "default": "127.0.0.1"},
    ),
    _spec(
        "database.port",
        "integer",
        "1–65535",
        "Database",
        "api restart, automatic rollback",
        API,
        {"type": "integer", "minimum": 1, "maximum": 65535, "default": 5432},
    ),
    _spec(
        "database.name",
        "string",
        "PostgreSQL identifier, ≤ 63 chars",
        "Database",
        "api restart, automatic rollback",
        API,
        {"type": "string", "pattern": "^[A-Za-z_][A-Za-z0-9_]{0,62}$", "default": "onvizit"},
    ),
    _spec(
        "database.user",
        "string",
        "PostgreSQL identifier, ≤ 63 chars",
        "Database",
        "api restart, automatic rollback",
        API,
        {"type": "string", "pattern": "^[A-Za-z_][A-Za-z0-9_]{0,62}$", "default": "onvizit"},
    ),
    _spec(
        "model.base_url",
        "string",
        "`http(s)` URL without path, loopback or private address; ≤ 2048 chars",
        "Settings › Model",
        "live",
        INFERENCE,
        {
            "type": "string",
            "maxLength": 2048,
            "pattern": "^(|https?://[^\\s/]+(/\\S*)?)$",
            "default": "http://127.0.0.1:8790",
        },
    ),
    _spec(
        "model.tls_pin_sha256",
        "string",
        "empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "string", "pattern": "^(|[0-9a-f]{64})$", "default": ""},
    ),
    _spec(
        "model.api_style",
        "enum",
        "one of `responses`, `chat_completions`",
        "Settings › Model",
        "live",
        INFERENCE,
        {"enum": ["responses", "chat_completions"], "default": "responses"},
    ),
    _spec(
        "model.name",
        "string",
        "≤ 128 chars, no spaces, sent as `model`; one of `model.allowed_names` when that is set; empty = no "
        "model call",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": _NAME, "default": ""},
    ),
    # Site P0 2026-12-23: the hospital's model thinks before it answers. services/inference model/guard.py
    # applies these five; an allow list is optional (empty: any configured name).
    _spec(
        "model.allowed_names",
        "list",
        "≤ 16 names, each 1–128 chars, no spaces; empty = no limit on `model.name`",
        "Settings › Model",
        "live",
        INFERENCE,
        {
            "type": "array",
            "items": {"type": "string", "minLength": 1, "maxLength": 128, "pattern": _NAME},
            "maxItems": 16,
            "default": [],
        },
    ),
    _spec(
        "model.thinking",
        "enum",
        "one of `off`, `on`; sent as `chat_template_kwargs.enable_thinking`",
        "Settings › Model",
        "live",
        INFERENCE,
        {"enum": ["off", "on"], "default": "off"},
    ),
    _spec(
        "model.thinking_lanes",
        "object",
        "lane name → `off` or `on`, ahead of `model.thinking`",
        "Settings › Model",
        "live",
        INFERENCE,
        {
            "type": "object",
            "additionalProperties": {"enum": ["off", "on"]},
            "maxProperties": 32,
            "default": {},
        },
    ),
    _spec(
        "model.extra_body",
        "object",
        "JSON object ≤ 4096 bytes merged into every model request; not `model`, `messages`, `instructions`, "
        "`input`, `stream`, `prompt`",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "object", "maxProperties": 32, "default": {}},
    ),
    _spec(
        "model.max_output",
        "object",
        "lane name → 8–16384, the `max_tokens` its calls are sent with (a lane not named keeps its own)",
        "Settings › Model",
        "live",
        INFERENCE,
        {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 8, "maximum": 16384},
            "maxProperties": 32,
            # Empty: each lane keeps its own per-request sizing; a lane named here is sent with its value.
            "default": {},
        },
    ),
    _spec(
        "model.interactive_budget_ms",
        "integer",
        "1000–30000; the longest a patient waits for a model call between answers",
        "Settings › Model",
        "live",
        API,
        {"type": "integer", "minimum": 1000, "maximum": 30000, "default": 3500},
    ),
    _spec(
        "model.summary_budget_ms",
        "integer",
        "1000–60000; the longest the end of the confirmations waits for the model's note and story "
        "(owner decision 207)",
        "Settings › Model",
        "live",
        API,
        {"type": "integer", "minimum": 1000, "maximum": 60000, "default": 6000},
    ),
    _spec(
        "model.max_parallel",
        "integer",
        "1–256",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1, "maximum": 256, "default": 64},
    ),
    _spec(
        "model.background_reserve",
        "integer",
        "0–64, below `model.max_parallel`",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 0, "maximum": 64, "default": 16},
    ),
    _spec(
        "model.timeout_ms.interactive",
        "integer",
        "500–60000",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 500, "maximum": 60000, "default": 8000},
    ),
    _spec(
        "model.timeout_ms.background",
        "integer",
        "1000–120000",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1000, "maximum": 120000, "default": 20000},
    ),
    _spec(
        "model.timeout_ms.planner",
        "integer",
        "1000–120000",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1000, "maximum": 120000, "default": 20000},
    ),
    _spec(
        "model.timeout_ms.extraction",
        "integer",
        "1000–120000",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1000, "maximum": 120000, "default": 25000},
    ),
    _spec(
        "model.timeout_ms.summary",
        "integer",
        "1000–120000",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1000, "maximum": 120000, "default": 45000},
    ),
    _spec(
        "model.json_mode",
        "enum",
        "one of `json_schema`, `json_object`, `off`",
        "Settings › Model",
        "live",
        INFERENCE,
        {"enum": ["json_schema", "json_object", "off"], "default": "json_schema"},
    ),
    # Sim review r31 F2: output token budgets of the extraction lane (a reply: this many; the opening story:
    # four times it, at most 1500) and of the note and story.
    _spec(
        "model.max_output.extraction",
        "integer",
        "64–4096",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 64, "maximum": 4096, "default": 256},
    ),
    _spec(
        "model.max_output.summary",
        "integer",
        "64–4096",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 64, "maximum": 4096, "default": 1500},
    ),
    # Sim review r31 F3: whether the doctor's note asks the model; ``auto`` stops asking after three notes
    # in a row kept under half of their model sentences (the next 20 notes are template only).
    _spec(
        "model.note.model_text",
        "enum",
        "one of `on`, `off`, `auto`",
        "Settings › Model",
        "live",
        INFERENCE,
        {"enum": ["on", "off", "auto"], "default": "auto"},
    ),
    # Owner decision 159: how a story turn is read on the pod. ``wait`` (the default): the booth waits for the
    # model's reading before it goes on (at most the extraction deadline), so a red flag only the model reads
    # in the story is asked first. ``background``: a turn the rules see no red flag in is read while the booth
    # goes on (booth latency); a turn they see one in still waits, ``ONVIZIT_NARRATIVE_WAIT_S`` at most.
    _spec(
        "model.story_reading",
        "enum",
        "one of `wait`, `background`",
        "Settings › Model",
        "live",
        API,
        {"enum": ["wait", "background"], "default": "wait"},
    ),
    _spec(
        "model.retries.interactive",
        "integer",
        "0–3",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 0, "maximum": 3, "default": 1},
    ),
    _spec(
        "model.retries.background",
        "integer",
        "0–3",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 0, "maximum": 3, "default": 2},
    ),
    _spec(
        "model.queue_timeout_ms.interactive",
        "integer",
        "100–60000",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 100, "maximum": 60000, "default": 1500},
    ),
    _spec(
        "model.queue_timeout_ms.background",
        "integer",
        "100–60000",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 100, "maximum": 60000, "default": 30000},
    ),
    _spec(
        "model.breaker.failures",
        "integer",
        "1–50",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1, "maximum": 50, "default": 5},
    ),
    _spec(
        "model.breaker.open_s",
        "integer",
        "1–300",
        "Settings › Model",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1, "maximum": 300, "default": 15},
    ),
    _spec(
        "stt.adapter",
        "enum",
        "one of `fake`, `http`",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"enum": ["fake", "http"], "default": "fake"},
    ),
    _spec(
        "stt.url",
        "string",
        "`http(s)` URL, loopback or private address; empty = not set",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 2048, "pattern": "^(|https?://[^\\s/]+(/\\S*)?)$", "default": ""},
    ),
    _spec(
        "stt.tls_pin_sha256",
        "string",
        "empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "pattern": "^(|[0-9a-f]{64})$", "default": ""},
    ),
    _spec(
        "stt.mode",
        "enum",
        "one of `buffered`, `streaming`",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"enum": ["buffered", "streaming"], "default": "buffered"},
    ),
    _spec(
        "stt.timeout_ms",
        "integer",
        "500–30000",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 500, "maximum": 30000, "default": 8000},
    ),
    _spec(
        "stt.silence_commit_ms",
        "integer",
        "300–2000",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 300, "maximum": 2000, "default": 700},
    ),
    # Mic fix (pod, 24 Dec): the gate in front of a request/response endpoint follows the room.
    _spec(
        "stt.gate_margin_db",
        "number",
        "3–30 dB over the room's noise floor; the gate stays between −60 and −36 dBFS",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "number", "minimum": 3, "maximum": 30, "default": 9},
    ),
    # The hearing service of the STT lane (services/inference voice/hearing.py) and the booth's hint.
    _spec(
        "hearing.quiet_dbfs",
        "number",
        "−70 to −20 dBFS; speech under it is too quiet (too far)",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "number", "minimum": -70, "maximum": -20, "default": -34},
    ),
    _spec(
        "hearing.loud_dbfs",
        "number",
        "−20 to 0 dBFS; speech over it is too loud (too close)",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "number", "minimum": -20, "maximum": 0, "default": -8},
    ),
    _spec(
        "hearing.min_snr_db",
        "number",
        "0–40 dB; speech less far over the room is heard poorly",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "number", "minimum": 0, "maximum": 40, "default": 12},
    ),
    _spec(
        "hearing.max_clipping_pct",
        "number",
        "0–20 %; more clipped samples is too close",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "number", "minimum": 0, "maximum": 20, "default": 1},
    ),
    _spec(
        "hearing.min_speech_ratio",
        "number",
        "0–1; a voice that is speech for less of its span keeps dropping out",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "number", "minimum": 0, "maximum": 1, "default": 0.35},
    ),
    _spec(
        "hearing.min_confidence",
        "number",
        "0–1; a transcript the endpoint is less sure of is checked",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "number", "minimum": 0, "maximum": 1, "default": 0.55},
    ),
    _spec(
        "hearing.interim_ms",
        "integer",
        "0–10000; 0 = no interim transcripts",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
    ),
    _spec(
        "hearing.prompts",
        "boolean",
        "true or false; the hearing hint and lines (signed, owner decision 162)",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "stt.wire",
        "enum",
        "one of `contract`, `multipart`, `raw`",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"enum": ["contract", "multipart", "raw"], "default": "contract"},
    ),
    _spec(
        "stt.file_field",
        "string",
        "form field name, 1–64 chars; `multipart` only",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "minLength": 1, "maxLength": 64, "pattern": _FIELD, "default": "file"},
    ),
    _spec(
        "stt.form_fields",
        "object",
        "≤ 16 extra fields, text values ≤ 256 chars; form fields (`multipart`) or query parameters",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {
            "type": "object",
            "additionalProperties": {"type": "string", "maxLength": 256},
            "maxProperties": 16,
            "default": {},
        },
    ),
    _spec(
        "stt.content_type",
        "string",
        "MIME type, ≤ 128 chars; `raw` only; empty = that of `stt.audio_format`",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": _MIME, "default": ""},
    ),
    _spec(
        "stt.audio_format",
        "enum",
        "one of `wav16k`, `wav44k`, `flac`, `mp3`, `ogg`",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"enum": ["wav16k", "wav44k", "flac", "mp3", "ogg"], "default": "wav16k"},
    ),
    _spec(
        "stt.auth_header",
        "string",
        "HTTP header name, 1–64 chars; carries `stt.api_key`",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "minLength": 1, "maxLength": 64, "pattern": _HEADER, "default": "Authorization"},
    ),
    _spec(
        "stt.text_path",
        "string",
        "dotted path, ≤ 128 chars; empty = found among the common keys",
        "Settings › Speech to text",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": _PATH, "default": ""},
    ),
    _spec(
        "tts.adapter",
        "enum",
        "one of `fake`, `http`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"enum": ["fake", "http"], "default": "fake"},
    ),
    _spec(
        "tts.url",
        "string",
        "`http(s)` URL, loopback or private address; empty = not set",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 2048, "pattern": "^(|https?://[^\\s/]+(/\\S*)?)$", "default": ""},
    ),
    _spec(
        "tts.tls_pin_sha256",
        "string",
        "empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "pattern": "^(|[0-9a-f]{64})$", "default": ""},
    ),
    _spec(
        "tts.voice",
        "string",
        "1–64 chars, sent as `voice`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "minLength": 1, "maxLength": 64, "default": "default"},
    ),
    # Owner decision 183: Viva's own female voice of the on-prem text-to-speech, for her live lines on the pod
    # (the summary read-back, a host line with no clip); empty: none, those lines are Vela's.
    _spec(
        "voices.viva.on_prem_voice",
        "string",
        "an on-prem voice name, ≤ 64 chars, of a female voice (Viva is female); empty = none (her live lines "
        "are Vela's)",
        "Settings › Voice",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 64, "pattern": "^[^\\s{}<>]*$", "default": ""},
    ),
    # Owner decision 202: Vida's own male voice of the pod's text-to-speech, for his live told confirmations;
    # empty = the speech service's default male voice (the first it lists as male), else his lines are Vela's.
    _spec(
        "voices.vida.on_prem_voice",
        "string",
        "0–64 chars, a male voice of the text-to-speech, sent as `voice`; "
        "empty = the service's default male voice",
        "Settings › Voice",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 64, "pattern": "^[^\\s{}<>]*$", "default": ""},
    ),
    _spec(
        "tts.format",
        "enum",
        "one of `mp3`, `wav`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"enum": ["mp3", "wav"], "default": "mp3"},
    ),
    _spec(
        "tts.timeout_ms",
        "integer",
        "500–30000",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 500, "maximum": 30000, "default": 4000},
    ),
    _spec(
        "tts.live_deadline_ms",
        "integer",
        "300–10000",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 300, "maximum": 10000, "default": 2500},
    ),
    _spec(
        "tts.wire",
        "enum",
        "one of `contract`, `audio_speech`, `template`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"enum": ["contract", "audio_speech", "template"], "default": "contract"},
    ),
    _spec(
        "tts.strict_fields",
        "boolean",
        "true or false; with `audio_speech`, only `input`, `response_format` and the fields that are set",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "tts.body_template",
        "object",
        "JSON object, ≤ 16 fields of text, number or true/false; a text value holds `{text}`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        _TEMPLATE | {"default": {"text": "{text}"}},
    ),
    _spec(
        "tts.response",
        "enum",
        "one of `auto`, `audio`, `base64`, `url`, `file`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"enum": ["auto", "audio", "base64", "url", "file"], "default": "auto"},
    ),
    _spec(
        "tts.audio_path",
        "string",
        "dotted path, ≤ 128 chars; empty = found among the common keys",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": _PATH, "default": ""},
    ),
    _spec(
        "tts.file_root",
        "string",
        "absolute folder, ≤ 512 chars; empty = a file path answer is refused",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 512, "pattern": _FOLDER, "default": ""},
    ),
    _spec(
        "tts.auth_header",
        "string",
        "HTTP header name, 1–64 chars; carries `tts.api_key`",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "minLength": 1, "maxLength": 64, "pattern": _HEADER, "default": "Authorization"},
    ),
    _spec(
        "tts.secondary_url",
        "string",
        "`http(s)` URL, loopback or private address; empty = no second endpoint",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 2048, "pattern": "^(|https?://[^\\s/]+(/\\S*)?)$", "default": ""},
    ),
    _spec(
        "tts.secondary_body_template",
        "object",
        "as `tts.body_template`, or empty = the same as the first endpoint",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        _TEMPLATE | {"default": {}},
    ),
    _spec(
        "tts.secondary_audio_path",
        "string",
        "dotted path, ≤ 128 chars; empty = found among the common keys",
        "Settings › Text to speech",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": _PATH, "default": ""},
    ),
    _spec(
        "voice.rate_default",
        "number",
        "0.5–2.0, between `voice.rate_min` and `voice.rate_max`",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "number", "minimum": 0.5, "maximum": 2.0, "default": 1.2},
    ),
    _spec(
        "voice.rate_min",
        "number",
        "0.5–2.0, not above `voice.rate_default`",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "number", "minimum": 0.5, "maximum": 2.0, "default": 0.8},
    ),
    _spec(
        "voice.rate_max",
        "number",
        "0.5–2.0, not below `voice.rate_default`",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "number", "minimum": 0.5, "maximum": 2.0, "default": 1.6},
    ),
    _spec(
        "voice.rate_step",
        "number",
        "0.05–0.25",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "number", "minimum": 0.05, "maximum": 0.25, "default": 0.1},
    ),
    _spec(
        "voice.barge_in",
        "boolean",
        "true or false",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    # Owner decisions 103, 104: the off-screen character who says every line that has no clip of the host's
    # cloud voice. Her voice is the on-prem text-to-speech of "Settings › Text to speech" (`tts.url`,
    # `tts.voice`); the name is what the booth's caption shows ("Vela soruyor").
    _spec(
        "vela.name",
        "string",
        "1–40 chars, one line",
        "Settings › Voice",
        "live",
        BOOTH,
        {"type": "string", "minLength": 1, "maxLength": 40, "pattern": "^[^{}<>\\r\\n]*$", "default": "Vela"},
    ),
    # Owner decision 164: each character's voice, chosen by the character's sex (onvizit_protocols.voices:
    # Viva female, Vida male; decision 172: Vela female). Viva and Vida speak cloud voices only, Vela the
    # on-prem text-to-speech (decision 103). A voice the catalogue knows to be of the other sex is refused
    # (_voice_sexes).
    _spec(
        "voices.viva.cloud_voice_id",
        "string",
        "cloud voice id, ≤ 64 chars of `A-Za-z0-9`, a female voice (Viva is female); empty = the build's",
        "Settings › Voice",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 64, "pattern": "^[A-Za-z0-9]*$", "default": "NNn9dv8zq2kUo7d3JSGG"},
    ),
    _spec(
        "voices.vida.cloud_voice_id",
        "string",
        "cloud voice id, ≤ 64 chars of `A-Za-z0-9`, a male voice (Vida is male); empty = none (Vela speaks)",
        "Settings › Voice",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 64, "pattern": "^[A-Za-z0-9]*$", "default": ""},
    ),
    _spec(
        "voices.vela.on_prem_voice",
        "string",
        "an on-prem voice name, ≤ 64 chars, of a female voice (Vela is female); empty = `tts.voice`",
        "Settings › Voice",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 64, "pattern": "^[^\\s{}<>]*$", "default": ""},
    ),
    _spec(
        "voices.on_prem_sexes",
        "object",
        "≤ 16 on-prem voice names (as sent as `voice`), each `female` or `male`; adds to the voice catalogue",
        "Settings › Voice",
        "live",
        INFERENCE,
        {
            "type": "object",
            "additionalProperties": {"enum": ["female", "male"]},
            "maxProperties": 16,
            "default": {},
        },
    ),
    _spec(
        "appointments.adapter",
        "enum",
        "one of `fake`, `http`",
        "Settings › Appointment service",
        "live",
        API,
        {"enum": ["fake", "http"], "default": "fake"},
    ),
    _spec(
        "appointments.url",
        "string",
        "`http(s)` URL, loopback or private address; empty = not set",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "string", "maxLength": 2048, "pattern": "^(|https?://[^\\s/]+(/\\S*)?)$", "default": ""},
    ),
    _spec(
        "appointments.tls_pin_sha256",
        "string",
        "empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "string", "pattern": "^(|[0-9a-f]{64})$", "default": ""},
    ),
    _spec(
        "appointments.timeout_ms",
        "integer",
        "500–30000",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "integer", "minimum": 500, "maximum": 30000, "default": 5000},
    ),
    _spec(
        "appointments.field_map",
        "object",
        "object, canonical field path → service field path, ≤ 64 entries",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "object", "additionalProperties": {"type": "string"}, "maxProperties": 64, "default": {}},
    ),
    # A service of another shape (contract section 5.1, "Services of another shape"). Every default is the
    # canonical shape, so a service that already answers it needs none of these.
    _spec(
        "appointments.method",
        "enum",
        "one of `POST`, `GET`; the body is sent either way, the number never in the address",
        "Settings › Appointment service",
        "live",
        API,
        {"enum": ["POST", "GET"], "default": "POST"},
    ),
    _spec(
        "appointments.auth_header",
        "string",
        "HTTP header name, 1–64 chars; carries `appointments.api_key`",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "string", "minLength": 1, "maxLength": 64, "pattern": _HEADER, "default": "Authorization"},
    ),
    _spec(
        "appointments.auth_prefix",
        "string",
        "≤ 32 chars, letters, digits, `-` and `_`; put before the key with a space; empty = the key alone",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "string", "maxLength": 32, "pattern": "^[A-Za-z0-9_-]*$", "default": "Bearer"},
    ),
    _spec(
        "appointments.request_template",
        "object",
        "JSON object with `{tc}`, optionally `{date}` and `{date_fmt:<strftime>}`; ≤ 32 fields, ≤ 64 values, "
        "depth ≤ 4; empty = the canonical body",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "object", "maxProperties": 32, "default": {}},
    ),
    _spec(
        "appointments.patient_scope",
        "enum",
        "one of `root`, `appointment` (patient fields inside each appointment, else at the root)",
        "Settings › Appointment service",
        "live",
        API,
        {"enum": ["root", "appointment"], "default": "root"},
    ),
    _spec(
        "appointments.date_formats",
        "list",
        "≤ 8 entries: `iso`, `iso_datetime` or a strptime format with day, month and year; "
        "empty = `iso`, `%d.%m.%Y`",
        "Settings › Appointment service",
        "live",
        API,
        {
            "type": "array",
            "items": {"type": "string", "minLength": 2, "maxLength": 32},
            "maxItems": 8,
            "default": [],
        },
    ),
    _spec(
        "appointments.doctor_optional",
        "boolean",
        "true or false",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "boolean", "default": False},
    ),
    _spec(
        "appointments.synthesize_id",
        "boolean",
        "true or false",
        "Settings › Appointment service",
        "live",
        API,
        {"type": "boolean", "default": False},
    ),
    _spec(
        "lookup.ticket_ttl_s",
        "integer",
        "60–3600",
        "Settings › Limits",
        "live",
        API,
        {"type": "integer", "minimum": 60, "maximum": 3600, "default": 600},
    ),
    _spec(
        "lookup.rate_per_kiosk_per_min",
        "integer",
        "1–60",
        "Settings › Limits",
        "live",
        API,
        {"type": "integer", "minimum": 1, "maximum": 60, "default": 5},
    ),
    _spec(
        "lookup.rate_per_kiosk_per_hour",
        "integer",
        "1–1000",
        "Settings › Limits",
        "live",
        API,
        {"type": "integer", "minimum": 1, "maximum": 1000, "default": 300},
    ),
    # Site N6 follow-up: a busy polyclinic kiosk at 08:30 may need more than 60 an hour. Per kiosk (its
    # address ``addr:<ip>`` or its enrolled device ``device:<id>``), the two limits above, raised or lowered;
    # a kiosk not named keeps them. The limit stays on: 1 is the floor of each.
    _spec(
        "lookup.kiosk_limits",
        "object",
        "kiosk (`addr:<ip>` or `device:<id>`) → `{per_min: 1–60, per_hour: 1–1000}`, either or both; "
        "≤ 64 kiosks",
        "Settings › Limits",
        "live",
        API,
        {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "additionalProperties": {"type": "integer", "minimum": 1, "maximum": 1000},
                "maxProperties": 2,
            },
            "maxProperties": 64,
            "default": {},
        },
    ),
    _spec(
        "lookup.rate_global_per_min",
        "integer",
        "1–10000",
        "Settings › Limits",
        "live",
        API,
        {"type": "integer", "minimum": 1, "maximum": 10000, "default": 120},
    ),
    _spec(
        "previsit.retention_days",
        "integer or null",
        "30–36500, or null = rows are kept",
        "Settings › Limits",
        "live",
        API,
        {"type": ["integer", "null"], "minimum": 30, "maximum": 36500, "default": None},
    ),
    # RB-63: a pre-visit stopped before its end (finish early, left, timed out) is written with what was
    # gathered, and the doctor's card says "Tamamlanmadı".
    # On at install (owner decision 126, 'Tamamlanmadı' signed).
    _spec(
        "previsit.save_incomplete",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "followup.enabled",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        API,
        {"type": "boolean", "default": False},
    ),
    _spec(
        "followup.max_per_session",
        "integer",
        "0–10",
        "Settings › Features",
        "live",
        API,
        {"type": "integer", "minimum": 0, "maximum": 10, "default": 3},
    ),
    _spec(
        "followup.deadline_ms",
        "integer",
        "500–10000",
        "Settings › Features",
        "live",
        API,
        {"type": "integer", "minimum": 500, "maximum": 10000, "default": 2500},
    ),
    _spec(
        "dialogue.side_reply.enabled",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "dialogue.side_reply.max_per_session",
        "integer",
        "0–20",
        "Settings › Features",
        "live",
        API,
        {"type": "integer", "minimum": 0, "maximum": 20, "default": 5},
    ),
    _spec(
        "dialogue.side_reply.deadline_ms",
        "integer",
        "300–5000",
        "Settings › Features",
        "live",
        API,
        {"type": "integer", "minimum": 300, "maximum": 5000, "default": 1500},
    ),
    _spec(
        "context.questions_mode",
        "enum",
        "one of `off`, `medicines_only`, `all`",
        "Settings › Features",
        "live",
        API,
        {"enum": ["off", "medicines_only", "all"], "default": "all"},
    ),
    _spec(
        "context.disclosure",
        "enum",
        "one of `named`, `open`",
        "Settings › Features",
        "live",
        API,
        {"enum": ["named", "open"], "default": "named"},
    ),
    _spec(
        "context.max_questions",
        "integer",
        "0–30; a safety ceiling, not a target",
        "Settings › Features",
        "live",
        API,
        {"type": "integer", "minimum": 0, "maximum": 30, "default": 12},
    ),
    _spec(
        "context.time_budget_s",
        "integer",
        "15–900",
        "Settings › Features",
        "live",
        API,
        {"type": "integer", "minimum": 15, "maximum": 900, "default": 180},
    ),
    _spec(
        "icd.enabled",
        "boolean",
        "true or false; true only with the active tables loaded and a passed self-check (section 11.1)",
        "Settings › Features",
        "live",
        INFERENCE,
        {"type": "boolean", "default": False},
    ),
    _spec(
        "icd.seats",
        "integer",
        "3–9",
        "Settings › Features",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 3, "maximum": 9, "default": 3},
    ),
    _spec(
        "icd.quorum",
        "integer",
        "2–9, not above `icd.seats`",
        "Settings › Features",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 2, "maximum": 9, "default": 2},
    ),
    _spec(
        "icd.max_suggestions",
        "integer",
        "1–3 per code system",
        "Settings › Features",
        "live",
        INFERENCE,
        {"type": "integer", "minimum": 1, "maximum": 3, "default": 3},
    ),
    _spec(
        "guard.judge_votes",
        "enum",
        "one of `0`, `3`, `5`",
        "Settings › Features",
        "live",
        INFERENCE,
        {"enum": [0, 3, 5], "default": 3},
    ),
    _spec(
        "research.enabled",
        "boolean",
        "true or false; true only with `research.retention_days` set",
        "Settings › Features",
        "live",
        API,
        {"type": "boolean", "default": False},
    ),
    # Owner 2026-12-24 (supersedes the research part of decision 99): with research on, every patient is
    # offered it, an acceptance test patient's session too. The records a test session makes are marked
    # ``is_test`` and the test-data purge deletes them with their files. Off: test sessions are not offered
    # research and the booth shows them no research tick.
    _spec(
        "research.allow_test_patients",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    # Owner decision 69: research recordings are kept for 10 years. Capture itself stays off by default:
    # the legal basis is the hospital's to state.
    _spec(
        "research.retention_days",
        "integer or null",
        "1–3650, or null = not decided",
        "Settings › Features",
        "live",
        API,
        {"type": ["integer", "null"], "minimum": 1, "maximum": 3650, "default": 3650},
    ),
    _spec(
        "research.deid_mode",
        "enum",
        "one of `off`, `json`, `text`; not `off` only with `research.deid_url` set",
        "Settings › Features",
        "live",
        API,
        {"enum": ["off", "json", "text"], "default": "off"},
    ),
    _spec(
        "research.deid_url",
        "string",
        "`http(s)` URL, loopback or private address; empty = not set",
        "Settings › Features",
        "live",
        API,
        {"type": "string", "maxLength": 2048, "pattern": "^(|https?://[^\\s/]+(/\\S*)?)$", "default": ""},
    ),
    # RB-50: anonymised conversation traces in the admin panel (pod only: the cloud has no runtime settings).
    _spec(
        "traces.enabled",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "traces.retention_days",
        "integer",
        "1–3650",
        "Settings › Features",
        "live",
        API,
        {"type": "integer", "minimum": 1, "maximum": 3650, "default": 90},
    ),
    # RB-57: the booth's "report a problem" control; its texts are signed (owner decision 121), on by default.
    _spec(
        "reports.enabled",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "mascot.enabled",
        "boolean",
        "true or false",
        "Settings › Features",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "mascot.generator_url",
        "string",
        "`http(s)` URL, loopback or private address; empty = not set",
        "Settings › Features",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 2048, "pattern": "^(|https?://[^\\s/]+(/\\S*)?)$", "default": ""},
    ),
    _spec(
        "host.intro_lines",
        "list",
        "1–6 lines of 1–400 chars; `{colleague_name}` is the only placeholder",
        "Settings › Host and colleague",
        "live",
        BOOTH,
        {
            "type": "array",
            "minItems": 1,
            "maxItems": 6,
            "items": {"type": "string", "minLength": 1, "maxLength": 400, "pattern": "^[^<>\\r\\n]*$"},
            "default": list(_INTRO_LINES),
        },
    ),
    _spec(
        "colleague.name",
        "string",
        "≤ 40 chars, no line break; empty = not named",
        "Settings › Host and colleague",
        "live",
        BOOTH,
        {"type": "string", "maxLength": 40, "pattern": "^[^{}<>\\r\\n]*$", "default": "Vida"},
    ),
    _spec(
        "colleague.mode",
        "enum",
        "one of `video`, `voice_only`, `off`",
        "Settings › Host and colleague",
        "live",
        BOOTH,
        # Owner request 2026-12-23 ("video and voice for Viva and Vida"): his figure on video, shown only
        # while he speaks; `voice_only` (his card) and `off` stay the admin's choices.
        {"enum": ["video", "voice_only", "off"], "default": "video"},
    ),
    _spec(
        "colleague.handover_line",
        "string",
        "1–200 chars, one line",
        "Settings › Host and colleague",
        "live",
        BOOTH,
        {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "pattern": "^[^{}<>\\r\\n]*$",
            "default": _HANDOVER_TR,
        },
    ),
    _spec(
        "colleague.return_line",
        "string",
        "1–200 chars, one line",
        "Settings › Host and colleague",
        "live",
        BOOTH,
        {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "pattern": "^[^{}<>\\r\\n]*$",
            "default": _RETURN_TR,
        },
    ),
    _spec(
        "mascot.clips_enabled",
        "boolean",
        "true or false",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "pen_sound.enabled",
        "boolean",
        "true or false",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "pen_sound.volume",
        "number",
        "0.0–1.0",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"type": "number", "minimum": 0, "maximum": 1, "default": 0.15},
    ),
    _spec(
        "media.voice.provider",
        "enum",
        "one of `auto`, `cloud`, `on_prem`, `off`",
        "Settings › Questions and media",
        "live",
        API,
        {"enum": ["auto", "cloud", "on_prem", "off"], "default": "auto"},
    ),
    _spec(
        "media.video.provider",
        "enum",
        "one of `auto`, `cloud`, `on_prem`, `off`",
        "Settings › Questions and media",
        "live",
        API,
        {"enum": ["auto", "cloud", "on_prem", "off"], "default": "auto"},
    ),
    # The lip-sync model of the cloud video provider (its model path in the provider's API). Empty: the
    # cloud video provider is off; the provider's public documentation names no lip-sync model yet.
    _spec(
        "media.video.cloud_model",
        "string",
        "≤ 128 chars of `a-z 0-9 . _ / -`; empty = cloud video off",
        "Settings › Questions and media",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 128, "pattern": "^([a-z0-9][a-z0-9._/-]*)?$", "default": ""},
    ),
    # Owner decision 112: the lip-syncs so far used the provider's `sync_so` with `input_video`,
    # `input_audio` and `sync_mode: bounce`; its REST input names are not published, so they are settings.
    _spec(
        "media.video.cloud_video_input",
        "string",
        "1–64 chars of `a-z 0-9 _`, a letter first; not the audio input's name",
        "Settings › Questions and media",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 64, "pattern": "^[a-z][a-z0-9_]*$", "default": "video_url"},
    ),
    _spec(
        "media.video.cloud_audio_input",
        "string",
        "1–64 chars of `a-z 0-9 _`, a letter first; not the video input's name",
        "Settings › Questions and media",
        "live",
        INFERENCE,
        {"type": "string", "maxLength": 64, "pattern": "^[a-z][a-z0-9_]*$", "default": "audio_url"},
    ),
    _spec(
        "media.video.cloud_sync_mode",
        "enum",
        "one of `bounce`, `loop`, `cut_off`, `silence`, `remap`",
        "Settings › Questions and media",
        "live",
        INFERENCE,
        {"enum": ["bounce", "loop", "cut_off", "silence", "remap"], "default": "bounce"},
    ),
    _spec(
        "media.daily_cap.voice_chars",
        "integer",
        "0–1000000 characters a day sent to a paid voice provider; 0 = none",
        "Settings › Questions and media",
        "live",
        API,
        {"type": "integer", "minimum": 0, "maximum": 1000000, "default": 5000},
    ),
    _spec(
        "media.daily_cap.video_items",
        "integer",
        "0–10000 videos a day sent to a paid video provider; 0 = none",
        "Settings › Questions and media",
        "live",
        API,
        {"type": "integer", "minimum": 0, "maximum": 10000, "default": 20},
    ),
    # A batch (a forms activation, "Kalanları tamamla") renders at most this many lines at once per
    # provider, each start at least the pace apart, so a large import cannot flood a speech server.
    _spec(
        "media.render.max_parallel",
        "integer",
        "1–8 lines rendered at once per provider",
        "Settings › Questions and media",
        "live",
        API,
        {"type": "integer", "minimum": 1, "maximum": 8, "default": 2},
    ),
    _spec(
        "media.render.pace_ms",
        "integer",
        "0–10000 ms between two render starts at one provider",
        "Settings › Questions and media",
        "live",
        API,
        {"type": "integer", "minimum": 0, "maximum": 10000, "default": 250},
    ),
    # Owner decision 110: the quality a regenerated clip's or video's master is made at. The booth's
    # playback copies stay what it needs (MP3 128 kbit/s; 720 px video).
    _spec(
        "media.voice.quality",
        "enum",
        "one of `standard` (MP3 128 kbit/s), `high` (MP3 192 kbit/s), `studio` (44.1 kHz PCM, kept as WAV)",
        "Settings › Voice and video",
        "live",
        API,
        {"enum": ["standard", "high", "studio"], "default": "studio"},
    ),
    _spec(
        "media.video.quality",
        "enum",
        "one of `720` (the booth's copy only), `1080`, `original` (the provider's download)",
        "Settings › Voice and video",
        "live",
        API,
        {"enum": ["720", "1080", "original"], "default": "original"},
    ),
    _spec(
        "followup.blocked_items",
        "list",
        "≤ 2000 entries of `<department>/<item id>`; a listed question gets no live follow-up",
        "Settings › Questions and media",
        "live",
        API,
        {
            "type": "array",
            "maxItems": 2000,
            "items": {
                "type": "string",
                "maxLength": 129,
                "pattern": "^[a-z][a-z0-9_]{0,63}/[a-z][a-z0-9_]{0,63}$",
            },
            "default": [],
        },
    ),
    # Owner (site retest 2026-12-22): severity is red or non-red ("clinical severity"). Whether a red
    # flag left unknown ("Bilmiyorum") makes the visit red: one switch; the signed staff line is written
    # either way.
    _spec(
        "triage.unknown_red_flag",
        "enum",
        "one of `non_red`, `red`",
        "Settings › Features",
        "live",
        API,
        {"enum": ["non_red", "red"], "default": "non_red"},
    ),
    # Site retest 2026-12-22 (owner: non-red, with a staff line): whether a red flag the story told and
    # the patient then denied makes the visit red. The staff line is written either way.
    _spec(
        "triage.told_then_denied",
        "enum",
        "one of `non_red`, `red`",
        "Settings › Features",
        "live",
        API,
        {"enum": ["non_red", "red"], "default": "non_red"},
    ),
    _spec(
        "child.mode_enabled",
        "boolean",
        "true or false",
        "Settings › Children",
        "live",
        API,
        {"type": "boolean", "default": False},
    ),
    _spec(
        "child.min_age",
        "integer",
        "3–12, not above `child.playful_max_age`",
        "Settings › Children",
        "live",
        API,
        {"type": "integer", "minimum": 3, "maximum": 12, "default": 6},
    ),
    _spec(
        "child.playful_max_age",
        "integer",
        "6–17, not below `child.min_age`",
        "Settings › Children",
        "live",
        API,
        {"type": "integer", "minimum": 6, "maximum": 17, "default": 12},
    ),
    _spec(
        "child.confirm_with_parent",
        "boolean",
        "true or false",
        "Settings › Children",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "child.voice_rate",
        "number",
        "0.5–2.0",
        "Settings › Children",
        "live",
        API,
        {"type": "number", "minimum": 0.5, "maximum": 2, "default": 1.0},
    ),
    _spec(
        "localisation.enabled",
        "boolean",
        "true or false",
        "Settings › Interview",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "localisation.body_map",
        "boolean",
        "true or false",
        "Settings › Interview",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "localisation.ddx",
        "boolean",
        "true or false",
        "Settings › Interview",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "localisation.modes",
        "boolean",
        "true or false",
        "Settings › Interview",
        "live",
        API,
        {"type": "boolean", "default": True},
    ),
    _spec(
        "ui.mode",
        "enum",
        "one of `stage`, `chat`",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"enum": ["stage", "chat"], "default": "stage"},
    ),
    _spec(
        "celebrations.level",
        "enum",
        "one of `off`, `subtle`, `full`",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"enum": ["off", "subtle", "full"], "default": "subtle"},
    ),
    # A short movement of the object picture when an answer tile is tapped (the owner's idea: glasses
    # clinking, a drink poured). On for v1.0.0 (the owner asked for the designed movements on the booth);
    # reduced motion always keeps it still.
    _spec(
        "stage.icon_animations",
        "boolean",
        "true or false",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"type": "boolean", "default": True},
    ),
    # The patient's sizes (RB-68): what the stage starts with until the patient picks a size herself
    # ("Yazı boyutu" in the summary sheet; her pick lasts her session only). The pictures follow the text,
    # never below their own default: ONE control ("Yazı boyutu" −/+) moves both (RB-68 round 9).
    _spec(
        "stage.text_size_default",
        "enum",
        "one of `normal`, `large`, `larger`",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"enum": ["normal", "large", "larger"], "default": "normal"},
    ),
    _spec(
        "stage.icon_size_default",
        "enum",
        "one of `normal`, `large`, `larger`",
        "Settings › Mascot and sound",
        "live",
        BOOTH,
        {"enum": ["normal", "large", "larger"], "default": "normal"},
    ),
    *_RB67,
    # Owner decision 186: the dumps stay on this server's database volume unless an administrator names a
    # folder on another disk or a mounted share here. The backup job reads it at each round (no restart).
    _spec(
        "backup.copy_to",
        "string",
        "absolute folder on this server (another disk or a mounted share), existing, ≤ 512 chars, "
        "never a URL or a user name; empty = no copy off this server",
        "Settings › Backups",
        "live",
        BACKUP,
        {"type": "string", "maxLength": 512, "pattern": _SERVER_FOLDER, "default": ""},
    ),
)
REGISTRY: dict[str, Spec] = {s.key: s for s in _SPECS}
#: Endpoint addresses: typed in the panel, kept on the pod's own network, audited by host only.
URL_KEYS = frozenset(
    {
        "model.base_url",
        "stt.url",
        "tts.url",
        "tts.secondary_url",
        "appointments.url",
        "mascot.generator_url",
        "research.deid_url",
    }
)
#: Keys only the on-prem profile has: a folder of the server the pod runs on (decision 186).
ONPREM_ONLY_KEYS = frozenset({"backup.copy_to"})
#: Keys naming a folder of this server, checked on the disk when they are set (:func:`check_server_folder`).
SERVER_FOLDER_KEYS = frozenset({"backup.copy_to"})
#: Keys a restart applies. They are mirrored into the bootstrap file, so the table alone cannot change them.
RESTART_KEYS = frozenset(k for k, s in REGISTRY.items() if s.takes_effect != LIVE)
#: What the booth screen may read (no address, no limit, nothing about the model).
BOOTH_KEYS = frozenset(k for k, s in REGISTRY.items() if s.applied_by == BOOTH)


def defaults() -> dict[str, Any]:
    return {key: spec.default for key, spec in REGISTRY.items()}


def unregistered(names: Iterable[str]) -> set[str]:
    """Of ``names`` (configuration fields marked changeable), those with no registry key or secret name."""
    return set(names) - set(REGISTRY) - set(SECRET_NAMES)


# --- one value ----------------------------------------------------------------------------------------

_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "object": (dict,),
    "array": (list,),
    "null": (type(None),),
}


def _is(value: Any, name: str) -> bool:
    if isinstance(value, bool):  # in Python a boolean is an integer; in a setting it never is
        return name == "boolean"
    if name == "number" and isinstance(value, float):
        return value == value and abs(value) != float("inf")
    return isinstance(value, _TYPES[name])


def _fits(value: Any, schema: Mapping[str, Any]) -> bool:
    """``value`` against the keywords the settings schema uses. Not a general JSON-schema validator."""
    if "enum" in schema:
        return not isinstance(value, bool) and any(
            value == option and type(value) is type(option) for option in schema["enum"]
        )
    names = schema.get("type", [])
    names = [names] if isinstance(names, str) else list(names)
    if names and not any(_is(value, name) for name in names):
        return False
    if value is None:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return schema.get("minimum", value) <= value <= schema.get("maximum", value)
    if isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", len(value)):
            return False
        return "pattern" not in schema or re.search(schema["pattern"], value) is not None
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            return False
        return all(_fits(item, schema.get("items", {})) for item in value)
    if isinstance(value, dict):
        if len(value) > schema.get("maxProperties", len(value)):
            return False
        extra = schema.get("additionalProperties", {})
        names = schema.get("propertyNames", {})
        return all(isinstance(k, str) and _fits(k, names) and _fits(v, extra) for k, v in value.items())
    return True


def on_pod_network(url: str, *, resolve: bool = True) -> bool:
    """An ``http(s)`` address on loopback or a private range, with no user name or password in it: an address
    literal, or a host name every address of which is loopback, RFC 1918 or ULA (``onvizit_obs.onnet``; with
    ``[network] allowed_hosts`` only the names listed). The empty string (not set) passes. A typing mistake
    or a name in public DNS cannot send patient text off the pod. Without ``resolve`` a name is checked for
    its shape and the allow list only (a stored value read back); every connection to it is checked again.
    A name that passes is registered so its connections are checked when they are made."""
    ok = onnet.GUARD.url_on_net(url, resolve=resolve)
    if ok and url:
        onnet.GUARD.require(url)
    return ok


def host_of(url: str) -> str:
    """Host and port of an address: what an audit row and a log line may carry."""
    try:
        return urlsplit(url).netloc.rsplit("@", 1)[-1]
    except ValueError:
        return ""


def redacted(value: Any) -> Any:
    """``value`` with everything under a key named like a key, token, secret or password replaced."""
    if isinstance(value, dict):
        return {k: "***" if _SECRET_FIELD.search(str(k)) else redacted(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redacted(v) for v in value]
    return value


def audit_value(key: str, value: Any) -> Any:
    if key == "model.extra_body":
        return redacted(value)
    return host_of(value) if key in URL_KEYS and isinstance(value, str) else value


def _model_object_ok(key: str, value: Any) -> bool:
    """The model guard's objects, beyond their schema: lane names from the closed set; an extra body that is
    JSON, small and sets no field the client writes itself."""
    if key in ("model.thinking_lanes", "model.max_output"):
        return isinstance(value, dict) and set(value) <= MODEL_JOBS
    if key == "model.extra_body":
        if not isinstance(value, dict) or set(value) & MODEL_RESERVED_FIELDS:
            return False
        try:
            text = json.dumps(value, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            return False
        return len(text.encode()) <= MODEL_EXTRA_MAX_BYTES
    return True


def check_server_folder(key: str, value: Any, *, backups_dir: str = "") -> None:
    """A folder key being set: the folder must exist on this server now (a mounted share is a folder; an
    unmounted mount point is refused rather than filled on the system disk) and must not be the backups
    folder itself or under it. Empty (no copy) passes. Raises :class:`SettingRefused` (``out_of_bounds``).
    Only on a change: a stored value read back is not checked again (the backup job reports a copy it
    could not make)."""
    if key not in SERVER_FOLDER_KEYS or value == "":
        return
    import os

    if not isinstance(value, str) or not os.path.isabs(value) or any(ord(c) < 32 for c in value):
        raise SettingRefused("out_of_bounds", key)
    try:
        real = os.path.realpath(value)
        if not os.path.isdir(real) or real == "/":
            raise SettingRefused("out_of_bounds", key)
        if backups_dir:
            own = os.path.realpath(backups_dir)
            if real == own or real.startswith(own.rstrip("/") + "/") or own.startswith(real + "/"):
                raise SettingRefused("out_of_bounds", key)
    except (OSError, ValueError):
        raise SettingRefused("out_of_bounds", key) from None


# --- rules that span keys -----------------------------------------------------------------------------


def _broken_rules(v: Mapping[str, Any]) -> list[str]:
    broken = []
    if not v["voice.rate_min"] <= v["voice.rate_default"] <= v["voice.rate_max"]:
        broken.append("voice.rate")
    if v["model.background_reserve"] >= v["model.max_parallel"]:
        broken.append("model.background_reserve")
    if v["icd.quorum"] > v["icd.seats"]:
        broken.append("icd.quorum")
    if v["media.video.cloud_video_input"] == v["media.video.cloud_audio_input"]:
        broken.append("media.video.cloud_inputs")
    if v["access.booth_port"] == v["access.admin_port"]:
        broken.append("access.ports")
    if v["child.min_age"] > v["child.playful_max_age"]:
        broken.append("child.min_age")
    if v["research.enabled"] and v["research.retention_days"] is None:
        broken.append("research.retention_days")
    if v["research.deid_mode"] != "off" and not v["research.deid_url"]:
        broken.append("research.deid_mode")
    if v["booth.idle_warn_s"] >= v["booth.idle_s"]:
        broken.append("booth.idle_warn_s")
    if 0 < v["tts.speed"] < _SPEED_MIN:
        broken.append("tts.speed")
    # A body template must say where the line goes; the second endpoint's may be empty (= the first's).
    for key in ("tts.body_template", "tts.secondary_body_template"):
        template = v[key]
        if (template or key == "tts.body_template") and not any(
            isinstance(x, str) and TEXT_MARK in x for x in template.values()
        ):
            broken.append(key)
    broken += _appointment_shape(v)
    from onvizit_api.booth_lookup import validate_kiosk_limits

    try:
        validate_kiosk_limits(v["lookup.kiosk_limits"])
    except ValueError:
        broken.append("lookup.kiosk_limits")
    broken += list(_voice_sexes(v))
    for key in ("host.intro_lines", "colleague.handover_line", "colleague.return_line"):
        lines = v[key] if isinstance(v[key], list) else [v[key]]
        if any(_PLACEHOLDER.search(line.replace(COLLEAGUE_PLACEHOLDER, "")) for line in lines):
            broken.append(key)
    return broken


#: Each character's voice setting: the key, the character and the provider its voice comes from.
VOICE_KEYS: tuple[tuple[str, str, str], ...] = (
    ("voices.viva.cloud_voice_id", "viva", "cloud"),
    ("voices.vida.cloud_voice_id", "vida", "cloud"),
    ("voices.vela.on_prem_voice", "vela", "on_prem"),
    # Owner decision 183: Viva's own on-prem voice on the pod, of her sex like her cloud voice.
    ("voices.viva.on_prem_voice", "viva", "on_prem"),
    # Owner decision 202: Vida's live told confirmations on the pod, in a male on-prem voice.
    ("voices.vida.on_prem_voice", "vida", "on_prem"),
)


def voice_checks(v: Mapping[str, Any]) -> list[tuple[str, voices.VoiceCheck]]:
    """Each character's voice as these values set it, checked against the character's sex (owner decision
    164): ``(key, finding)`` for every voice of the other sex (an error) or of unknown sex (a warning). Vela's
    voice is ``tts.voice`` while ``voices.vela.on_prem_voice`` is empty."""
    cat = voices.catalogue().with_on_prem(v.get("voices.on_prem_sexes"))
    found = []
    for key, character, provider in VOICE_KEYS:
        voice, where = str(v.get(key) or ""), key
        if not voice and character == "vela":
            voice, where = str(v.get("tts.voice") or ""), "tts.voice"
        check = voices.check_voice(character, provider, voice, cat)
        if check is not None:
            found.append((where, check))
    return found


def _voice_sexes(v: Mapping[str, Any]) -> dict[str, str]:
    """The keys whose voice is of the other sex than its character, with the message the panel shows."""
    return {key: c.message_tr for key, c in voice_checks(v) if c.severity == "error"}


def _appointment_shape(v: Mapping[str, Any]) -> list[str]:
    """The appointment service's field map, body template and date formats, read as the adapter reads
    them, so a value the lookup could not use is refused when it is set, not at the next lookup."""
    from onvizit_api import appointments as ap

    broken = []
    for key, check in (
        ("appointments.field_map", ap.validate_field_map),
        ("appointments.request_template", ap.validate_request_template),
        ("appointments.date_formats", ap.validate_date_formats),
    ):
        try:
            check(v[key])
        except ValueError:
            broken.append(key)
    return broken


def check_rules(values: Mapping[str, Any]) -> None:
    broken = _broken_rules(values)
    if broken:
        raise SettingRefused("out_of_bounds", broken[0], message_tr=_voice_sexes(values).get(broken[0], ""))


def validate(
    key: str,
    value: Any,
    *,
    current: Mapping[str, Any] | None = None,
    rules: bool = True,
    resolve: bool = True,
) -> Any:
    """``value`` when it may be stored under ``key``; :class:`SettingRefused` otherwise.

    ``current`` is every value as it stands now (defaults when omitted): with ``rules`` the new value must
    also keep the rules that span keys, so a refused change leaves a valid whole behind. Without ``resolve``
    an address's host name is not looked up (a stored value read back: each connection checks it)."""
    spec = REGISTRY.get(key)
    if spec is None:
        raise SettingRefused("unknown_key", key)
    if (
        not _fits(value, spec.schema)
        or (key in URL_KEYS and not on_pod_network(value, resolve=resolve))
        or not _model_object_ok(key, value)
    ):
        raise SettingRefused("out_of_bounds", key)
    if rules:
        merged = {**defaults(), **(current or {}), key: value}
        if _broken_rules(merged):
            sexes = _voice_sexes(merged)
            why = sexes.get(key) or next(iter(sexes.values()), "")
            raise SettingRefused("out_of_bounds", key, message_tr=why)
        # With an allow list set, saving a model name off it is refused (add the name first). Narrowing the
        # list below the name in use is allowed: the service then refuses to call it ("Model izinli değil").
        allowed = merged["model.allowed_names"]
        if key == "model.name" and value and allowed and value not in allowed:
            raise SettingRefused("model_not_allowed", key)
    return value


# --- who answers in a paediatric visit (RB-47) --------------------------------------------------------


def child_settings(values: Mapping[str, Any]) -> dict[str, Any]:
    """The ``child.*`` settings as the booth service uses them (owner decision 75). Off by default in
    every profile: nothing of a session changes until ``child.mode_enabled`` is switched on."""
    return {
        "enabled": bool(values["child.mode_enabled"]),
        "min_age": int(values["child.min_age"]),
        "playful_max_age": int(values["child.playful_max_age"]),
        "confirm_with_parent": bool(values["child.confirm_with_parent"]),
        "voice_rate": float(values["child.voice_rate"]),
    }


# --- what the booth screen reads ----------------------------------------------------------------------


def presentation(values: Mapping[str, Any]) -> dict[str, Any]:
    """The host, colleague, voice, mascot, pen-sound, view and celebration settings as the booth uses them.

    A line that introduces the colleague is left out while the colleague has no name or is switched off,
    so the host never speaks a sentence with a gap in it."""
    name = str(values["colleague.name"]).strip()
    mode = values["colleague.mode"]
    with_colleague = bool(name) and mode != "off"
    intro = [
        line.replace(COLLEAGUE_PLACEHOLDER, name)
        for line in values["host.intro_lines"]
        if with_colleague or COLLEAGUE_PLACEHOLDER not in line
    ]

    def group(prefix: str) -> dict[str, Any]:
        return {
            k.split(".", 1)[1]: _copy(values[k]) for k in sorted(BOOTH_KEYS) if k.startswith(prefix + ".")
        }

    def own(line: str, fallback: str, lang: str) -> str:
        found = HOST_LINE_TRANSLATIONS.get(line.strip()) or HOST_LINE_TRANSLATIONS[fallback]
        return found[lang].replace(COLLEAGUE_PLACEHOLDER, name)

    # The same lines in each other booth language: the patient hears the host in their own language.
    languages = {
        lang: {
            "intro_lines": [
                HOST_LINE_TRANSLATIONS[line.strip()][lang].replace(COLLEAGUE_PLACEHOLDER, name)
                for line in values["host.intro_lines"]
                if line.strip() in HOST_LINE_TRANSLATIONS
                and (with_colleague or COLLEAGUE_PLACEHOLDER not in line)
            ],
            "handover_line": own(values["colleague.handover_line"], _HANDOVER_TR, lang),
            "return_line": own(values["colleague.return_line"], _RETURN_TR, lang),
        }
        for lang in ("en", "ar", "ru")
    }
    return {
        "host": {"intro_lines": intro},
        "languages": languages,
        "colleague": group("colleague")
        | {
            "handover_line": values["colleague.handover_line"].replace(COLLEAGUE_PLACEHOLDER, name),
            "return_line": values["colleague.return_line"].replace(COLLEAGUE_PLACEHOLDER, name),
        },
        "voice": group("voice"),
        # Owner decisions 103, 104: the off-screen character's name for the caption.
        "vela": group("vela"),
        "mascot": group("mascot"),
        "pen_sound": group("pen_sound"),
        "ui": group("ui"),
        "celebrations": group("celebrations"),
        "stage": group("stage"),
        # Whether the booth offers research capture (owner decision 86 item 5); the switch itself.
        "research": {"enabled": bool(values["research.enabled"])},
        # RB-57: whether the stage view shows the "report a problem" control.
        "reports": group("reports"),
        # RB-67: the booth's timers, the read-back's fewer taps and the option tiles' icons.
        "booth": group("booth"),
        "readback": group("readback"),
        "options": group("options"),
        # The hearing hint and lines of the stage view (signed, owner decision 162: on at install).
        "hearing": group("hearing"),
    }
