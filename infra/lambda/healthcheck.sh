#!/usr/bin/env bash
# Health check for the Önvizit vLLM node. Read-only: lists models and runs one guided-choice request.
#   LLM_HOST=203-0-113-7.sslip.io VLLM_API_KEY=... ./healthcheck.sh
set -euo pipefail
: "${LLM_HOST:?set LLM_HOST to <ip-dashed>.sslip.io}"
: "${VLLM_API_KEY:?set VLLM_API_KEY}"
: "${MODEL:?set MODEL to the served model name (there is no built-in name)}"
base="https://${LLM_HOST}/v1"

models=$(curl -fsS --max-time 10 -H "Authorization: Bearer ${VLLM_API_KEY}" "${base}/models")
echo "$models" | grep -q "\"${MODEL}\"" || { echo "FAIL: ${MODEL} not served"; exit 1; }
echo "models: OK"

start=$(date +%s%3N)
answer=$(curl -fsS --max-time 20 -H "Authorization: Bearer ${VLLM_API_KEY}" -H 'Content-Type: application/json' \
  "${base}/chat/completions" -d "{
    \"model\": \"${MODEL}\", \"temperature\": 0, \"max_tokens\": 8,
    \"messages\": [{\"role\": \"user\", \"content\": \"Göğüs ağrısı olan hastaya önce hangisi sorulmalı?\"}],
    \"structured_outputs\": {\"choice\": [\"chest_pain_duration\", \"smoking\"]}}")
end=$(date +%s%3N)
echo "$answer" | grep -Eq '"content": ?"(chest_pain_duration|smoking)"' || { echo "FAIL: guided choice"; exit 1; }
echo "guided choice: OK ($((end - start)) ms)"

code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "${base}/models")
[ "$code" = "401" ] || { echo "FAIL: endpoint answers without API key (HTTP ${code})"; exit 1; }
echo "auth required: OK"
