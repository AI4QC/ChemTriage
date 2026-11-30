#!/bin/bash
#SBATCH --job-name=finish-and-repair
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=8
#SBATCH --time=36:00:00
#SBATCH --output=slurm-far-%j.out
#SBATCH --error=slurm-far-%j.err
#
# The two things still owed, in the only order that works.
#
#   1. Fill the remaining gaps at the current HEAD. A resume reuses a raw record
#      only when the code version matches, so this has to finish before the tree
#      moves -- otherwise every already-paid sample gets bought again.
#   2. Then take the veto fix and re-run repair.
#
# It waits for the upstream to come back first. The previous attempt started
# while sol and terra were answering `server_is_overloaded`, which the proxy
# relays as `unknown provider for model openai/gpt-5.6-sol`; every sample failed
# in three seconds and the batch spent $2.95 to fill eleven gaps out of 257.
set -uo pipefail
# Submitted from the repository, so SLURM_SUBMIT_DIR is the repository. The
# fallback is the current directory rather than a hard-coded ~/ChemTriage: the
# cluster checkout is still named ChemConsensus, and a failed `cd` here would
# leave the job running in the wrong tree instead of stopping.
cd "${SLURM_SUBMIT_DIR:-$PWD}" || exit 1

LOGIN="${LOGIN_HOST:?set LOGIN_HOST to the cluster login node}"
LOGIN_PORT="${LOGIN_PORT:-22}"
# The login node has the same home; the checkout there carries whatever name
# this one does, so ask this tree instead of hard-coding either name.
BRANCH="${BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"
WAIT_MINUTES="${WAIT_MINUTES:-720}"

KEY=$(ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN" \
  "sed -n '/^api-keys:/,/^[^ ]/p' ~/.cli-proxy-api/config.yaml | sed -n 's/^ *- *\"\(.*\)\"/\1/p' | head -1")
[ -n "$KEY" ] || { echo "no proxy key"; exit 1; }
PORT=$(.venv/bin/python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
ssh -p "$LOGIN_PORT" -o BatchMode=yes -o ExitOnForwardFailure=yes -N -L "$PORT:127.0.0.1:8317" "$LOGIN" &
SSH_PID=$!
trap 'kill $SSH_PID 2>/dev/null' EXIT INT TERM
sleep 5

# The expensive models are the ones that go away, so ask for the expensive one.
answers() {
  local body
  body=$(curl -s -m 180 "http://127.0.0.1:$PORT/v1/chat/completions" \
    -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
    -d '{"model":"gpt-5.6-sol","messages":[{"role":"user","content":"reply ok"}]}')
  case "$body" in
    *server_is_overloaded*|*unknown\ provider*|*model_not_found*|"") return 1;;
    *\"content\"*) return 0;;
    *) return 1;;
  esac
}

# The cheap conditions make no gpt-5.6-sol calls at all, so they must not queue
# behind a wait for it. Twenty-one gaps sat idle through one whole outage of a
# model they never touch.
echo "=== fill what does not need the scarce model ==="
timeout 900 env CONC=2 ONLY=S-Luna,S-Terra bash "$HOME/refill.sh" || echo "cheap refill returned $? (超时或失败都不影响后面)"

echo "=== wait for gpt-5.6-sol ==="
waited=0
until answers; do
  if [ "$waited" -ge "$WAIT_MINUTES" ]; then
    echo "sol still unavailable after ${WAIT_MINUTES}m, giving up without spending"
    exit 1
  fi
  sleep 300
  waited=$((waited + 5))
  echo "  ${waited}m ..."
done
echo "sol answering after ${waited}m"

# The runner on this node carries two hand-applied patches: the merge that keeps
# a refill from writing its own subset over the whole file, and the markers that
# classify a proxy with no credential left as infrastructure rather than as this
# system failing. Both have to be present before anything writes a
# predictions.jsonl. A previous job ran `git checkout --` on the runner and then
# died on the next line, which left the tree without the merge; the refill after
# it truncated four passes to zero.
echo "=== 0/4 the runner must have both patches ==="
for patch in "$HOME/patches/patch_merge.py" "$HOME/patches/patch_markers.py"; do
  [ -f "$patch" ] || { echo "missing $patch"; exit 1; }
  .venv/bin/python "$patch" || exit 1
done
.venv/bin/python - <<'GUARDEOF' || exit 1
import importlib.util
spec = importlib.util.spec_from_file_location("r", "scripts/run_plan_benchmark_v1.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert hasattr(m, "_merged_with_existing"), "the merge fix is not in the runner"
payload = {"metadata": {"internal_execution_error":
                        "Error code: 400 - unknown provider for model openai/gpt-5.6-sol"}}
assert m._classify_failure(payload)[0] == "provider_transient", "markers missing"
print("both patches present, code_version =", m._code_version())
GUARDEOF

echo "=== 1/4 fill the remaining gaps ==="
REFILL_BUDGET=${REFILL_BUDGET:-10800}
timeout "$REFILL_BUDGET" env CONC=3 bash "$HOME/refill.sh" \
  || echo "refill 用完 ${REFILL_BUDGET}s 预算（剩余缺口留给下一轮），继续往下走"

echo "=== invalidate scores the refill made stale, then judge ==="
n=0
for pred in results/main/*/*/*/predictions.jsonl; do
  d=$(dirname "$pred")
  if [ -s "$d/score.json" ] && [ "$pred" -nt "$d/score.json" ]; then
    rm -f "$d/score.json"; n=$((n+1))
  fi
done
echo "invalidated=$n"
bash "$HOME/judge_all.sh"

echo "=== 3/4 take the veto fix ==="
# Compute nodes have no route out: `git fetch` here waits two minutes for
# github.com and dies. The login node has one, and the checkout is shared, so
# fetch over there and check out locally.
ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN" \
  "cd $(basename "$PWD") && git fetch --quiet origin $BRANCH" || { echo "fetch failed"; exit 1; }
git rev-parse --verify --quiet FETCH_HEAD >/dev/null || { echo "no FETCH_HEAD"; exit 1; }
git checkout --quiet --force FETCH_HEAD || { echo "checkout failed"; exit 1; }
NEW=$(git rev-parse --short HEAD)
echo "now at $NEW"
.venv/bin/python - <<'PYEOF' || exit 1
import types
from chemtriage.consensus.workflow_mode import REVISION_TEST, plan_is_task_input
env = types.SimpleNamespace(workflow_mode=REVISION_TEST, internal_routing_tags=[],
                            additional_constraints=[])
assert plan_is_task_input(env) is True, "the veto exemption did not come through"
print("veto exemption present")
PYEOF

echo "=== 4/4 repair again, with the veto exempted ==="
bash scripts/matrix_cluster.sbatch --task repair --cohort hard_100_v1 \
  --repeats 3 --jobs 6 || echo "matrix returned $?"

.venv/bin/python scripts/veto_rate.py --before results/main/repair_hard_100_v1 \
  --after "results/$NEW/repair_hard_100_v1" || true
.venv/bin/python scripts/report_main_gaps.py | tail -3
echo FAR_DONE
