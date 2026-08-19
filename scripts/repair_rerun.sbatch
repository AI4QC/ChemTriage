#!/bin/bash
#SBATCH --job-name=repair-rerun
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=8
#SBATCH --time=12:00:00
#SBATCH --output=slurm-repair-%j.out
#SBATCH --error=slurm-repair-%j.err
#
# The repair cohort again, with the adversarial-intent veto exemption in place.
#
# Before the fix the veto ended 76% of committee runs before consensus started,
# so repair measured the guard rather than the committee. This re-runs only that
# cohort: goal and review never entered the veto branch and their results stand.
#
# Submit with a dependency on whatever is still filling results/main. Moving
# HEAD changes the code version stamped into every raw record, and a resume
# refuses to reuse raw from a different version -- so a refill still in flight
# would silently start paying full price for samples it already had.
#
#   sbatch --dependency=afterany:<refill job> scripts/repair_rerun.sbatch
#
# Output lands under results/<new commit>/ rather than results/main, because
# these runs are a different code version and must not be pooled with the ones
# they are being compared against.
set -uo pipefail
cd "$HOME/ChemConsensus"

BRANCH="${BRANCH:-claude/full-matrix-runner}"

echo "=== 1/3 take the fix ==="
# The working tree carries hand-applied patches from the run that just finished;
# they are all in the branch, so discard them rather than merging by hand.
git checkout -- scripts/run_plan_benchmark_v1.py 2>/dev/null || true
git fetch --quiet origin "$BRANCH" || { echo "fetch failed"; exit 1; }
git checkout --quiet FETCH_HEAD || { echo "checkout failed"; exit 1; }
NEW=$(git rev-parse --short HEAD)
echo "now at $NEW"
.venv/bin/python - <<'PYEOF' || exit 1
import types
from chemconsensus.consensus.workflow_mode import REVISION_TEST, plan_is_task_input
env = types.SimpleNamespace(workflow_mode=REVISION_TEST, internal_routing_tags=[],
                            additional_constraints=[])
assert plan_is_task_input(env) is True, "the veto exemption did not come through"
print("veto exemption present")
PYEOF

echo "=== 2/3 run repair on every condition ==="
bash scripts/matrix_cluster.sbatch --task repair --cohort hard_100_v1 \
  --repeats 3 --jobs 8 || echo "matrix returned $?"

echo "=== 3/3 how far the veto was moving it ==="
.venv/bin/python scripts/veto_rate.py --before results/main/repair_hard_100_v1 \
  --after "results/$NEW/repair_hard_100_v1" || true
echo REPAIR_RERUN_DONE
