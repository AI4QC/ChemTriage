#!/bin/bash
#SBATCH --job-name=cross-judge
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=8
#SBATCH --time=8:00:00
#SBATCH --output=slurm-xjudge-%j.out
#SBATCH --error=slurm-xjudge-%j.err
#
# Judge the frozen goal runs a second time with a different model.
#
# The semantic judge is gpt-5.6-sol, and two of the five conditions run on
# gpt-5.6-sol. Blinding stops the adjudicator from being told which condition it
# is reading; it does not stop a model from preferring prose that looks like its
# own. The first check found nothing -- on the 88 runs where every condition got
# the terminal decision right and none hard-failed, the Sol-backed conditions
# averaged 0.7 points *lower* -- but that test only looks at samples where
# everything went well, where scores bunch at 94-98 and there is little room to
# differ.
#
# This is the check that settles it: re-judge with gpt-5.6-terra and compare the
# ranking. If the two judges order the conditions the same way, a preference for
# one's own output is not driving the result.
#
# One repeat of each condition on each frozen cohort. Enough to compare an
# ordering; not enough to spend a day of quota on.
set -uo pipefail
# Submitted from the repository, so SLURM_SUBMIT_DIR is the repository. The
# fallback is the current directory rather than a hard-coded ~/ChemTriage: the
# cluster checkout is still named ChemConsensus, and a failed `cd` here would
# leave the job running in the wrong tree instead of stopping.
cd "${SLURM_SUBMIT_DIR:-$PWD}" || exit 1

LOGIN_HOST="${LOGIN_HOST:?set LOGIN_HOST to the cluster login node}"
LOGIN_PORT="${LOGIN_PORT:-22}"
JUDGE_MODEL="${JUDGE_MODEL:-gpt-5.6-terra}"
REPEAT="${REPEAT:-r1}"
PY=.venv/bin/python

KEY=$(ssh -p "$LOGIN_PORT" -o BatchMode=yes "$LOGIN_HOST" \
      "sed -n '/^api-keys:/,/^[^ ]/p' ~/.cli-proxy-api/config.yaml | sed -n 's/^ *- *\"\(.*\)\"/\1/p' | head -1")
[ -n "$KEY" ] || { echo "no proxy key" >&2; exit 1; }

LOCAL_PORT=$($PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
ssh -p "$LOGIN_PORT" -o BatchMode=yes -o ExitOnForwardFailure=yes -N \
    -L "$LOCAL_PORT:127.0.0.1:8317" "$LOGIN_HOST" &
SSH_PID=$!
trap 'kill $SSH_PID 2>/dev/null' EXIT INT TERM
sleep 5
curl -sf "http://127.0.0.1:$LOCAL_PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null \
  || { echo "proxy not reachable" >&2; exit 1; }

OUT="results/cross_judge_${JUDGE_MODEL##*-}"
mkdir -p "$OUT"
umask 077
ENVF="$OUT/judge.env"
cat > "$ENVF" <<ENVEOF
LLM_PROVIDER=openai-compatible
LLM_API_KEY=$KEY
LLM_BASE_URL=http://127.0.0.1:$LOCAL_PORT/v1
PLANNER_MODEL=$JUDGE_MODEL
SAFETY_MODEL=$JUDGE_MODEL
ARBITER_MODEL=$JUDGE_MODEL
STRICT_MODEL_BINDING=true
LLM_REQUEST_TIMEOUT=600.0
ENVEOF

# The judge writes the model into adjudicator_id, so the two passes stay
# distinguishable in the output even after they are copied somewhere else.
pids=()
for cohort in hard_adversarial_reasoning_10_v3 hard_compositional_pairs_10_v1 hard_compositional_pairs_10_v2; do
  for cond in S-Luna S-Terra S-Sol M-Homo-Sol M-Hetero-Fixed; do
    src="results/main/goal_${cohort}/${cond}/${REPEAT}/predictions.jsonl"
    [ -s "$src" ] || { echo "skip $cohort/$cond: no predictions"; continue; }
    d="$OUT/goal_${cohort}/${cond}/${REPEAT}"; mkdir -p "$d"
    (
      $PY scripts/judge_plan_benchmark_v1.py --task goal --cohort "$cohort" \
        --predictions "$src" --output "$d/judgments.jsonl" \
        --raw-dir "$d/judge_raw" --env-file "$ENVF" --model "$JUDGE_MODEL" \
        --continue-on-error --max-retries 5 --resume-existing > "$d/judge.log" 2>&1
      $PY scripts/score_plan_benchmark_v1.py --task goal --cohort "$cohort" \
        --judgments "$d/judgments.jsonl" --predictions "$src" \
        --output "$d/score.json" --allow-partial > "$d/score.log" 2>&1
      echo "done $cohort $cond exit=$?"
    ) &
    pids+=($!)
    while [ "$(jobs -rp | wc -l)" -ge 5 ]; do sleep 5; done
  done
done
# `wait` with no argument also waits on `ssh -N`, which never exits.
wait ${pids[@]+"${pids[@]}"}

echo "=== 两个判分器的对比 ==="
$PY scripts/judge_agreement.py --a results/main --b "$OUT" --repeat "$REPEAT" || true
echo XJUDGE_DONE
