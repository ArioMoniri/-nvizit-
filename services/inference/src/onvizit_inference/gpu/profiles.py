"""Per-GPU serving profiles: which weight format of the designated model fits, and the vLLM sizing.

No model name is written in this repository (owner rule: the repository is public). What vLLM loads
comes from configuration at runtime, never from a literal here:

* ``ONVIZIT_GPU_CHECKPOINTS`` (``gpu_checkpoints``): one ``<org>/<repo>@<revision>`` per weight
  format, e.g. ``int4=<org>/<repo>@<revision>,fp8=<org>/<repo>@<revision>``. The checkpoint and the
  revision go into MEDLOG model_version.
* the served name (MEDLOG model_id) is ``ONVIZIT_LLM_MODEL`` when set, else the neutral
  :data:`LOGICAL_MODEL`.

A profile whose weight format has no configured checkpoint fails closed
(:class:`CheckpointNotConfiguredError`): nothing is launched for it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

#: Neutral served name of the managed GPU when ``ONVIZIT_LLM_MODEL`` is empty (not a model name).
LOGICAL_MODEL = "designated-model"
VLLM_IMAGE = (
    "vllm/vllm-openai:v0.35.0@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56"
)
CADDY_IMAGE = "caddy:2.11.9-alpine"

#: Weight formats a profile can ask for; each needs its own entry in ``ONVIZIT_GPU_CHECKPOINTS``.
INT4 = "int4"  # 4-bit weights (Ampere cards)
FP8 = "fp8"  # native FP8 (Hopper)
WEIGHT_FORMATS = (INT4, FP8)

_CHECKPOINT = re.compile(
    r"(?P<repo>[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*)@(?P<rev>[A-Za-z0-9._-]{7,64})"
)


@dataclass(frozen=True)
class Checkpoint:
    repo: str
    revision: str

    @property
    def model_version(self) -> str:
        return f"{self.repo}@{self.revision[:12]}"


@dataclass(frozen=True)
class ServingProfile:
    weights: str
    max_model_len: int
    gpu_memory_utilization: float
    max_num_seqs: int


PROFILES: dict[str, ServingProfile] = {
    # 24 GB: ~17 GB of 4-bit weights leaves ~4 GB of KV cache (~98 KB/token) -> 12k context, 8 seqs.
    "gpu_1x_a10": ServingProfile(INT4, max_model_len=12288, gpu_memory_utilization=0.92, max_num_seqs=8),
    # 48 GB Ampere: same 4-bit checkpoint with full 32k context; cheapest per GB on Lambda (opt-in).
    "gpu_1x_a6000": ServingProfile(INT4, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=32),
    "gpu_1x_a100": ServingProfile(INT4, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=32),
    "gpu_1x_a100_sxm4": ServingProfile(
        INT4, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=32
    ),
    # Hopper has native FP8: better quality than 4-bit at the same speed.
    "gpu_1x_h100_pcie": ServingProfile(
        FP8, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=48
    ),
    "gpu_1x_h100_sxm5": ServingProfile(
        FP8, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=48
    ),
}

_PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")


class TemplateError(ValueError):
    """The user_data template references a name that was not supplied."""


class CheckpointNotConfiguredError(TemplateError):
    """The weight format a profile needs has no valid ``ONVIZIT_GPU_CHECKPOINTS`` entry."""


def parse_checkpoint_map(raw: str) -> dict[str, str]:
    """``int4=<org>/<repo>@<rev>,fp8=…`` → {format: value} (the same shape config._env_map reads)."""
    out: dict[str, str] = {}
    for part in raw.split(","):
        key, sep, value = part.partition("=")
        if sep and key.strip() and value.strip():
            out[key.strip()] = value.strip()
    return out


def checkpoint_for(instance_type: str, checkpoints: Mapping[str, str]) -> Checkpoint:
    """The configured checkpoint of the profile's weight format; fails closed when there is none."""
    weights = PROFILES[instance_type].weights
    raw = (checkpoints.get(weights) or "").strip()
    if not raw:
        raise CheckpointNotConfiguredError(
            f"ONVIZIT_GPU_CHECKPOINTS has no '{weights}' entry (<org>/<repo>@<revision>) for "
            f"{instance_type}; the designated model is not launched without one"
        )
    match = _CHECKPOINT.fullmatch(raw)
    if match is None:
        raise CheckpointNotConfiguredError(
            f"ONVIZIT_GPU_CHECKPOINTS '{weights}' entry is not <org>/<repo>@<revision> (revision pinned)"
        )
    return Checkpoint(match["repo"], match["rev"])


def has_checkpoint(instance_type: str, checkpoints: Mapping[str, str]) -> bool:
    try:
        checkpoint_for(instance_type, checkpoints)
    except (CheckpointNotConfiguredError, KeyError):
        return False
    return True


def render_template(template: str, values: dict[str, str]) -> str:
    """Replace {{NAME}} placeholders; unknown or missing names are errors (no silent blanks)."""
    used = set(_PLACEHOLDER.findall(template))
    missing = used - values.keys()
    if missing:
        raise TemplateError(f"missing template values: {sorted(missing)}")
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], template)


def render_user_data(
    template_path: Path,
    *,
    instance_type: str,
    api_key: str,
    filesystem: str,
    checkpoints: Mapping[str, str],
    served_model: str = LOGICAL_MODEL,
) -> str:
    profile = PROFILES[instance_type]
    checkpoint = checkpoint_for(instance_type, checkpoints)
    if not re.fullmatch(r"[A-Za-z0-9_\-]{24,128}", api_key):
        raise TemplateError("api key must be 24-128 url-safe characters")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,127}", served_model):
        raise TemplateError("served model name must be 1-128 characters of [A-Za-z0-9._/:-]")
    return render_template(
        template_path.read_text(encoding="utf-8"),
        {
            "VLLM_IMAGE": VLLM_IMAGE,
            "CADDY_IMAGE": CADDY_IMAGE,
            "CHECKPOINT": checkpoint.repo,
            "REVISION": checkpoint.revision,
            "SERVED_MODEL": served_model,
            "MAX_MODEL_LEN": str(profile.max_model_len),
            "GPU_MEM_UTIL": f"{profile.gpu_memory_utilization:.2f}",
            "MAX_NUM_SEQS": str(profile.max_num_seqs),
            "API_KEY": api_key,
            "FS_NAME": filesystem,
        },
    )


def tls_host_for_ip(ip: str) -> str:
    """sslip.io name that resolves to the instance IP; Caddy gets a public certificate for it."""
    return ip.replace(".", "-") + ".sslip.io"
