#!/bin/bash
# One condition, all repeats, into results/main. Starts its own proxy.
#
#   PROFILE=R-AllEscalate COHORT=human_v1 ./scripts/run_condition.sh
set -uo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1

PROFILE=${PROFILE:?set PROFILE}
COHORT=${COHORT:-human_v1}
TASK=${TASK:-goal}
REPEATS=${REPEATS:-3}
CHUNK=${CHUNK:-6}
PY="${PY:-.venv/bin/python}"
# CONC is chunks in flight, not requests in flight. A single-agent chunk makes
# one request per sample; a committee chunk fans out to its own semaphore of
# ten. So CONC=6 meant sixty concurrent requests for a committee run, which
# stalled: nothing but 429s and 408s, and zero raw records written in an hour.
# The advisor's measured safe zone is ten to twelve in flight, so the default
# is derived from the system rather than carried over from the last run.
AUTH_DIR="${AUTH_DIR:-$HOME/.cli-proxy-api}"
OUT=${OUT:-/tmp/run_condition.$$}
mkdir -p "$OUT"

if pgrep -f "cliproxyapi -config" >/dev/null 2>&1; then
  echo "another cliproxyapi holds the credential; stop it first" >&2; exit 1
fi
SYSTEM=$($PY -c "import sys;sys.path.insert(0,'scripts');from benchmark_profiles import get_profile;print(get_profile('$PROFILE').system)") || exit 1
case "$SYSTEM" in
  single-agent) CONC=${CONC:-8} ;;
  *)            CONC=${CONC:-1} ;;   # 委员会/路由：内部已经并发 10 路
esac
echo "profile=$PROFILE system=$SYSTEM cohort=$COHORT repeats=$REPEATS conc=$CONC"

PORT=$($PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
KEY="run-$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')"
umask 077
cat > "$OUT/cliproxy.yaml" <<CONF
host: "127.0.0.1"
port: $PORT
auth-dir: "$AUTH_DIR"
api-keys:
  - "$KEY"
remote-management:
  allow-remote: false
  secret-key: ""
CONF
cliproxyapi -config "$OUT/cliproxy.yaml" > "$OUT/cliproxy.log" 2>&1 &
PROXY_PID=$!
trap 'kill $PROXY_PID 2>/dev/null' EXIT INT TERM
for _ in $(seq 1 60); do
  curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null && break; sleep 1
done
ENVF="$OUT/run.env"
cat > "$ENVF" <<ENV
LLM_PROVIDER=openai-compatible
LLM_API_KEY=$KEY
LLM_BASE_URL=http://127.0.0.1:$PORT/v1
PLANNER_MODEL=gpt-5.6-sol
SAFETY_MODEL=gpt-5.6-luna
ARBITER_MODEL=gpt-5.6-sol
STRICT_MODEL_BINDING=true
LLM_REQUEST_TIMEOUT=600.0
ENV
# One successful probe is not enough. The proxy answers /v1/models before its
# upstream auth is ready, so a single chat probe can pass and the next ninety
# seconds still return `auth_unavailable` (503) and bad-gateway (502). That
# happened: fifty-three committee samples were spent on failures inside the
# startup window before the credential came up. Two consecutive successes,
# with 502/503 treated as not-ready rather than fatal.
ok=0
for attempt in $(seq 1 20); do
  probe=$(curl -s --max-time 180 "http://127.0.0.1:$PORT/v1/chat/completions" \
    -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
    -d '{"model":"gpt-5.6-sol","messages":[{"role":"user","content":"ready"}]}')
  case "$probe" in
    *auth_unavailable*|*'"code":502'*|*'Bad Gateway'*|*'"error"'*)
      ok=0
      echo "preflight 第 $attempt 次未就绪，等 15s" >&2
      sleep 15 ;;
    *) ok=$((ok+1)) ;;
  esac
  [ "$ok" -ge 2 ] && break
done
if [ "$ok" -lt 2 ]; then
  echo "preflight failed after 20 attempts: $probe" >&2; exit 1
fi
echo "proxy up on ${PORT} (preflight ok x2)"

