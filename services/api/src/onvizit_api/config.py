"""Service settings, all from ``ONVIZIT_*`` environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from onvizit_api.tsa import TsaConfig

NON_PRODUCTION = frozenset({"test", "dev"})
#: Dev convenience only (user and password ``onvizit`` on localhost); refused in staging and production.
DEV_DATABASE_URL = "postgresql+asyncpg://onvizit:onvizit@localhost:5432/onvizit"
# Internal callers and the role each token grants.
CALLER_ROLES = {
    "patient-web": "booth",
    "booth_bff": "booth",
    "metrics": "ops",
    "inference": "inference",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONVIZIT_", extra="ignore")

    env: Literal["test", "dev", "staging", "production"] = "dev"
    version: str = "0.1.0"
    commit: str | None = None

    database_url: str = DEV_DATABASE_URL
    db_pool: Literal["queue", "null"] = "queue"
    packs_dir: str = "content/packs"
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
    # Medicine clarification (ONVIZIT_MED_CLARIFY=on|off): a medicine name the lexicon does not hit
    # exactly is offered as lexicon names to pick and checked against what the patient says it is for,
    # with a few narrowing questions (content/lexicon/medicine_checks_tr.yaml, patient-web medClarify).
    # Signed 2026-12-12 (content/packs/SIGNOFF.md, "Medicine clarification — revision 11"): on by default.
    med_clarify: bool = True
    # Site questions (ONVIZIT_SITE_ASK=on|off, default off): a complaint still without a body site when
    # the questions start is asked "where" first (the pack's signed location item when it can take it,
    # else a body-site choice question), an ambiguous site word ("kalçam", "arkam", "midem") is settled
    # with options, and a "Diğer" site fact shows the site's neutral label. The wording is a draft
    # (apps/patient-web i18n ``siteAsk``, content/lexicon/body_sites_tr.yaml labels) is signed (revision
    # 15, sign-off item 34); the switch stays a deployment choice because it changes every session's flow.
    # Off: the site is still never assumed and a site said later is still attached.
    site_ask: bool = False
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
    lane_timeout_ms: int = 8000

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

    storage_backend: Literal["s3", "filesystem"] = "s3"
    storage_bucket: str = "onvizit-recordings"
    storage_root: str = "/var/lib/onvizit/objects"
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

    cookie_secure: bool = True
    resume_days: int = 7
    idle_minutes: int = 10
    # Minimum seconds between two staff calls from one booth session (429 rate_limited inside it).
    staff_call_interval_s: int = 60
    # RED core (owner instruction 2026-12-12): after a RED the patient answers a few core questions
    # while staff come; after this many seconds the API ends the core (``red_core_ended`` time_limit).
    red_core_time_cap_s: int = 120
    four_eyes_minutes: int = 15
    research_enabled: bool = False
    ethics_approval_ref: str | None = None
    # Days an anonymised research record is kept (ONVIZIT_RESEARCH_RETENTION_DAYS), as set by the ethics
    # committee approval. Unset: no due date is computed and nothing is purged; the ops "Araştırma"
    # screen says the retention period is not set. Expired records are deleted at session creation.
    research_retention_days: int | None = Field(default=None, ge=1, le=36500)
    # Years a signed care record is kept (ONVIZIT_RECORD_RETENTION_YEARS), as set by the hospital's
    # retention and destruction policy. Shown to staff as the record's due date; signed documents and
    # the consent ledger are append-only, so destruction is a manual, recorded procedure.
    record_retention_years: int | None = Field(default=None, ge=1, le=100)
    # Daily audit chain-head checkpoints (onvizit_api.checkpoints): how often the api checks that today's
    # checkpoint exists (and time-stamps pending ones). 0 turns the job off (tests).
    audit_checkpoint_interval_s: float = Field(default=3600, ge=0, le=24 * 3600)
    # RFC 3161 time-stamp authority for the checkpoints: a qualified provider (a Turkish ESHS authorised
    # by BTK). Empty: time-stamping is off ("not configured"). Basic-auth credentials, when the provider
    # uses them, come from OpenBao secret/onvizit/tsa through the container shim, never from .env.
    tsa_url: str = ""
    tsa_username: str = ""
    tsa_password: str = ""
    tsa_timeout_s: float = Field(default=20.0, ge=1.0, le=120.0)
    max_audio_bytes: int = Field(default=20 * 1024 * 1024)
    max_signature_bytes: int = Field(default=512 * 1024)

    @model_validator(mode="after")
    def _local_keys_only_outside_production(self) -> Settings:
        callers = self.internal_callers  # validates the format and caller names
        if self.database_url == DEV_DATABASE_URL and self.env not in NON_PRODUCTION:
            raise ValueError("the built-in dev ONVIZIT_DATABASE_URL is only allowed in test/dev")
        if self.internal_token and not callers and self.env not in NON_PRODUCTION:
            raise ValueError(
                "a shared internal token is only allowed in test/dev; set ONVIZIT_INTERNAL_TOKENS"
            )
        if self.vault_backend == "local" and self.env not in NON_PRODUCTION:
            raise ValueError("local key material is only allowed in test/dev")
        if self.storage_backend == "filesystem" and self.env not in NON_PRODUCTION:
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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
