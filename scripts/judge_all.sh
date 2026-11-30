#!/bin/bash
# Judge and score every finished pass, from a compute node.
#
# Compute nodes have no route out and no proxy of their own, so this opens the
# same SSH forward to the login node that matrix_cluster.sbatch does. Leaving it
# out is why the first attempt failed every call with connection refused on
# 127.0.0.1:8317.
set -uo pipefail
# The repository root, found from where this script lives rather than from a
# directory name. The rename pointed these at ~/ChemTriage while the cluster
# checkout is still ~/ChemConsensus, and `cd` into a missing directory does not
# stop a script that only sets `-uo pipefail`: it keeps going in whatever
# directory it was launched from.
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1
LOGIN="${LOGIN_HOST:?set LOGIN_HOST to the cluster login node}"
LOGIN_PORT="${LOGIN_PORT:-22}"

KEY=$(ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN" \
  "sed -n '/^api-keys:/,/^[^ ]/p' ~/.cli-proxy-api/config.yaml | sed -n 's/^ *- *\"\(.*\)\"/\1/p' | head -1")
[ -n "$KEY" ] || { echo "no proxy key"; exit 1; }

PORT=$(.venv/bin/python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
ssh -p "$LOGIN_PORT" -o BatchMode=yes -o ExitOnForwardFailure=yes -N -L "$PORT:127.0.0.1:8317" "$LOGIN" &
SSH_PID=$!
trap 'kill $SSH_PID 2>/dev/null' EXIT INT TERM

for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null && break
  sleep 2
done
curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null \
  || { echo "proxy unreachable through forward"; exit 1; }
echo "proxy reachable on 127.0.0.1:$PORT"

umask 077
ENVF="/tmp/judge.$$.env"
{
  echo "LLM_PROVIDER=openai-compatible"
  echo "LLM_API_KEY=$KEY"
  echo "LLM_BASE_URL=http://127.0.0.1:$PORT/v1"
  echo "PLANNER_MODEL=gpt-5.6-sol"
  echo "SAFETY_MODEL=gpt-5.6-sol"
  echo "ARBITER_MODEL=gpt-5.6-sol"
  echo "STRICT_MODEL_BINDING=true"
  echo "LLM_REQUEST_TIMEOUT=600.0"
} > "$ENVF"

n=0
judge_pids=()
for pred in $(find results -name predictions.jsonl -size +0 | sort); do
  d=$(dirname "$pred")
  tc=$(echo "$d" | cut -d/ -f3)
  task=${tc%%_*}
  cohort=${tc#*_}
  [ -s "$d/score.json" ] && continue
  (
    .venv/bin/python scripts/judge_plan_benchmark_v1.py --task "$task" --cohort "$cohort" \
      --predictions "$pred" --output "$d/judgments.jsonl" --raw-dir "$d/judge_raw" \
      --env-file "$ENVF" --model gpt-5.6-sol --continue-on-error --max-retries 5 \
      --resume-existing > "$d/judge.log" 2>&1
    .venv/bin/python scripts/score_plan_benchmark_v1.py --task "$task" --cohort "$cohort" \
      --judgments "$d/judgments.jsonl" --predictions "$pred" --output "$d/score.json" \
      --allow-partial > "$d/score.log" 2>&1
    echo "scored $d"
  ) &
  judge_pids+=($!)
  n=$((n+1))
  while [ "$(jobs -rp | wc -l)" -ge 10 ]; do sleep 10; done
done
wait ${judge_pids[@]+"${judge_pids[@]}"}
rm -f "$ENVF"
echo "JUDGE_ALL_DONE passes=$n"
