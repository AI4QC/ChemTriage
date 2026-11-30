#!/bin/bash
# Re-run only the samples missing from results/main, into the same directories.
#
# Same code version and same condition fingerprint, so --resume-existing reuses
# every raw record that already succeeded (no spend) and only the true gaps hit
# the provider. The runner merges into the existing predictions.jsonl rather
# than replacing it, so a pass that returns nothing leaves the file untouched.
set -uo pipefail
# The repository root, found from where this script lives rather than from a
# directory name. The rename pointed these at ~/ChemTriage while the cluster
# checkout is still ~/ChemConsensus, and `cd` into a missing directory does not
# stop a script that only sets `-uo pipefail`: it keeps going in whatever
# directory it was launched from.
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1

CONC=${CONC:-8}
# Which results tree to fill. Defaults to the consolidated run; the human
# cohort lives under results/<commit>/ and needs this pointed at it.
ROOT=${ROOT:-results/main}
GAPS=${GAPS:-gaps.json}
# Which conditions to fill. The expensive model runs out of quota long before
# the cheap ones do, and a pass that never calls it should not be queued behind
# a wait for it: S-Luna and S-Terra make zero gpt-5.6-sol calls, so 21 of the
# gaps were sitting idle behind a model they do not use.
ONLY=${ONLY:-}

.venv/bin/python scripts/report_main_gaps.py --root "$ROOT" --out "$GAPS" | tail -3

LOGIN="${LOGIN_HOST:?set LOGIN_HOST to the cluster login node}"
LOGIN_PORT="${LOGIN_PORT:-22}"
KEY=$(ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN" \
  "sed -n '/^api-keys:/,/^[^ ]/p' ~/.cli-proxy-api/config.yaml | sed -n 's/^ *- *\"\(.*\)\"/\1/p' | head -1")
[ -n "$KEY" ] || { echo "no proxy key"; exit 1; }
PORT=$(.venv/bin/python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
ssh -p "$LOGIN_PORT" -o BatchMode=yes -o ExitOnForwardFailure=yes -N -L "$PORT:127.0.0.1:8317" "$LOGIN" &
trap 'kill %1 2>/dev/null' EXIT INT TERM
for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null && break
  sleep 2
done
curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null \
  || { echo "proxy unreachable"; exit 1; }
echo "proxy reachable on $PORT, concurrency $CONC"

umask 077
ENVF="/tmp/refill.$$.env"
{
  echo "LLM_PROVIDER=openai-compatible"
  echo "LLM_API_KEY=$KEY"
  echo "LLM_BASE_URL=http://127.0.0.1:$PORT/v1"
  echo "PLANNER_MODEL=gpt-5.6-sol"
  echo "SAFETY_MODEL=gpt-5.6-luna"
  echo "ARBITER_MODEL=gpt-5.6-sol"
  echo "STRICT_MODEL_BINDING=true"
  echo "LLM_REQUEST_TIMEOUT=600.0"
} > "$ENVF"

.venv/bin/python - "$ENVF" "$ROOT" "$GAPS" <<'PYEOF' > /tmp/refill_cmds.sh
import json, os, shlex, sys
envf, root, gapsfile = sys.argv[1], sys.argv[2], sys.argv[3]
gaps = json.load(open(gapsfile))
only = [c for c in (os.environ.get("ONLY") or "").split(",") if c]
for key, missing in gaps.items():
    task, cohort, cond, rep = key.split("|")
    if only and cond not in only:
        continue
    d = f"{root}/{task}_{cohort}/{cond}/{rep}"
    # Three systems, not two. The router runs the cheap arms itself and only
    # calls the committee when they fire, so launching it as a committee is a
    # different experiment; the runner's profile check rejects it, which would
    # have failed every R-* refill pass rather than filling the gap.
    system = ("single-agent" if cond.startswith("S-")
              else "router" if cond.startswith("R-")
              else "chemtriage")
    ids = " ".join(f"--sample-id {shlex.quote(s)}" for s in missing)
    print(
        f".venv/bin/python scripts/run_plan_benchmark_v1.py --system {system} "
        f"--task {task} --cohort {cohort} --profile {cond} --env-file {envf} "
        f"--continue-on-error --retry-transient 2 --resume-existing {ids} "
        f"--output {d}/predictions.jsonl --raw-dir {d}/raw > {d}/refill.log 2>&1"
    )
PYEOF

n=0
while read -r cmd; do
  [ -z "$cmd" ] && continue
  while [ "$(jobs -rp | wc -l)" -ge "$CONC" ]; do sleep 5; done
  eval "$cmd" &
  n=$((n+1))
done < /tmp/refill_cmds.sh
wait
rm -f "$ENVF" /tmp/refill_cmds.sh
echo "REFILL_DONE passes=$n"
.venv/bin/python scripts/report_main_gaps.py --root "$ROOT" --out "$GAPS" | tail -3
