"""The model endpoint of an eval run, read the way the speech and model service reads it.

On the pod (``onvizitctl eval``): the inference process's start values (its rendered environment), then the
runtime settings set in the admin panel or with ``onvizitctl settings set`` (``GET /internal/settings`` of
services/api: ``model.base_url``, ``model.name``, ``model.api_style``, ``model.thinking``,
``model.thinking_lanes``, ``model.extra_body``, ``model.max_output``, ``model.allowed_names`` and the
other ``model.*`` keys) and the key set with ``onvizitctl secrets set model.api_key``
(``GET /internal/secrets``). The same parsing and bounds as the service (runtime_settings.py,
provider_keys.py), and the same model guard: a name off ``model.allowed_names`` is refused
(``model_not_allowed``) before any request is made.

An ``ONVIZIT_LLM_*`` variable the operator sets for one run wins over the settings (``source: env``).
``model.allowed_names`` is the one thing no variable replaces.

Nothing here prints or returns the key or the endpoint's address.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from onvizit_inference.config import Settings, load_settings
from onvizit_inference.connections import API_STYLES
from onvizit_inference.model.gateway import guard_from_settings
from onvizit_inference.provider_keys import SecretSource
from onvizit_inference.runtime_settings import RuntimeSettings, apply_settings

#: The variables an operator may set for one run.
OVERRIDES = (
    "ONVIZIT_LLM_BASE_URL",
    "ONVIZIT_LLM_MODEL",
    "ONVIZIT_LLM_API_KEY",
    "ONVIZIT_LLM_PROVIDER",
    "ONVIZIT_LLM_THINKING",
)
#: Set by ``onvizitctl eval``: which of :data:`OVERRIDES` the operator's own shell gave. The rest of that
#: environment is the inference process's, rendered from the bootstrap file.
GIVEN = "ONVIZIT_EVAL_ENV_NAMES"
SOURCES = ("settings", "env")
#: Setting -> the variable that, when given, wins over it.
_SETTING_VAR = {
    "model.base_url": "ONVIZIT_LLM_BASE_URL",
    "model.name": "ONVIZIT_LLM_MODEL",
    "model.api_style": "ONVIZIT_LLM_PROVIDER",
    "model.thinking": "ONVIZIT_LLM_THINKING",
}
_ENDPOINT_VARS = frozenset({"ONVIZIT_LLM_BASE_URL", "ONVIZIT_LLM_MODEL"})


class EndpointError(RuntimeError):
    """No usable endpoint: ``code`` is ``model_not_configured``, ``model_not_allowed`` or
    ``settings_unreadable``; the message names settings and variables, never their values."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class Endpoint:
    """The settings the lanes run with, the panel's ``model.*`` values for the gateway, and the source."""

    settings: Settings
    values: Mapping[str, Any] = field(default_factory=dict)
    source: str = "env"

    def configure(self, deps: Any) -> None:
        """Hand the panel's model keys to the gateway and the registry, as the service does."""
        if self.values:
            apply_settings(dict(self.values), gateway=deps.llm, relay=None, live=None)
        if "model.auth_header" in self.values:
            deps.registry.set_auth_header(self.values["model.auth_header"])


def given_names(environ: Mapping[str, str]) -> tuple[str, ...]:
    """The :data:`OVERRIDES` the operator set: those ``onvizitctl`` names, else (run directly) every one."""
    named = environ[GIVEN].split(",") if GIVEN in environ else list(OVERRIDES)
    return tuple(n for n in OVERRIDES if n in named and environ.get(n, "").strip())


def on_pod(start: Settings) -> bool:
    return start.deployment == "onprem" and bool(start.internal_token)


async def pull(start: Settings, client: Any) -> tuple[dict[str, Any], str] | None:
    """(the ``model.*`` keys set from the panel, the panel's model key or ""); None when unreadable."""
    runtime = RuntimeSettings(start, client, lambda _values: None)
    if not await runtime.pull():
        return None
    keys = SecretSource(client, {}, panel_url=start.api_base_url, panel_token=start.internal_token)
    await keys.refresh(force=True)
    return {k: v for k, v in runtime.values.items() if k.startswith("model.")}, keys.get("llm")


def resolve(
    start: Settings, given: tuple[str, ...], pulled: tuple[dict[str, Any], str] | None, *, pod: bool
) -> Endpoint:
    """The endpoint of the run. ``pulled`` is :func:`pull`'s answer (None: unreadable or not read), ``pod``
    whether there were settings to read at all."""
    if pod and pulled is None and not _ENDPOINT_VARS <= set(given):
        raise EndpointError(
            "settings_unreadable",
            "the runtime settings could not be read from the api; is the pod running (`onvizitctl status`)?",
        )
    values, panel_key = pulled or ({}, "")
    # A variable given for this run wins: its setting is not applied at all.
    values = {k: v for k, v in values.items() if _SETTING_VAR.get(k) not in given}
    update: dict[str, Any] = {}
    if "model.base_url" in values:
        base = str(values["model.base_url"]).rstrip("/")
        update["llm_base_url"] = base + "/v1" if base else ""
    if "model.name" in values:
        update["llm_model"] = values["model.name"]
    if "model.api_style" in values:
        update["llm_provider"] = API_STYLES[values["model.api_style"]]
    if "model.thinking" in values:
        update["llm_thinking"] = values["model.thinking"]
    if "model.allowed_names" in values:
        update["llm_allowed_names"] = tuple(values["model.allowed_names"])
    if panel_key and "ONVIZIT_LLM_API_KEY" not in given:
        update["llm_api_key"] = panel_key
    settings = replace(start, **update)
    settings = replace(settings, llm_base_url=settings.llm_base_url.rstrip("/"))
    if not settings.llm_base_url or not settings.llm_model:
        raise EndpointError(
            "model_not_configured",
            "set model.base_url and model.name (`onvizitctl settings set model.name <name>`), "
            "or ONVIZIT_LLM_BASE_URL and ONVIZIT_LLM_MODEL for this run",
        )
    if guard_from_settings(settings).refusal(settings.llm_model) == "model_not_allowed":
        raise EndpointError(
            "model_not_allowed",
            "model.allowed_names is set and does not list this name: add it there first, or empty that list",
        )
    return Endpoint(settings, values, "env" if _ENDPOINT_VARS & set(given) else "settings")


async def from_environment(environ: Mapping[str, str], make_client: Callable[[Settings], Any]) -> Endpoint:
    """The endpoint of a run started with ``environ`` (the process environment, which
    :func:`~onvizit_inference.config.load_settings` reads too)."""
    start = load_settings()
    given = given_names(environ)
    pod = on_pod(start)
    pulled = None
    if pod:
        async with make_client(start) as client:
            pulled = await pull(start, client)
    return resolve(start, given, pulled, pod=pod)
