#!/usr/bin/env bash
# Terminate every Önvizit LLM instance (name prefix onvizit-llm). Never touches other instances.
# The persistent filesystem (cached weights) is kept; delete it in the Lambda console if decommissioning.
set -euo pipefail
cd "$(dirname "$0")"
python3 lambda_ctl.py list
python3 lambda_ctl.py terminate --all-ours --yes
