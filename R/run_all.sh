#!/usr/bin/env bash
# Fit every model in order; each writes results/brms/<name>.txt. Resumable: finished fits are read back from fits/.
cd "$(dirname "$0")/.."
for m in "m0_acc" "m0_len" "m1" "m2 0.2" "m2" "m3"; do
  echo "$(date '+%F %T') START $m"; R/run.sh R/fit.R $m > "fits/log_${m// /_}.txt" 2>&1; echo "$(date '+%F %T') END $m rc=$?"
done
