#!/usr/bin/env bash
# Fit models in order; each writes results/brms/<name>.txt. Resumable: finished fits are read back from fits/.
#   R/run_all.sh                      default list below
#   R/run_all.sh "m2" "m3"            other models; an entry may carry a subset fraction, e.g. "m2 0.2"
# Length models use LEN_SAMPLES traces per cell (default 1 here: all 4 need ~5 h for m0_len alone on 16 cores).
cd "$(dirname "$0")/.."
export LEN_SAMPLES=${LEN_SAMPLES:-1}
[ $# -gt 0 ] && models=("$@") || models=("m0_acc" "m1" "m0_len" "m2 0.2")
for m in "${models[@]}"; do
  echo "$(date '+%F %T') START $m (LEN_SAMPLES=$LEN_SAMPLES)"
  R/run.sh R/fit.R $m > "fits/log_${m// /_}.txt" 2>&1
  echo "$(date '+%F %T') END $m rc=$?"
done
