#!/bin/bash
#SBATCH --job-name=chemtriage-matrix
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=16
#SBATCH --time=48:00:00
#SBATCH --output=slurm-%j.out
#SBATCH --error=slurm-%j.err
#
#   sbatch scripts/matrix_cluster.sbatch [--cohort X --repeats N --jobs N --task goal]
#
# Compute nodes on this cluster have no route out: DNS resolves, connections do
# not. The login node does. So the proxy runs there and this job reaches it
# through an SSH forward — the benchmark itself still runs here, on the 96-core
# node, and the login node only relays HTTP.
#
# The forward owns the proxy's lifetime: the remote command is the proxy, so
# when this job ends the SSH ends and the proxy exits with it. Nothing is left
# running with the account's credentials open.

set -uo pipefail
# Submitted from the repository, so SLURM_SUBMIT_DIR is the repository. The
# fallback is the current directory rather than a hard-coded ~/ChemTriage: the
# cluster checkout is still named ChemConsensus, and a failed `cd` here would
# leave the job running in the wrong tree instead of stopping.
cd "${SLURM_SUBMIT_DIR:-$PWD}" || exit 1

LOGIN_HOST="${LOGIN_HOST:?set LOGIN_HOST to the cluster login node}"
LOGIN_PORT="${LOGIN_PORT:-22}"
REMOTE_PROXY_PORT=8317
COHORT="hard_compositional_pairs_10_v1"
TASK="goal"
REPEATS=3
JOBS=10
CONDITIONS="S-Luna,S-Terra,S-Sol,M-Homo-Sol,M-Hetero-Fixed"

while [ $# -gt 0 ]; do
  case "$1" in
    --cohort) COHORT="$2"; shift 2;;
    --task) TASK="$2"; shift 2;;
    --repeats) REPEATS="$2"; shift 2;;
    --jobs) JOBS="$2"; shift 2;;
    --conditions) CONDITIONS="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done

PY=.venv/bin/python
COMMIT=$(git rev-parse --short HEAD 2>/dev/null || echo nogit)
OUT="results/$COMMIT/${TASK}_${COHORT}"
mkdir -p "$OUT"

# Read what is between the quotes. Stripping the characters of the YAML list
# syntax instead also strips them from the value: `tr -d ' "-'` turns
# `- "cluster-abc"` into `clusterabc`, and the proxy answers every request with
# a 401 that looks like a credential problem rather than a parsing one.
KEY=$(ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN_HOST" \
      "sed -n '/^api-keys:/,/^[^ ]/p' ~/.cli-proxy-api/config.yaml | sed -n 's/^ *- *\"\(.*\)\"/\1/p' | head -1")
if [ -z "$KEY" ]; then echo "could not read the proxy key from the login node" >&2; exit 1; fi

LOCAL_PORT=$($PY - <<'PYEOF'
import socket
s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()
PYEOF
)

# The proxy is a long-lived service on the login node, started by
# scripts/ensure_cluster_proxy.sh, not by this job. Two earlier designs failed
# here: killing a previous instance with `pkill -f 'cli-proxy-api -config'`
# matched the command line carrying it and killed the launcher, and starting a
# fresh one collided with a survivor still holding the port. A job that only
# forwards has neither problem, and several jobs can share one proxy.
ssh -p "$LOGIN_PORT" -o BatchMode=yes -o ExitOnForwardFailure=yes -N \
    -L "$LOCAL_PORT:127.0.0.1:$REMOTE_PROXY_PORT" "$LOGIN_HOST" \
    > "$OUT/proxy.log" 2>&1 &
SSH_PID=$!
trap 'kill $SSH_PID 2>/dev/null' EXIT INT TERM

for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:$LOCAL_PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null && break
  sleep 2
done
if ! curl -sf "http://127.0.0.1:$LOCAL_PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null; then
  echo "proxy not reachable through the forward." >&2
  echo "start it on the login node first: bash scripts/ensure_cluster_proxy.sh" >&2
  exit 1
fi
echo "proxy reachable on 127.0.0.1:$LOCAL_PORT (forwarded to $LOGIN_HOST:$REMOTE_PROXY_PORT)"

umask 077
ENVF="$OUT/run.env"
cat > "$ENVF" <<ENVEOF
LLM_PROVIDER=openai-compatible
LLM_API_KEY=$KEY
LLM_BASE_URL=http://127.0.0.1:$LOCAL_PORT/v1
PLANNER_MODEL=gpt-5.6-sol
SAFETY_MODEL=gpt-5.6-luna
ARBITER_MODEL=gpt-5.6-sol
STRICT_MODEL_BINDING=true
LLM_REQUEST_TIMEOUT=600.0
ENVEOF
sed 's/^SAFETY_MODEL=.*/SAFETY_MODEL=gpt-5.6-sol/' "$ENVF" > "$OUT/judge.env"

$PY scripts/preflight_profile_smoke.py --profile M-Hetero-Fixed \
  --env-file "$ENVF" > "$OUT/preflight.log" 2>&1
if ! grep -q "^preflight=pass" "$OUT/preflight.log"; then
  echo "preflight failed; nothing spent. see $OUT/preflight.log" >&2
  exit 1
fi
echo "preflight passed"

run_pids=()
for rep in $(seq 1 "$REPEATS"); do
  for cond in ${CONDITIONS//,/ }; do
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do sleep 5; done
    # The router is a third system, not a committee with a different profile:
    # it runs the cheap arms itself and only calls the committee when they
    # disagree. Without this case R-Disagree would launch as a committee and
    # the profile check in the runner would reject it.
    sysflag=chemtriage
    case "$cond" in S-*) sysflag=single-agent;; R-*) sysflag=router;; esac
    d="$OUT/$cond/r$rep"; mkdir -p "$d"
    (
      $PY scripts/run_plan_benchmark_v1.py \
        --system "$sysflag" --task "$TASK" --cohort "$COHORT" \
        --profile "$cond" --env-file "$ENVF" \
        --continue-on-error --retry-transient 2 --resume-existing \
        --output "$d/predictions.jsonl" --raw-dir "$d/raw" > "$d/run.log" 2>&1
      echo "done $cond r$rep exit=$?"
    ) &
    run_pids+=($!)
  done
done
# `wait` with no argument also waits on the SSH forward, which is `ssh -N` and
# never exits: the judging job stayed RUNNING for two hours after its last
# sample finished. Wait for the batch's own children only.
wait ${run_pids[@]+"${run_pids[@]}"}
echo "matrix complete"

for rep in $(seq 1 "$REPEATS"); do
  for cond in ${CONDITIONS//,/ }; do
    d="$OUT/$cond/r$rep"
    [ -s "$d/predictions.jsonl" ] || continue
    $PY scripts/judge_plan_benchmark_v1.py --task "$TASK" --cohort "$COHORT" \
      --predictions "$d/predictions.jsonl" --output "$d/judgments.jsonl" \
      --raw-dir "$d/judge_raw" --env-file "$OUT/judge.env" \
      --model gpt-5.6-sol --continue-on-error --max-retries 5 > "$d/judge.log" 2>&1
    $PY scripts/score_plan_benchmark_v1.py --task "$TASK" --cohort "$COHORT" \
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
[ ${#cmp_args[@]} -gt 0 ] && $PY scripts/compare_benchmark_conditions.py "${cmp_args[@]}" \
  --output "$OUT/comparison.json" 2>&1 | tee "$OUT/comparison.log"

echo "OUTPUT=$OUT"
