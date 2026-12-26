"""Service settings, from ``ONVIZIT_*`` environment variables and, below them, one optional file
(``ONVIZIT_CONFIG_FILE``, see :mod:`onvizit_api.config_file`)."""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from onvizit_api.config_file import ConfigFileSource
from onvizit_api.keyfiles import read_kek, read_signing_seed
from onvizit_api.tsa import TsaConfig

NON_PRODUCTION = frozenset({"test", "dev"})
#: Dev convenience only (user and password ``onvizit`` on localhost); refused in staging and production.
DEV_DATABASE_URL = "postgresql+asyncpg://onvizit:onvizit@localhost:5432/onvizit"
#: Owner decision 69: on the pod research recordings are kept for 10 years. The same number is the default
#: of the runtime setting ``research.retention_days``; a test keeps the two equal.
ONPREM_RESEARCH_RETENTION_DAYS = 3650
#: Site test 2026-12-22: the on-site note lane answers in ~15 s at p95 and 3 of 9 visits fell back to the
#: template at 12 s. The on-prem wait for the note and story texts; the cloud default stays 12 s.
ONPREM_PREVISIT_TEXT_DEADLINE_S = 20.0
#: On-site request (one booth per site): on the pod a kiosk may look up 300 appointments an hour, so the
#: owner never meets "çok fazla deneme"; the 5 a minute per kiosk (T.C. enumeration bursts) and the 120 a
#: minute for every kiosk together stay. The same number is the default of the runtime setting
#: ``lookup.rate_per_kiosk_per_hour``; a test keeps the two equal. The cloud default stays 60.
ONPREM_LOOKUP_RATE_PER_KIOSK_PER_HOUR = 300
# Internal callers and the role each token grants.
CALLER_ROLES = {
    "patient-web": "booth",
    "booth_bff": "booth",
    "metrics": "ops",
    "inference": "inference",
}


