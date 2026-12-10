#!/usr/bin/env bash
# Coverage gates for onvizit_protocols: >= 95 % lines overall, 100 % branch on the triage module.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-.venv/bin/python}"
"$PY" -m pytest tests -q -p no:cacheprovider --cov=onvizit_protocols --cov-branch --cov-report=
"$PY" -m coverage report --fail-under=95
"$PY" -m coverage report --include='*/onvizit_protocols/triage.py' --fail-under=100
echo "coverage gates: OK"
