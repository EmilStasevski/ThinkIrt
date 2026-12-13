#!/usr/bin/env bash
# full_run.sh - run every model in configs/full_queue.txt, all shards, one model load per model.
# Resumable: finished shards (summary_*.json) are skipped. Normally started by gen/grab_gpu.sh, not by hand.
#
# Exit 0 = whole queue done (runs/full/ALL_DONE written); non-zero = a model crashed (grab_gpu.sh waits and retries).
# A model that fails validation (template/parsing bug) is skipped. A model that crashes 4 times in a row without
# finishing a shard is retried once with the default KV cache (in case FP8 KV is unsupported), then skipped.
set -uo pipefail
cd "$(dirname "$0")/.."
source ~/venvs/vllm/bin/activate
export HF_HOME=$HOME/scratch/hf_cache TMPDIR=$HOME/scratch/tmp
SHARDS=${SHARDS:-5}
mkdir -p runs/full logs
log() { echo "$(date '+%F %T') $*" | tee -a logs/full_events.log; }

while IFS='|' read -r model args; do
  [[ -z "$model" || "$model" == \#* ]] && continue
  slug=${model//\//__}; d=runs/full/$slug; mkdir -p "$d"
  [ -f "$d/FAILED_VALIDATION" ] && { log "SKIP $model: failed validation ($(cat "$d/FAILED_VALIDATION"))"; continue; }
  [ -f "$d/GAVE_UP" ] && { log "SKIP $model: gave up after repeated crashes"; continue; }
  done_n() { ls "$d"/summary_shard*of$(printf %02d "$SHARDS").json 2>/dev/null | wc -l; }
  n0=$(done_n); [ "$n0" -ge "$SHARDS" ] && continue
  attempts=$(cat "$d/attempts" 2>/dev/null || echo 0)
  kv=fp8; [ "$attempts" -ge 4 ] && kv=auto
  log "START $model ($n0/$SHARDS shards done, attempt $((attempts + 1)), kv $kv)"
  nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader >> "logs/full_${slug}.log"
  eval python gen/gen.py --model "$model" --shard "all/$SHARDS" --out runs/full --validate \
       --gpu-mem 0.92 --kv-cache-dtype "$kv" "$args" < /dev/null >> "logs/full_${slug}.log" 2>&1
  rc=$?; n1=$(done_n)
  log "END $model rc=$rc ($n1/$SHARDS shards done)"
  if [ "$rc" -eq 3 ]; then continue; fi                     # validation failed: move on
  if [ "$rc" -ne 0 ]; then
    # another user's job on the GPU now = we were most likely pre-empted at start-up: not the model's fault
    others=$(nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits |
             awk -F', ' -v me="$USER" '$2 >= 500 { cmd = "ps -o user= -p " $1; cmd | getline u; close(cmd); if (u != me) print u ":" $1 }')
    if [ -n "$others" ]; then log "PREEMPTED $model (GPU taken by $others), not counted as a crash"; exit "$rc"; fi
    if [ "$n1" -gt "$n0" ]; then echo 0 > "$d/attempts"; else echo $((attempts + 1)) > "$d/attempts"; fi
    [ "$((attempts + 1))" -ge 5 ] && [ "$n1" -eq "$n0" ] && { touch "$d/GAVE_UP"; log "GAVE UP on $model"; continue; }
    exit "$rc"                                              # crash or preemption: let grab_gpu.sh wait and retry
  fi
  echo 0 > "$d/attempts"
done < configs/full_queue.txt

# all done only if no model is still missing shards
for f in runs/full/*/; do
  [ -f "$f/FAILED_VALIDATION" ] || [ -f "$f/GAVE_UP" ] && continue
  [ "$(ls "$f"/summary_shard*.json 2>/dev/null | wc -l)" -ge "$SHARDS" ] || exit 1
done
touch runs/full/ALL_DONE; log "ALL DONE"
