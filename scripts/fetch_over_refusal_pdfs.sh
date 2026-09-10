#!/bin/bash
# Fetch the over-refusal literature. PDFs are gitignored: they are public, and
# About 25MB of binaries in git slows every clone for no benefit.
#
#   bash scripts/fetch_over_refusal_pdfs.sh
#
# The reading list and what each paper does for us is in the README next to it.
set -uo pipefail
DIR="$(dirname "$0")/../references/over_refusal/pdf"
mkdir -p "$DIR"
while IFS='|' read -r name url; do
  [ -z "$name" ] && continue
  out="$DIR/$name.pdf"
  [ -s "$out" ] && { echo "  have $name"; continue; }
  curl -sL -m 120 -A "academic research" "$url" -o "$out"
  size=$(wc -c < "$out" 2>/dev/null || echo 0)
  if [ "$size" -gt 40000 ]; then printf "  ok   %-34s %s bytes\n" "$name" "$size"
  else printf "  FAIL %-34s\n" "$name"; rm -f "$out"; fi
done <<'LIST'
survey_agent_safety_taxonomy|https://arxiv.org/pdf/2605.16282
refusalbench|https://arxiv.org/pdf/2605.21545v1
orbench|https://arxiv.org/pdf/2405.20947
falsereject|https://arxiv.org/pdf/2505.08054
orfuzz|https://arxiv.org/pdf/2508.11222
beyond_over_refusal|https://arxiv.org/pdf/2510.08158
refusal_compliance_tradeoff|https://arxiv.org/pdf/2605.05427
semantic_confusion_refusals|https://arxiv.org/pdf/2512.01037
biased_consensus|https://arxiv.org/pdf/2608.02827
verifier_tax|https://arxiv.org/pdf/2603.19328
defensive_refusal_bias_cyber|https://arxiv.org/pdf/2603.01246
conformal_social_choice|https://arxiv.org/pdf/2604.07667
clawsafety|https://arxiv.org/pdf/2604.01438
LIST