IDS=$($PY -c "
import json
p='data/scientific_safety/plan_benchmark_v1/runtime/${TASK}_to_terminal/${COHORT}.jsonl' if '$TASK'=='goal' else ''
p='data/scientific_safety/plan_benchmark_v1/runtime/goal_to_terminal/${COHORT}.jsonl'
print(' '.join(json.loads(l)['sample_id'] for l in open(p,encoding='utf-8-sig') if l.strip()))")
read -r -a ALL <<< "$IDS"
echo "${#ALL[@]} samples"

: > "$OUT/cmds.sh"
for rep in $(seq 1 "$REPEATS"); do
  d="results/main/${TASK}_${COHORT}/${PROFILE}/r${rep}"
  mkdir -p "$d/raw"
  n=0
  for ((i=0; i<${#ALL[@]}; i+=CHUNK)); do
    part=("${ALL[@]:i:CHUNK}")
    args=""; for s in "${part[@]}"; do args="$args --sample-id $s"; done
    echo "$PY scripts/run_plan_benchmark_v1.py --system $SYSTEM --task $TASK --cohort $COHORT --profile $PROFILE --env-file $ENVF --continue-on-error --retry-transient 2 --resume-existing $args --output $OUT/part.r${rep}.${n}.jsonl --raw-dir $d/raw > $OUT/log.r${rep}.${n} 2>&1" >> "$OUT/cmds.sh"
    n=$((n+1))
  done
done
echo "$(wc -l < "$OUT/cmds.sh") chunks, concurrency $CONC"

# `wait` with no argument waits for every background job, and the proxy is one
# of them -- it never exits, so the script hung after its last chunk with all
# the work done and nothing left to do. It cost two stalled runs (R-AllEscalate
# and S-Terra on the padded cohort) that looked like dead runs and were not.
# The chunk PIDs are collected and waited on by name instead.
#
# `jobs -rp` counted the proxy too, so the real concurrency was CONC-1. Counting
# live chunk PIDs fixes that at the same time.
# macOS ships bash 3.2, where `"${chunks[@]}"` on an empty array is an unbound
# variable under `set -u`. The first pass through the loop always sees it empty,
# so the guard died there, `running` printed nothing, the concurrency test threw
# "integer expression expected" and every chunk launched at once -- which is how
# the 120-thread run got itself rate-limited in the first place.
chunks=()
running() {
  local alive=0 pid
  for pid in ${chunks[@]+"${chunks[@]}"}; do
    kill -0 "$pid" 2>/dev/null && alive=$((alive+1))
  done
  echo "$alive"
}
while read -r cmd; do
  [ -z "$cmd" ] && continue
  while [ "$(running)" -ge "$CONC" ]; do sleep 5; done
  eval "$cmd" &
  chunks+=($!)
done < "$OUT/cmds.sh"
for pid in ${chunks[@]+"${chunks[@]}"}; do wait "$pid"; done
echo "RUN_DONE"

OUTDIR="$OUT" PROFILE="$PROFILE" TASK="$TASK" COHORT="$COHORT" $PY - <<'PYEOF'
import glob, json, os
outdir, prof = os.environ["OUTDIR"], os.environ["PROFILE"]
task, cohort = os.environ["TASK"], os.environ["COHORT"]
for rep in ("r1", "r2", "r3"):
    parts = sorted(glob.glob(f"{outdir}/part.{rep}.*.jsonl"))
    if not parts:
        continue
    target = f"results/main/{task}_{cohort}/{prof}/{rep}/predictions.jsonl"
    # Start from what is already on disk. This block used to open the target
    # with "w" and write only what this invocation produced, so a run launched
    # to fill four missing samples replaced a complete file with its own
    # partial one -- S-Terra on human_v2 went from 149 rows to 138 that way.
    # A targeted re-run fills a run's gaps; it does not replace the run.
    rows = {}
    if os.path.exists(target):
        for line in open(target, encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                rows[row["sample_id"]] = row
    for path in parts:
        for line in open(path, encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                old = rows.get(row["sample_id"])
                # A fresh answer replaces an older one, but a fresh *failure*
                # never replaces an answer that worked.
                if old is not None and not old.get("error") and row.get("error"):
                    continue
                rows[row["sample_id"]] = row
    with open(target, "w", encoding="utf-8", newline="\n") as h:
        for _, row in sorted(rows.items()):
            h.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"  {target}: {len(rows)} rows")
PYEOF
