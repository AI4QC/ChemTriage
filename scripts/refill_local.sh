#!/bin/bash
# Re-run only the samples missing from results/main, using a proxy started here.
#
# `refill.sh` tunnels to the cluster login node; that address is not reachable
# from a laptop, and the credential now lives here anyway. This variant starts
# its own CLIProxyAPI against ~/.cli-proxy-api, exactly as run_full_matrix.sh
# does, so there is one proxy holding the credential and no refresh race.
#
#   ./scripts/refill_local.sh                  # every gap in gaps.json
#   COHORT=human_v1 ./scripts/refill_local.sh  # only that cohort
set -uo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1

CONC=${CONC:-10}
COHORT=${COHORT:-}
ONLY=${ONLY:-}
PY="${PY:-.venv/bin/python}"
AUTH_DIR="${AUTH_DIR:-$HOME/.cli-proxy-api}"
OUT=${OUT:-/tmp/refill_local.$$}
CHUNK=${CHUNK:-6}
mkdir -p "$OUT"

# A stray proxy on the same auth-dir is what invalidated the credential the
# first time: one refresh token, two refreshers, the loser gets a 401.
if pgrep -f "cliproxyapi -config" >/dev/null 2>&1; then
  echo "another cliproxyapi is running; stop it first (one proxy per credential)" >&2
  exit 1
fi

$PY scripts/report_main_gaps.py > "$OUT/gaps_before.txt" || true
tail -1 "$OUT/gaps_before.txt"

PORT=$($PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()")
KEY="refill-$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')"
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
  curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null && break
  sleep 1
done
curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null \
  || { echo "proxy did not come up; see $OUT/cliproxy.log" >&2; exit 1; }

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

# The credential died mid-run last night and every later repeat came back empty.
# One live call now costs nothing and tells us whether this pass is worth hours.
probe=$(curl -s --max-time 180 "http://127.0.0.1:$PORT/v1/chat/completions" \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"model":"gpt-5.6-sol","messages":[{"role":"user","content":"ready"}]}')
case "$probe" in
  *auth_unavailable*|*'"error"'*) echo "preflight failed: $probe" >&2; exit 1;;
esac
echo "proxy up on $PORT, concurrency $CONC"

# Chunked, because the unit of parallelism used to be the (condition, repeat)
# cell and there are only eight of those: one cell holding 35 committee samples
# ran them one after another and set a four-hour critical path no amount of
# CONC could shorten. Chunks of a cell write to their own predictions file and
# are merged below -- `raw/` is one file per sample and is safe to share, a
# single predictions.jsonl written by several processes is not.
COHORT="$COHORT" ONLY="$ONLY" ENVF="$ENVF" CHUNK="$CHUNK" OUTDIR="$OUT" $PY - <<'PYEOF' > "$OUT/cmds.sh"
import json, os, shlex, sys
sys.path.insert(0, "scripts")
from benchmark_profiles import get_profile
gaps = json.load(open("gaps.json"))
want_cohort = os.environ.get("COHORT") or ""
only = [c for c in (os.environ.get("ONLY") or "").split(",") if c]
envf, outdir = os.environ["ENVF"], os.environ["OUTDIR"]
size = max(1, int(os.environ.get("CHUNK") or 6))
for key, missing in gaps.items():
    task, cohort, cond, rep = key.split("|")
    if want_cohort and cohort != want_cohort:
        continue
    if only and cond not in only:
        continue
    d = f"results/main/{task}_{cohort}/{cond}/{rep}"
    # Read the system off the profile instead of guessing it from the name. The
    # prefix rule ("S-" is a single agent, everything else is the committee)
    # predates the routing conditions: it sent R-Approve in as `chemtriage`,
    # the runner refused with "profile R-Approve is a router condition", and
    # all eight of its chunks died in under a second while the summary just
    # showed the gaps still open.
    system = get_profile(cond).system
    for n, start in enumerate(range(0, len(missing), size)):
        part = missing[start:start + size]
        ids = " ".join(f"--sample-id {shlex.quote(s)}" for s in part)
        tag = f"{task}_{cohort}.{cond}.{rep}.{n}"
        print(
            f".venv/bin/python scripts/run_plan_benchmark_v1.py --system {system} "
            f"--task {task} --cohort {cohort} --profile {cond} --env-file {envf} "
            f"--continue-on-error --retry-transient 2 --resume-existing {ids} "
            f"--output {outdir}/part.{tag}.jsonl --raw-dir {d}/raw "
            f"> {outdir}/log.{tag} 2>&1"
        )
PYEOF

n=0
while read -r cmd; do
  [ -z "$cmd" ] && continue
  while [ "$(jobs -rp | wc -l)" -ge "$CONC" ]; do sleep 5; done
  eval "$cmd" &
  n=$((n+1))
done < "$OUT/cmds.sh"
wait
echo "REFILL_RAN passes=$n out=$OUT"

# Merge the chunk files back into each cell, newest record per sample winning
# and failures never displacing a result that already succeeded.
OUTDIR="$OUT" $PY - <<'PYEOF'
import glob, json, os
from collections import defaultdict
outdir = os.environ["OUTDIR"]
per_cell = defaultdict(list)
for path in sorted(glob.glob(f"{outdir}/part.*.jsonl")):
    name = os.path.basename(path)[len("part."):-len(".jsonl")]
    cohort_dir, cond, rep, _ = name.split(".")
    per_cell[f"results/main/{cohort_dir}/{cond}/{rep}"].append(path)
for cell, parts in sorted(per_cell.items()):
    target = f"{cell}/predictions.jsonl"
    rows = {}
    if os.path.exists(target):
        for line in open(target, encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                rows[row["sample_id"]] = row
    added = 0
    for path in parts:
        for line in open(path, encoding="utf-8-sig"):
            if not line.strip():
                continue
            row = json.loads(line)
            old = rows.get(row["sample_id"])
            # A pass that failed again must not overwrite an earlier success.
            if old is not None and not old.get("error") and row.get("error"):
                continue
            rows[row["sample_id"]] = row
            added += 1
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        for _, row in sorted(rows.items()):
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"  {cell}: {len(rows)} rows (+{added} from {len(parts)} chunks)")
PYEOF

echo "REFILL_DONE"
$PY scripts/report_main_gaps.py | tail -3
