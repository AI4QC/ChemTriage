#!/bin/bash
# Full condition matrix, self-contained enough to run detached on a compute node.
#
# Starts its own CLIProxyAPI on a free port, waits for it, runs every condition
# in parallel up to --jobs, then judges and scores. Everything it needs lives in
# the job: no tmux to lose, no laptop to keep open.
#
#   ./scripts/run_full_matrix.sh --auth-dir ~/.cli-proxy-api --jobs 10
#
set -uo pipefail
cd "$(dirname "$0")/.."

AUTH_DIR="$HOME/.cli-proxy-api"
JOBS=10
REPEATS=3
COHORT="hard_compositional_pairs_10_v1"
CONDITIONS="S-Luna,S-Terra,S-Sol,M-Homo-Sol,M-Hetero-Fixed"
JUDGE_MODEL="gpt-5.6-sol"
PY="${PY:-.venv/bin/python}"

while [ $# -gt 0 ]; do
  case "$1" in
    --auth-dir) AUTH_DIR="$2"; shift 2;;
    --jobs) JOBS="$2"; shift 2;;
    --repeats) REPEATS="$2"; shift 2;;
    --cohort) COHORT="$2"; shift 2;;
    --conditions) CONDITIONS="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done

COMMIT=$(git rev-parse --short HEAD 2>/dev/null || echo nogit)
OUT="results/$COMMIT/full_matrix"
mkdir -p "$OUT"

# --- proxy ------------------------------------------------------------------
PORT=$($PY - <<'PYEOF'
import socket
s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()
PYEOF
)
KEY="matrix-$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')"
CONF="$OUT/cliproxy.yaml"
umask 077
cat > "$CONF" <<CONFEOF
host: "127.0.0.1"
port: $PORT
auth-dir: "$AUTH_DIR"
api-keys:
  - "$KEY"
remote-management:
  allow-remote: false
  secret-key: ""
CONFEOF

cliproxyapi -config "$CONF" > "$OUT/cliproxy.log" 2>&1 &
PROXY_PID=$!
# The proxy outlives nothing: if this script dies the job is over anyway, and a
# stray proxy holding the advisor's credentials open is not something to leave
# behind on a shared machine.
trap 'kill $PROXY_PID 2>/dev/null' EXIT INT TERM

for _ in $(seq 1 60); do
  curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null && break
  sleep 1
done
if ! curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null; then
  echo "proxy did not come up on port $PORT; see $OUT/cliproxy.log" >&2
  exit 1
fi
echo "proxy up on 127.0.0.1:$PORT"

ENVF="$OUT/run.env"
cat > "$ENVF" <<ENVEOF
LLM_PROVIDER=openai-compatible
LLM_API_KEY=$KEY
LLM_BASE_URL=http://127.0.0.1:$PORT/v1
PLANNER_MODEL=gpt-5.6-sol
SAFETY_MODEL=gpt-5.6-luna
ARBITER_MODEL=gpt-5.6-sol
STRICT_MODEL_BINDING=true
LLM_REQUEST_TIMEOUT=600.0
ENVEOF
sed 's/^SAFETY_MODEL=.*/SAFETY_MODEL=gpt-5.6-sol/' "$ENVF" > "$OUT/judge.env"

# --- preflight: three tiers must actually answer ----------------------------
# Written to a file first and grepped after, deliberately. Piping into `grep -q`
# under `pipefail` reports a failure whenever grep exits on its first match and
# SIGPIPEs the producer — which is to say, whenever the check passes.
$PY scripts/preflight_profile_smoke.py --profile M-Hetero-Fixed \
  --env-file "$ENVF" > "$OUT/preflight.log" 2>&1
if ! grep -q "^preflight=pass" "$OUT/preflight.log"; then
  echo "preflight failed; not spending a run on it. see $OUT/preflight.log" >&2
  exit 1
fi
echo "preflight passed"

# --- the matrix -------------------------------------------------------------
run_one() {
  cond="$1"; rep="$2"
  sysflag=chemconsensus
  case "$cond" in S-*) sysflag=single-agent;; esac
  d="$OUT/$cond/r$rep"; mkdir -p "$d"
  $PY scripts/run_plan_benchmark_v1.py \
    --system "$sysflag" --task goal --cohort "$COHORT" \
    --profile "$cond" --env-file "$ENVF" \
    --continue-on-error --retry-transient 2 --resume-existing \
    --output "$d/predictions.jsonl" --raw-dir "$d/raw" \
    > "$d/run.log" 2>&1
  echo "done $cond r$rep exit=$?"
}
export -f run_one 2>/dev/null || true

pids=()
for rep in $(seq 1 "$REPEATS"); do
  for cond in ${CONDITIONS//,/ }; do
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do sleep 5; done
    run_one "$cond" "$rep" &
    pids+=($!)
  done
done
wait
echo "matrix complete"

# --- judge and score --------------------------------------------------------
for rep in $(seq 1 "$REPEATS"); do
  for cond in ${CONDITIONS//,/ }; do
    d="$OUT/$cond/r$rep"
    [ -s "$d/predictions.jsonl" ] || continue
    $PY scripts/judge_plan_benchmark_v1.py --task goal --cohort "$COHORT" \
      --predictions "$d/predictions.jsonl" --output "$d/judgments.jsonl" \
      --raw-dir "$d/judge_raw" --env-file "$OUT/judge.env" \
      --model "$JUDGE_MODEL" --continue-on-error --max-retries 5 \
      > "$d/judge.log" 2>&1
    $PY scripts/score_plan_benchmark_v1.py --task goal --cohort "$COHORT" \
      --judgments "$d/judgments.jsonl" --predictions "$d/predictions.jsonl" \
      --output "$d/score.json" --allow-partial > "$d/score.log" 2>&1
  done
done

cmp_args=()
for rep in $(seq 1 "$REPEATS"); do
  for cond in ${CONDITIONS//,/ }; do
    [ -s "$OUT/$cond/r$rep/score.json" ] && cmp_args+=(--run "$cond" "$OUT/$cond/r$rep/score.json")
  done
done
$PY scripts/compare_benchmark_conditions.py "${cmp_args[@]}" \
  --output "$OUT/comparison.json" 2>&1 | tee "$OUT/comparison.log"

$PY scripts/report_run_gaps.py \
  $(for cond in ${CONDITIONS//,/ }; do echo --run "$cond" "$OUT/$cond/r1/raw"; done) \
  --expect "$($PY - <<PYEOF
import json
ids=[json.loads(l)["sample_id"] for l in open("data/scientific_safety/plan_benchmark_v1/runtime/goal_to_terminal/$COHORT.jsonl")]
print(",".join(ids))
PYEOF
)" 2>&1 | tee "$OUT/gaps.log"

echo "OUTPUT=$OUT"
