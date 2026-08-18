#!/bin/bash
#SBATCH --job-name=chemconsensus-matrix
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=16
#SBATCH --time=24:00:00
#SBATCH --output=slurm-%j.out
#SBATCH --error=slurm-%j.err
#
# Submit with:
#   sbatch scripts/matrix.sbatch
#
# The work is waiting on API responses, not computing, so the core count buys
# concurrency rather than speed and 16 is generous for --jobs 10. Nothing here
# needs a GPU.
#
# A SLURM job is already detached from the terminal that submitted it, so there
# is no tmux to lose: closing the laptop, or losing it entirely, does not touch
# a running job.

set -uo pipefail
cd "${SLURM_SUBMIT_DIR:-$PWD}"

# The proxy has to reach chatgpt.com from the compute node. Many clusters route
# outbound traffic only from the login node, and that failure looks like every
# sample dying at once, so it is checked before anything is spent.
# Reachability, not a status code. chatgpt.com answers a plain curl with 403
# (bot protection), so `curl -f` would report a working network as broken. Any
# HTTP response at all means TLS completed and the request arrived.
code=$(curl -s -m 20 -o /dev/null -w '%{http_code}' https://chatgpt.com/ || echo 000)
if [ "$code" = "000" ]; then
  echo "compute node cannot reach chatgpt.com — the proxy will not work here." >&2
  echo "check whether an HTTP(S) proxy env var is required on this cluster." >&2
  exit 1
fi
echo "outbound ok (chatgpt.com answered HTTP $code)"

module load python 2>/dev/null || true

exec bash scripts/run_full_matrix.sh --jobs 10 --repeats 3
