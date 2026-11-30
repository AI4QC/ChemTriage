#!/bin/bash
#SBATCH --job-name=chemtriage-prompt-ablation
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=24
#SBATCH --time=48:00:00
#SBATCH --output=slurm-prompt-ablation-%j.out
#SBATCH --error=slurm-prompt-ablation-%j.err
#
# Compile, execute, and evaluate a prompt-matched ablation plan.
# The job does not start or restart CLIProxyAPI. One existing login-node proxy
# is shared through an SSH forward, and two full profile probes must pass before
# any benchmark unit is submitted.

set -uo pipefail
cd "${SLURM_SUBMIT_DIR:-$PWD}" || exit 1

LOCK="data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/dataset_lock.json"
PROTOCOL="ideas/jcim_prompt_matched_ablation_protocol_20260928.json"
DATASET_SPLIT="heldout"
REPEATS=3
JOBS=8
LOGIN_HOST="${LOGIN_HOST:?set LOGIN_HOST to the cluster login node}"
LOGIN_PORT="${LOGIN_PORT:-22}"
REMOTE_PROXY_PORT=8317

while [ $# -gt 0 ]; do
  case "$1" in
    --dataset-lock) LOCK="$2"; shift 2;;
    --protocol) PROTOCOL="$2"; shift 2;;
    --dataset-split) DATASET_SPLIT="$2"; shift 2;;
    --repeats) REPEATS="$2"; shift 2;;
    --jobs) JOBS="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done

case "$JOBS" in
  ''|*[!0-9]*) echo "--jobs must be a positive integer" >&2; exit 2;;
esac
[ "$JOBS" -ge 1 ] || { echo "--jobs must be at least one" >&2; exit 2; }
[ -f "$LOCK" ] || { echo "dataset lock not found: $LOCK" >&2; exit 2; }
[ -f "$PROTOCOL" ] || { echo "protocol not found: $PROTOCOL" >&2; exit 2; }
case "$DATASET_SPLIT" in
  heldout|development) ;;
  *) echo "--dataset-split must be heldout or development" >&2; exit 2;;
esac
case "$REPEATS" in
  ''|*[!0-9]*) echo "--repeats must be a positive integer" >&2; exit 2;;
esac
[ "$REPEATS" -ge 1 ] || { echo "--repeats must be at least one" >&2; exit 2; }

PY=.venv/bin/python
[ -x "$PY" ] || { echo "missing project Python: $PY" >&2; exit 2; }
COMMIT=$(git rev-parse HEAD) || exit 2
SHORT=${COMMIT:0:12}
JOB_TAG=${SLURM_JOB_ID:-manual}
OUT="results/prompt_matched_ablation/$SHORT/$DATASET_SPLIT-job-$JOB_TAG"
[ ! -e "$OUT" ] || { echo "output already exists: $OUT" >&2; exit 2; }
mkdir -p "$OUT"

KEY=$(ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN_HOST" \
  "sed -n '/^api-keys:/,/^[^ ]/p' ~/.cli-proxy-api/config.yaml | sed -n 's/^ *- *\"\(.*\)\"/\1/p' | head -1")
[ -n "$KEY" ] || { echo "could not read the login-node proxy key" >&2; exit 1; }

PROXY_COUNT=$(ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN_HOST" \
  "pgrep -u \"\$USER\" -f 'bin/cli[-]proxy-api' | wc -l | tr -d ' '")
[ "$PROXY_COUNT" = "1" ] || {
  echo "expected exactly one login-node CLIProxyAPI process, found $PROXY_COUNT" >&2
  exit 1
}

LOCAL_PORT=$($PY - <<'PYEOF'
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
PYEOF
)

ssh -p "$LOGIN_PORT" -o BatchMode=yes -o ExitOnForwardFailure=yes -N \
  -L "$LOCAL_PORT:127.0.0.1:$REMOTE_PROXY_PORT" "$LOGIN_HOST" \
  > "$OUT/proxy-forward.log" 2>&1 &
SSH_PID=$!
ENVF="$OUT/run.env"
cleanup() {
  kill "$SSH_PID" 2>/dev/null || true
  rm -f "$ENVF"
}
trap cleanup EXIT INT TERM

for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:$LOCAL_PORT/v1/models" \
    -H "Authorization: Bearer $KEY" >/dev/null && break
  sleep 2
done
curl -sf "http://127.0.0.1:$LOCAL_PORT/v1/models" \
  -H "Authorization: Bearer $KEY" >/dev/null || {
    echo "CLIProxyAPI is not reachable through the SSH forward" >&2
    exit 1
  }

umask 077
cat > "$ENVF" <<ENVEOF
LLM_PROVIDER=openai-compatible
LLM_API_KEY=$KEY
LLM_BASE_URL=http://127.0.0.1:$LOCAL_PORT/v1
PLANNER_MODEL=gpt-5.6-sol
SAFETY_MODEL=gpt-5.6-luna
ARBITER_MODEL=gpt-5.6-sol
STRICT_MODEL_BINDING=true
LLM_REQUEST_TIMEOUT=600.0
LLM_MAX_RETRIES=0
LLM_MAX_OUTPUT_TOKENS=12288
ENVEOF

for round in 1 2; do
  log="$OUT/preflight-round-$round.log"
  "$PY" scripts/preflight_profile_smoke.py \
    --profile M-Hetero-Fixed --env-file "$ENVF" > "$log" 2>&1
  grep -q '^preflight=pass' "$log" || {
    echo "preflight round $round failed; no benchmark unit was submitted" >&2
    exit 1
  }
done

PLAN="$OUT/plan.json"
"$PY" scripts/compile_prompt_matched_ablation.py \
  --dataset-lock "$LOCK" \
  --protocol "$PROTOCOL" \
  --dataset-split "$DATASET_SPLIT" \
  --repeats "$REPEATS" \
  --env-file "$ENVF" \
  --output-root "$OUT/units" \
  --plan-out "$PLAN" || exit 1

"$PY" scripts/execute_prompt_matched_ablation_plan.py \
  --plan "$PLAN" \
  --jobs "$JOBS" \
  --summary-out "$OUT/execution_summary.json"
EXEC_CODE=$?
if [ "$EXEC_CODE" -ne 0 ]; then
  echo "ablation execution incomplete; results preserved under $OUT" >&2
  exit "$EXEC_CODE"
fi

"$PY" scripts/evaluate_prompt_matched_ablation.py \
  --dataset-lock "$LOCK" \
  --plan "$PLAN" \
  --json-out "$OUT/evaluation.json" || exit 1

echo "PROMPT_MATCHED_ABLATION_COMPLETE=$OUT"