class Settings(BaseSettings):
    # hide_input_in_errors: a start-up validation error never prints the settings (tokens, paths) it saw.
    model_config = SettingsConfigDict(env_prefix="ONVIZIT_", extra="ignore", hide_input_in_errors=True)

    env: Literal["test", "dev", "staging", "production"] = "dev"
    # Runtime profile (ONVIZIT_DEPLOYMENT). ``cloud``: the compose/Kubernetes stack with Keycloak, OpenBao
    # and an S3 store. ``onprem``: one machine with PostgreSQL and nothing else: keys from owner-only
    # key files, recordings and research files as sealed files in a folder, no outbound calls for
    # secrets or identity administration. ``onprem`` picks ``vault_backend=local`` and
    # ``storage_backend=filesystem`` and refuses the dropped services.
    deployment: Literal["cloud", "onprem"] = "cloud"
    version: str = "0.1.0"
    commit: str | None = None
    # Paid cloud voice and video generation (the cloud providers) from the admin panel (ONVIZIT_PAID_MEDIA).
    # Unset: allowed in the cloud profile, refused on-prem (owner rule: the pod buys nothing; on-site P0).
    # ``true`` allows it on a pod on purpose, ``false`` refuses it anywhere.
    paid_media: bool | None = None

    # ``postgresql://`` and ``postgres://`` connection strings are accepted and run on asyncpg.
    database_url: str = DEV_DATABASE_URL
    # Password for a connection string that carries none (ONVIZIT_DATABASE_PASSWORD), so the string can
    # sit in the configuration file and the password in the owner-only secrets file.
    database_password: str = ""
    db_pool: Literal["queue", "null"] = "queue"
    packs_dir: str = "content/packs"
    # RB-22: the signed open prompts and ask-direct list (content/overlays/open_prompts_tr.yaml). On by
    # default (owner decision 99); false: the signed pack opening and the engine's own direct-ask items.
    open_prompts: bool = True
    # Booth assistant phrases; empty means content/phrases beside packs_dir.
    phrases_dir: str = ""
    # Patient languages offered (tr always). Non-tr needs complete translations of every pack.
    booth_languages: str = "tr"
    # Serve AI-draft (unsigned) translations. Refused in production.
    allow_unreviewed_translations: bool = False
    # content/clips/manifest.json: when set, a clip URL is given only for rendered clips; otherwise the
    # booth uses on-demand TTS. Empty: Turkish clips are assumed rendered, other languages are not.
    clips_manifest: str = ""
    # Signed narrative limits (content/interview/narrative.yaml); empty means content/interview beside
    # packs_dir. No file, or unsigned values in production: a single-turn narrative.
    narrative_policy: str = ""

    inference_url: str = "http://inference:8000"
    inference_token: str = ""
    # Inbound service-to-service auth, one token per caller: "inference=…,metrics=…,patient-web=…".
    # The caller (and so its role) is bound to the token; no self-asserted role header is trusted.
    internal_tokens: str = ""
    # Legacy single shared token: test/dev only, and only when ONVIZIT_INTERNAL_TOKENS is not set.
    internal_token: str = ""
    rank_deadline_ms: int = 800
    # Background rank plan (ONVIZIT_RANK_PLANNER=on|off, default off): the hypothesis-driven plan runs
    # after each step with its own deadline; question time then picks from it without a model call.
    rank_planner: bool = False
    rank_plan_deadline_ms: int = Field(default=15000, ge=1000, le=30000)
    # Sim review r31 F1 (ONVIZIT_REPLY_EXTRACTION): ``auto`` = an answer waits for the model's reading of
    # its words only when they name a red flag; words the rules read in full get no model call, any other
    # free text is read after the answer is stored. ``always`` = every reply waits (the earlier behaviour).
    reply_extraction: Literal["auto", "always"] = "auto"
    # Booth latency (ONVIZIT_PREFETCH): ``on`` = while the patient reads a screen, the lane calls of its
    # likely answers ("that's all" after the story, "no"/"yes" to the last question, "confirm all" at the
    # end check) are made ahead at background priority and taken by the answer only when its call is
    # exactly the same (prefetch.py); ``off`` = every call is made when the answer comes (as before).
    prefetch: Literal["on", "off"] = "on"
    prefetch_max_inflight: int = Field(default=4, ge=1, le=64)
    # How the story is read (owner decision 159, 2026-12-23): every story turn waits for the model's reading
    # before the booth goes on, so a red flag only the model reads in the story is asked before any other
    # question; the wait ends at the extraction lane's deadline (``model.timeout_ms.extraction`` + 3 s), then
    # the booth goes on with the rules' reading and the model reads the turn in the background. The other
    # mode (a turn the rules see no red flag in is read while the booth goes on) is the admin setting
    # ``model.story_reading`` = ``background``, never the default; there is no environment switch for it.
    # The longest a request waits for a background reading (words the rules see a red flag in; the end of
    # the questions) before the booth goes on with the rules' reading (ONVIZIT_NARRATIVE_WAIT_S).
    narrative_wait_s: float = Field(default=8.0, ge=0.0, le=60.0)
    # Booth latency (ONVIZIT_SERVER_TIMING): the ``Server-Timing`` header on booth routes (durations by cause,
    # step_timing.py), read by ``onvizitctl latency-sim``.
    server_timing: bool = True
    # Decision model (ONVIZIT_DECISION_MODEL=on|off, default off; on in compose and tests): a
    # deterministic Bayesian question selector over the signed tables of content/decision (empty
    # ONVIZIT_DECISION_DIR means content/decision beside packs_dir). It orders questions after red
    # flags and urgent mentions and before the rank planner, the live ranker and static order.
    decision_model: bool = False
    decision_dir: str = ""
    # DDx scorer (ONVIZIT_DDX_SCORER=on|off, default on; pack revision 11): the signed weights of
    # content/ddx/weights.yaml (empty ONVIZIT_DDX_WEIGHTS means content/ddx beside packs_dir) keep a
    # hidden differential per chief complaint from confirmed answers and pick the next targeted
    # question from every eligible item after red flags. Nothing derived from it is ever shown, returned,
    # logged or measured; the session records only the model and the weights' sha256 with each pick.
    ddx_scorer: bool = True
    ddx_weights: str = ""
    # Early told checks (ONVIZIT_DDX_TOLD_CHECKS=on|off, default off): the scorer may put a told fact it
    # needs to the patient at once instead of at the end check. Off by default since lean confirm (#99):
    # told facts are checked inline only where they feed a red flag; the rest wait for the end check.
    ddx_told_checks: bool = False
    # Pharmacist-signed medicine and condition lexicons (content/lexicon, not packs); empty means
    # content/lexicon beside packs_dir. Missing or invalid: list answers carry no parsed entries.
    lexicon_dir: str = ""
    # The fixed wording of the previous-visit context questions (ONVIZIT_CONTEXT_FRAMES; RB-46). Empty:
    # ``context_questions_tr.yaml`` in the phrases folder. No file, or a draft in production: no context
    # question is asked.
    context_frames: str = ""
    # How long the background context-question lane may take; nobody waits for it.
    context_questions_deadline_ms: int = 20000
    # Medicine clarification (ONVIZIT_MED_CLARIFY=on|off): a medicine name the lexicon does not hit
    # exactly is offered as lexicon names to pick and checked against what the patient says it is for,
    # with a few narrowing questions (content/lexicon/medicine_checks_tr.yaml, patient-web medClarify).
    # Signed 2026-12-12 (content/packs/SIGNOFF.md, "Medicine clarification — revision 11"): on by default.
    med_clarify: bool = True
    # Site questions (ONVIZIT_SITE_ASK=on|off, default off): a complaint still without a body site when
    # the questions start is asked "where" first (the pack's signed location item when it can take it,
    # else a body-site choice question), an ambiguous site word ("kalçam", "arkam", "midem") is settled
    # with options, and a "Diğer" site fact shows the site's neutral label. The question wording
    # (apps/patient-web i18n ``siteAsk``) is signed (revision 15, sign-off item 34); the body-site labels
    # (content/lexicon/body_sites_tr.yaml) are still a draft. The switch stays a deployment choice
    # because it changes every session's flow.
    # Off: the site is still never assumed and a site said later is still attached.
    site_ask: bool = False
    # Admin media banners (ONVIZIT_MEDIA_BANNERS=on|off, default off; owner decision of 2026-12-25 for
    # v1.0.0): the Medya tab's "missing lip-sync videos" (en/ar/ru) and "raise video quality" banners and
    # their request exports (onvizit_api.clip_kit.media_gaps). Off until the owner signs their wording.
    media_banners: bool = False
    # What media is being made now (ONVIZIT_MEDIA_MAKING=tr_urgent|none, default tr_urgent; owner request of
    # 2026-12-24): the Medya tab's "pending media" banner says so above the counts of what waits. tr_urgent:
    # only the urgent Turkish media is being made, so the en/ar/ru line videos and the quality re-renders
    # wait. none: the banner lists what waits without that sentence. The counts are never set here: they come
    # from the catalogue and the media manifest (onvizit_api.clip_kit.media_gaps).
    media_making: Literal["tr_urgent", "none"] = "tr_urgent"
    # Sim review r27 N12 (owner decisions of 2026-12-21: option b; signed and switched on, decision 120;
    # ONVIZIT_SEVERITY_READBACK=on|off, default on): after a told verbal severity the 0-10 question is asked
    # with a read-back line that confirms it and asks for the number (content/overlays/
    # severity_readback_tr.yaml; used only while its words match the signed hash). Empty path: that file
    # beside packs_dir.
    severity_readback: bool = True
    severity_readback_path: str = ""
    # Sim review r10 M2: a red flag asked again after the patient denied its premise ("Bel ağrınızla
    # birlikte …" → "belim ağrımıyor") shows its answer as "Hayır (hasta bel ağrısı olmadığını belirtti)"
    # on the Turkish summary and the staff summary (staff_view.PREMISE_NOTE_TR). Signed 2026-12-14
    # (content/packs/SIGNOFF.md revision 15, sign-off item 32): on by default.
    premise_note: bool = True
    # GPU readiness gate: the booth waits at the opening narrative while the on-demand GPU warms up,
    # at most ONVIZIT_AI_MAX_WAIT_S seconds (0 turns the wait off), then goes on with the deterministic
    # fallback; the story turns are read by the model once the GPU is ready. 90 s: a patient never
    # stands at a stalled story for minutes (sim review r6, R6-M1: a 15-minute warm-up at 900 s).
    ai_max_wait_s: int = Field(default=90, ge=0, le=3600)
    # Seconds a GPU status is reused (polling booths do not hammer inference) and between two warm
    # requests from this process; the ETA shown before the controller reports one.
    ai_status_cache_s: float = Field(default=5.0, ge=0.0, le=60.0)
    ai_warm_interval_s: float = Field(default=30.0, ge=0.0, le=600.0)
    ai_typical_eta_s: int = Field(default=510, ge=0, le=3600)
    # Site P0 2026-12-22 (a long complaint ended in ``no_body``: the booth stops waiting after 30 s): the most
    # seconds one request waits for the extraction model (ONVIZIT_EXTRACT_REQUEST_DEADLINE_S; 0: the lane's
    # own timeout). Past it the request goes on with the rules' reading and the turn is read again later.
    extract_request_deadline_s: float = Field(default=18.0, ge=0.0, le=120.0)
    # Site P0 2026-12-22 (two kiosks queueing on one model server): the most extraction calls this api
    # process has on the model server at once (ONVIZIT_EXTRACT_MAX_CONCURRENT; 0: no cap), first come, first
    # served; the wait counts against the deadline above. One visit never has two calls at once.
    extract_max_concurrent: int = Field(default=2, ge=0, le=64)
    lane_timeout_ms: int = 8000
    # Site retest 2026-12-22 (finding 5: 36 extraction calls of up to 13.7 s in one visit): the model reads
    # at most this many question-phase replies per visit (ONVIZIT_EXTRACT_MAX_REPLY_READS; 0: none, the
    # rules read them all). A bare yes, no, "bilmiyorum" or number is never sent, nor the same words twice;
    # a story turn is read at the time and, once, again (the late read), never more.
    extract_max_reply_reads: int = Field(default=8, ge=0, le=200)

    vault_backend: Literal["openbao", "local"] = "openbao"
    openbao_addr: str = "http://openbao:8200"
    openbao_token: str = ""
    # File openbao-init / openbao-unsealer write the service token to (compose: the read-only token
    # volume). Re-read when OpenBao answers 403, so a re-issued token reaches the running process.
    openbao_token_file: str = ""
    # The token is periodic (72 h, infra/openbao/init.sh): renew-self at start, every interval
    # (+/-10 % jitter), and after a failure again after the retry interval. Readiness (lookup-self)
    # is cached for openbao_check_cache_s.
    openbao_renew_interval_s: float = Field(default=12 * 3600, ge=60, le=24 * 3600)
    openbao_retry_interval_s: float = Field(default=300, ge=5, le=3600)
    openbao_check_cache_s: float = Field(default=60, ge=0, le=600)
    openbao_transit_mount: str = "transit"
    # KV v2 mount holding provider API keys (infra/openbao/init.sh: secret/onvizit/<provider>).
    openbao_kv_mount: str = "secret"
    openbao_pii_key: str = "onvizit-pii"
    openbao_sign_key: str = "onvizit-signing"
    # Transit key for the keyed withdrawal-code hashes (HMAC, always key version 1; G6).
    openbao_code_hmac_key: str = "withdrawal-codes"
    local_kek_b64: str = ""
    local_signing_key_b64: str = ""
    # Key files for the local backend: 32 bytes (raw or base64) and an Ed25519 key (PKCS#8 PEM or the
    # 32-byte seed). Outside test/dev each must be a regular file owned by the service user with mode
    # 0400 or 0600. The on-prem profile requires them outside test/dev; the base64 forms above stay
    # test/dev only.
    local_kek_file: str = ""
    local_signing_key_file: str = ""

    storage_backend: Literal["s3", "filesystem"] = "s3"
    storage_bucket: str = "onvizit-recordings"
    storage_root: str = "/var/lib/onvizit/objects"
    # Seal every object in the folder with the envelope code (ONVIZIT_STORAGE_ENCRYPT). Unset: on in the
    # on-prem profile, off for the plain test/dev folder. On-prem outside test/dev refuses ``false``.
    storage_encrypt: bool | None = None
    s3_endpoint_url: str | None = None

    oidc_booth_issuer: str = "http://keycloak:8080/realms/booth"
    oidc_ops_issuer: str = "http://keycloak:8080/realms/ops"
    oidc_staff_issuer: str = "http://keycloak:8080/realms/staff"
    # Every realm issues tokens with this audience (infra/keycloak/README.md).
    oidc_audience: str | None = "onvizit-api"
    ops_inactivity_days: int = 60
    # Custom token claim carrying the WebAuthn credential id; empty (stock Keycloak) means resolve it
    # server-side through the Keycloak admin API with the service-account client below.
    oidc_credential_claim: str = ""
    keycloak_admin_client_id: str = ""
    # Base URL for the admin client's token and /admin calls: the Keycloak service on the internal
    # network. The realm still comes from the ops issuer, whose public host does not route /admin.
    keycloak_admin_url: str = "http://keycloak:8080"
    keycloak_admin_client_secret: str = ""
    ops_required_acr: str = "webauthn"
    ops_required_amr: str = "hwk"
    jwks_ttl_s: int = 300

    # Local admin login (on-prem profile only; the cloud profile keeps its identity server).
    # ONVIZIT_ACCESS_SCHEME mirrors ``access.scheme``: how the gateways serve the two panels. Over ``http``
    # the admin and device cookies cannot be ``Secure`` (so they drop the ``__Host-`` prefix) and the
    # admin panel shows a standing warning that the password crosses the network unencrypted.
    access_scheme: Literal["https", "http"] = "https"
    # ONVIZIT_ACCESS_LINKS_FILE: the access links of every pod address, written by the installer
    # (``onvizitctl ports assign``); the admin panel's Erişim page shows them.
    access_links_file: str = ""
    # ONVIZIT_POD_BOOTSTRAP_FILE / ONVIZIT_POD_HEALTH_FILE: the pod's bootstrap file and where the last
    # `onvizitctl health` report is kept (var/run/health.json); the api renews it every 15 minutes and the
    # admin panel shows its warnings (onvizit_api.pod_health). Empty: no pod health (the cloud).
    pod_bootstrap_file: str = ""
    pod_health_file: str = ""
    # ONVIZIT_JOB_STATE_DIR: where each retention round leaves its last run (var/run/jobs/<job>.json,
    # onvizit_obs.jobruns) for the ``retention.*`` checks of `onvizitctl health`. Empty: not recorded.
    job_state_dir: str = ""
    # ONVIZIT_LOG_LEVELS: ``logger=LEVEL`` pairs for the application's loggers (onvizit_api.logs); on the pod
    # ``[logging] levels`` of the bootstrap file (``onvizitctl log-level``).
    log_levels: str = "onvizit=INFO"
    admin_idle_minutes: int = Field(default=30, ge=1, le=240)
    admin_session_hours: int = Field(default=8, ge=1, le=24)
    # ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S mirrors ``auth.totp_clock_offset_s`` of the bootstrap file: seconds
    # added to this machine's clock when a one-time code is checked, for a server whose clock is behind and
    # has no time server yet. Set by root with ``onvizitctl auth clock-offset``; never by the panel. The
    # accepted window stays one step either side.
    admin_totp_clock_offset_s: int = Field(default=0, ge=-3600, le=3600)
    # ONVIZIT_ADMIN_CLOCK_PROBE_FILE: where ``onvizitctl auth clock-offset --from-browser`` leaves its
    # one-time token and reads back the browser's time (``var/run/clock-probe.json``). Empty: no probe.
    admin_clock_probe_file: str = ""
    # ONVIZIT_BACKUP_DIR: the scheduled database backups of ``onvizitctl`` (``var/backups``) and its
    # ``last.json``; the admin panel's backup view reads the last round from it and ``backup.copy_to`` may
    # not point into it (owner decision 186). Empty: no backup view (the cloud profile).
    backup_dir: str = ""
    # ONVIZIT_ADMIN_NTP_HOST mirrors ``auth.ntp_host`` of the bootstrap file: the hospital's time server
    # (``host`` or ``host:port``, SNTP over UDP; or ``https://<host>[:port]``, whose ``Date`` header is read
    # where UDP 123 is closed, such as the appointment service's address). Set: the offset for one-time
    # codes is measured from it at start and every ``admin_ntp_refresh_s`` seconds, and replaces the one
    # above when the two differ by more than 5 s (bounded to ±3600 s, logged and audited). Empty: none.
    admin_ntp_host: str = ""
    admin_ntp_refresh_s: int = Field(default=3600, ge=60, le=86400)
    # Extra origins allowed to post to /admin/v1 (comma separated ``scheme://host[:port]``). Empty: only
    # the address the request itself was sent to, which is what a panel opened by IP and port needs.
    admin_allowed_origins: str = ""
    # ONVIZIT_NETWORK_ALLOWED_HOSTS mirrors ``[network] allowed_hosts`` of the bootstrap file (comma separated
    # exact host names). Empty: an endpoint address (``*.url``) may name any host that resolves to the pod
    # network only. Set: only these names, which may also resolve to link-local addresses (onvizit_obs.onnet).
    network_allowed_hosts: str = ""
    # Two-person approval of sensitive admin actions (ONVIZIT_TWO_PERSON_APPROVAL). Unset: required in the
    # cloud profile, off on the pod, where there may be one administrator. The cloud profile ignores false.
    two_person_approval: bool | None = None
    # Booth device tokens (ONVIZIT_BOOTH_REQUIRE_DEVICE_TOKEN, ``booth.require_device_token``). Off: the
    # printed booth link works as soon as it is opened, and a kiosk is told apart by its source address.
    # On: booth routes answer only to a kiosk enrolled with a token from ``onvizit-admin device-add``.
    booth_require_device_token: bool = False

    # Appointment lookup (docs/contracts/onprem-v1.md sections 5 and 8). ``http`` posts to
    # ONVIZIT_APPOINTMENTS_URL, an address on the pod or the hospital network (example:
    # http://127.0.0.1:8090/v1/appointments/lookup). ``fake`` names the in-process test double, which only
    # tests put in place: in a running service it means "no service is set", every lookup answers "no
    # result" and staff-started sessions keep working. Naming ``fake`` explicitly on the pod in production
    # is refused.
    appointments_adapter: Literal["fake", "http"] = "fake"
    appointments_url: str = ""
    appointments_timeout_ms: int = Field(default=5000, ge=500, le=30000)
    # Canonical field path → the service's own path, as JSON (``{"patient.first_name": "hasta.ad"}``);
    # see onvizit_api.appointments.CANONICAL_FIELDS. Empty: the service answers in canonical form.
    appointments_field_map: dict[str, str] = Field(default_factory=dict)
    # Bearer key of the appointment service (a secret: environment or the owner-only secrets file).
    appointments_api_key: str = ""
    # Seconds a lookup result is kept for the verification screen, and the abuse limits of
    # POST /booth/lookup: per kiosk per minute and per hour, and every kiosk together per minute.
    lookup_ticket_ttl_s: int = Field(default=600, ge=60, le=3600)
    lookup_rate_per_kiosk_per_min: int = Field(default=5, ge=1, le=60)
    lookup_rate_per_kiosk_per_hour: int = Field(default=60, ge=1, le=1000)
    lookup_rate_global_per_min: int = Field(default=120, ge=1, le=10000)

    cookie_secure: bool = True
    resume_days: int = 7
    idle_minutes: int = 10
    # RED core (owner instruction 2026-12-12): after a RED the patient answers a few core questions
    # while staff come; after this many seconds the API ends the core (``red_core_ended`` time_limit).
    red_core_time_cap_s: int = 120
    four_eyes_minutes: int = 15
    research_enabled: bool = False
    ethics_approval_ref: str | None = None
    # Days an anonymised research record is kept (ONVIZIT_RESEARCH_RETENTION_DAYS), as set by the ethics
    # committee approval. Unset: no due date is computed and nothing is purged; the ops "Araştırma"
    # screen says the retention period is not set. Expired records are deleted at session creation.
    # The on-prem profile uses ONPREM_RESEARCH_RETENTION_DAYS when the variable is not given.
    research_retention_days: int | None = Field(default=None, ge=1, le=36500)
    # Days a pre-visit row is kept after its visit date (ONVIZIT_PREVISIT_RETENTION_DAYS; the contract's
    # ``previsit.retention_days``). Unset: rows are kept, as the owner asked, and nothing is removed. Set:
    # ``onvizit-admin previsit retention`` blanks the older rows the way an erasure does.
    previsit_retention_days: int | None = Field(default=None, ge=30, le=36500)
    # The signed form maps the pre-visit row is built with (ONVIZIT_FORMS_DIR). Empty: content/forms
    # beside packs_dir.
    forms_dir: str = ""
    # How long the end of an interview waits for the model-written doctor note and patient story
    # (ONVIZIT_PREVISIT_TEXT_DEADLINE_S) before both are the signed template texts. The patient is
    # never kept waiting longer than this for their story. The on-prem profile uses
    # ONPREM_PREVISIT_TEXT_DEADLINE_S when it is not given (the site's note lane answers in ~15 s at p95).
    previsit_text_deadline_s: float = Field(default=12.0, ge=0.1, le=120.0)
    # Booth latency (ONVIZIT_PREVISIT_TEXTS): ``background`` = once the questions and the end check are done,
    # the note and the story are made in the background while the closing screens go on (the story's
    # read-back shows its preparing view until they are in), then the row is written; both within
    # ``previsit_text_deadline_s`` of the end check, as before. ``wait`` = the request that ends them waits
    # for them (the earlier behaviour).
    previsit_texts: Literal["background", "wait"] = "background"
    # How often the api writes again the pre-visit rows whose write failed
    # (ONVIZIT_PREVISIT_RETRY_INTERVAL_S); 0 switches the loop off (tests drive it by hand).
    previsit_retry_interval_s: float = Field(default=30.0, ge=0.0, le=3600.0)
    # Site N7: visits completed while the model did not answer get its note and story once it is back:
    # a round every interval (0 = off), at most per_round visits a round, one after the other.
    previsit_backfill_interval_s: float = Field(default=60.0, ge=0.0, le=3600.0)
    previsit_backfill_per_round: int = Field(default=3, ge=1, le=50)
    # Most research records one batch download may hold (ONVIZIT_RESEARCH_BATCH_MAX_RECORDS). A larger
    # selection is refused with a message that says the limit; the operator narrows the date range.
    research_batch_max_records: int = Field(default=200, ge=1, le=5000)
    # The admin panel's read-only SQL explorer (onvizit_api.sql_explorer): the most rows one query returns
    # (ONVIZIT_SQL_EXPLORER_ROW_LIMIT; a query may ask for fewer) and how long it may run
    # (ONVIZIT_SQL_EXPLORER_TIMEOUT_S, the transaction's statement_timeout).
    sql_explorer_row_limit: int = Field(default=1000, ge=1, le=10000)
    sql_explorer_timeout_s: float = Field(default=10.0, ge=0.1, le=60.0)
    # The explorer's own database login (NOINHERIT, member of onvizit_readonly only), on its own pool: the
    # main login's privileges are out of its reach whatever the query does. The installer and
    # ``onvizitctl db init-local`` make it and keep its password in the secrets file
    # (ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD). Without a password the explorer answers "unavailable".
    sql_explorer_database_user: str = "onvizit_explorer_login"
    sql_explorer_database_password: str = ""

    @property
    def sql_explorer_database_url(self) -> str | None:
        """The main connection string with the explorer's login and password, or None."""
        if not self.sql_explorer_database_password:
            return None
        from sqlalchemy.engine import make_url

        url = make_url(self.database_url).set(
            username=self.sql_explorer_database_user, password=self.sql_explorer_database_password
        )
        return url.render_as_string(hide_password=False)

    # ICD code tables in the admin panel (ONVIZIT_ICD_CODES_DIR): the directory that holds the committed
    # WHO ICD-11 list (``who-icd11-mms-2026-01``) and the side list (``side``). Empty: the checkout's
    # ``knowledge/codes``. Without the list there is no built-in table set.
    icd_codes_dir: str = ""
    # Largest file one ICD upload may be (ONVIZIT_ICD_UPLOAD_MAX_BYTES); the importer's own bound is 64 MiB.
    icd_upload_max_bytes: int = Field(default=64 << 20, ge=1 << 10, le=64 << 20)
    # Years a signed care record is kept (ONVIZIT_RECORD_RETENTION_YEARS), as set by the hospital's
    # retention and destruction policy. Shown to staff as the record's due date; signed documents and
    # the consent ledger are append-only, so destruction is a manual, recorded procedure.
    record_retention_years: int | None = Field(default=None, ge=1, le=100)
    # Daily audit chain-head checkpoints (onvizit_api.checkpoints): how often the api checks that today's
    # checkpoint exists (and time-stamps pending ones). 0 turns the job off (tests).
    audit_checkpoint_interval_s: float = Field(default=3600, ge=0, le=24 * 3600)
    # The admin panel's monitoring (onvizit_api.metric_rollup): how often the per-minute rollups and the
    # recent endpoint calls are written (0 turns the writer off), how long rollups are kept, and the most
    # recent calls kept (besides their 7 days).
    metrics_rollup_interval_s: float = Field(default=60.0, ge=0.0, le=600.0)
    metrics_retention_days: int = Field(default=90, ge=1, le=3660)
    endpoint_calls_max_rows: int = Field(default=200_000, ge=1000, le=5_000_000)
    # RFC 3161 time-stamp authority for the checkpoints: a qualified provider (a Turkish ESHS authorised
    # by BTK). Empty: time-stamping is off ("not configured"). Basic-auth credentials, when the provider
    # uses them, come from OpenBao secret/onvizit/tsa through the container shim, never from .env.
    tsa_url: str = ""
    tsa_username: str = ""
    tsa_password: str = ""
    tsa_timeout_s: float = Field(default=20.0, ge=1.0, le=120.0)
    max_audio_bytes: int = Field(default=20 * 1024 * 1024)
    max_signature_bytes: int = Field(default=512 * 1024)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Unchanged order, plus the configuration file last: the environment always wins over it.
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            file_secret_settings,
            ConfigFileSource(settings_cls),
        )

    @model_validator(mode="after")
    def _local_keys_only_outside_production(self) -> Settings:
        callers = self.internal_callers  # validates the format and caller names
        if self.database_url == DEV_DATABASE_URL and self.env not in NON_PRODUCTION:
            raise ValueError("the built-in dev ONVIZIT_DATABASE_URL is only allowed in test/dev")
        self.database_url = _asyncpg_url(self.database_url, self.database_password)
        if self.internal_token and not callers and self.env not in NON_PRODUCTION:
            raise ValueError(
                "a shared internal token is only allowed in test/dev; set ONVIZIT_INTERNAL_TOKENS"
            )
        self._appointment_service()
        if self.deployment == "onprem":
            self._onprem_profile()
        elif self.vault_backend == "local" and self.env not in NON_PRODUCTION:
            raise ValueError("local key material is only allowed in test/dev")
        elif self.storage_backend == "filesystem" and self.env not in NON_PRODUCTION:
            raise ValueError("filesystem storage is only allowed in test/dev")
        if self.tsa_url and not self.tsa_url.startswith(("https://", "http://")):
            raise ValueError("ONVIZIT_TSA_URL must be an http(s) URL")
        if self.tsa_username and self.tsa_url.startswith("http://") and self.env not in NON_PRODUCTION:
            raise ValueError("time-stamp authority credentials are only sent over https")
        if self.allow_unreviewed_translations and self.env == "production":
            raise ValueError("ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS is refused in production")
        from onvizit_api.languages import configured

        configured(self.booth_languages)  # unknown codes fail startup
        return self

    def _appointment_service(self) -> None:
        from onvizit_api.appointments import validate_field_map, validate_url

        self.appointments_field_map = validate_field_map(self.appointments_field_map)
        if self.appointments_url:
            validate_url(self.appointments_url)
        if self.appointments_adapter == "http" and not self.appointments_url:
            raise ValueError("ONVIZIT_APPOINTMENTS_ADAPTER=http needs ONVIZIT_APPOINTMENTS_URL")
        if (
            self.appointments_adapter == "fake"
            and "appointments_adapter" in self.model_fields_set
            and self.deployment == "onprem"
            and self.env not in NON_PRODUCTION
        ):
            raise ValueError(
                "the fake appointment adapter is a test double: set ONVIZIT_APPOINTMENTS_ADAPTER=http and "
                "ONVIZIT_APPOINTMENTS_URL, or leave the adapter unset until the service is handed over"
            )

    @property
    def paid_media_allowed(self) -> bool:
        """Whether a quote or a job may go to a paid cloud media provider (see ``paid_media``)."""
        return self.paid_media if self.paid_media is not None else self.deployment != "onprem"

    def _onprem_profile(self) -> None:
        """Pick the on-prem backends and refuse what the profile drops. Outside test/dev: key files only."""
        given = self.model_fields_set
        if "vault_backend" not in given:
            self.vault_backend = "local"
        if "storage_backend" not in given:
            self.storage_backend = "filesystem"
        if "research_retention_days" not in given:
            self.research_retention_days = ONPREM_RESEARCH_RETENTION_DAYS
        if "previsit_text_deadline_s" not in given:
            self.previsit_text_deadline_s = ONPREM_PREVISIT_TEXT_DEADLINE_S
        if "lookup_rate_per_kiosk_per_hour" not in given:
            self.lookup_rate_per_kiosk_per_hour = ONPREM_LOOKUP_RATE_PER_KIOSK_PER_HOUR
        if not self.oidc_credential_claim:
            # No identity-server admin API to ask: the token itself must carry the credential id.
            self.oidc_credential_claim = "cred_id"
        # Local accounts sign in with a password and a one-time code, not a hardware key.
        if "ops_required_acr" not in given:
            self.ops_required_acr = "local-2fa"
        if "ops_required_amr" not in given:
            self.ops_required_amr = "otp"
        if self.vault_backend != "local":
            raise ValueError("the on-prem profile has no secrets server: ONVIZIT_VAULT_BACKEND must be local")
        if self.storage_backend != "filesystem":
            raise ValueError(
                "the on-prem profile has no object store: ONVIZIT_STORAGE_BACKEND must be filesystem"
            )
        if self.keycloak_admin_client_id:
            raise ValueError(
                "the on-prem profile has no identity-server admin API: "
                "leave ONVIZIT_KEYCLOAK_ADMIN_CLIENT_ID empty"
            )
        if self.env in NON_PRODUCTION:
            return
        if self.local_kek_b64 or self.local_signing_key_b64:
            raise ValueError(
                "on-prem key material comes from key files, not from the environment: set "
                "ONVIZIT_LOCAL_KEK_FILE and ONVIZIT_LOCAL_SIGNING_KEY_FILE"
            )
        if not self.local_kek_file or not self.local_signing_key_file:
            raise ValueError(
                "the on-prem profile needs key files: set ONVIZIT_LOCAL_KEK_FILE and "
                "ONVIZIT_LOCAL_SIGNING_KEY_FILE"
            )
        if not self.storage_encrypted:
            raise ValueError("the on-prem profile must encrypt stored files (ONVIZIT_STORAGE_ENCRYPT)")
        # Owner, mode and content are checked now, so a wrong key file stops the start, not a request.
        self.local_kek()
        self.local_signing_seed()

    def local_kek(self) -> bytes:
        """The 32-byte key-encryption key of the local backend (key file first, then the test/dev value)."""
        if self.local_kek_file:
            return read_kek(self.local_kek_file, strict=self.env not in NON_PRODUCTION)
        return base64.b64decode(self.local_kek_b64)

    def local_signing_seed(self) -> bytes:
        """The Ed25519 seed of the local signer (key file first, then the test/dev value)."""
        if self.local_signing_key_file:
            return read_signing_seed(self.local_signing_key_file, strict=self.env not in NON_PRODUCTION)
        return base64.b64decode(self.local_signing_key_b64)

    @property
    def storage_encrypted(self) -> bool:
        if self.storage_backend != "filesystem":
            return False
        if self.storage_encrypt is None:
            return self.deployment == "onprem"
        return self.storage_encrypt

    @property
    def two_person_required(self) -> bool:
        """Whether a sensitive admin action needs a second account to approve it."""
        if self.deployment != "onprem":
            return True
        return bool(self.two_person_approval)

    @property
    def local_accounts(self) -> bool:
        """Admin login inside the API (no identity server): the on-prem profile."""
        return self.deployment == "onprem"

    @property
    def internal_callers(self) -> dict[str, str]:
        """token → caller name, from ``ONVIZIT_INTERNAL_TOKENS`` (caller=token pairs, comma separated)."""
        out: dict[str, str] = {}
        for pair in filter(None, (p.strip() for p in self.internal_tokens.split(","))):
            caller, sep, token = pair.partition("=")
            caller, token = caller.strip(), token.strip()
            if not sep or not token or caller not in CALLER_ROLES:
                raise ValueError("ONVIZIT_INTERNAL_TOKENS must be caller=token pairs for known callers")
            if token in out:
                raise ValueError("each internal caller needs its own token")
            out[token] = caller
        return out

    @property
    def issuers(self) -> dict[str, str]:
        return {
            "booth": self.oidc_booth_issuer,
            "ops": self.oidc_ops_issuer,
            "staff": self.oidc_staff_issuer,
        }

    @property
    def tsa(self) -> TsaConfig | None:
        if not self.tsa_url:
            return None
        return TsaConfig(self.tsa_url, self.tsa_username, self.tsa_password, self.tsa_timeout_s)

    @property
    def research_available(self) -> bool:
        return self.research_enabled and bool(self.ethics_approval_ref)


def _asyncpg_url(url: str, password: str) -> str:
    """A plain PostgreSQL connection string on the asyncpg driver, with ``password`` when it has none."""
    for scheme in ("postgresql://", "postgres://"):
        if url.startswith(scheme):
            url = "postgresql+asyncpg://" + url[len(scheme) :]
    if not password:
        return url
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import ArgumentError

    try:
        parsed = make_url(url)
    except ArgumentError:
        raise ValueError("ONVIZIT_DATABASE_URL is not a valid connection string") from None
    if parsed.password is not None:
        return url
    return parsed.set(password=password).render_as_string(hide_password=False)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
