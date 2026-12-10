"""Per-GPU serving profiles: which checkpoint of the main model fits, and the vLLM sizing.

The logical model id (served name, recorded in MEDLOG model_id) is always the upstream
Qwen/Qwen3-30B-A3B-Instruct-2507; the checkpoint and revision go into model_version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

LOGICAL_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507"
VLLM_IMAGE = (
    "vllm/vllm-openai:v0.35.0@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56"
)
CADDY_IMAGE = "caddy:2.11.9-alpine"

_AWQ = ("cyankiwi/Qwen3-30B-A3B-Instruct-2507-AWQ-4bit", "8d3f99eda08b18a8090de5289ff02e6dc51d47e2")
_FP8 = ("Qwen/Qwen3-30B-A3B-Instruct-2507-FP8", "5a5a776300a41aaa681dd7ff0106608ef2bc90db")


@dataclass(frozen=True)
class ServingProfile:
    checkpoint: str
    revision: str
    max_model_len: int
    gpu_memory_utilization: float
    max_num_seqs: int

    @property
    def model_version(self) -> str:
        return f"{self.checkpoint}@{self.revision[:12]}"


PROFILES: dict[str, ServingProfile] = {
    # 24 GB: ~17 GB of 4-bit weights leaves ~4 GB of KV cache (~98 KB/token) -> 12k context, 8 seqs.
    "gpu_1x_a10": ServingProfile(*_AWQ, max_model_len=12288, gpu_memory_utilization=0.92, max_num_seqs=8),
    # 48 GB Ampere: same 4-bit checkpoint with full 32k context; cheapest per GB on Lambda (opt-in).
    "gpu_1x_a6000": ServingProfile(*_AWQ, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=32),
    "gpu_1x_a100": ServingProfile(*_AWQ, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=32),
    "gpu_1x_a100_sxm4": ServingProfile(
        *_AWQ, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=32
    ),
    # Hopper has native FP8: better quality than 4-bit at the same speed.
    "gpu_1x_h100_pcie": ServingProfile(
        *_FP8, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=48
    ),
    "gpu_1x_h100_sxm5": ServingProfile(
        *_FP8, max_model_len=32768, gpu_memory_utilization=0.90, max_num_seqs=48
    ),
}

_PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")


class TemplateError(ValueError):
    """The user_data template references a name that was not supplied."""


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
    served_model: str = LOGICAL_MODEL,
) -> str:
    profile = PROFILES[instance_type]
    if not re.fullmatch(r"[A-Za-z0-9_\-]{24,128}", api_key):
        raise TemplateError("api key must be 24-128 url-safe characters")
    return render_template(
        template_path.read_text(encoding="utf-8"),
        {
            "VLLM_IMAGE": VLLM_IMAGE,
            "CADDY_IMAGE": CADDY_IMAGE,
            "CHECKPOINT": profile.checkpoint,
            "REVISION": profile.revision,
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
