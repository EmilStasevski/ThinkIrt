#!/usr/bin/env bash
# usage: run_smoke.sh MODEL [gen.py args...]
source ~/venvs/vllm/bin/activate
export HF_HOME=$HOME/scratch/hf_cache TMPDIR=$HOME/scratch/tmp
cd ~/abda-p1
m="$1"; shift
{ nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader; nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader; } > "logs/gpu_before_${m//\//__}.txt"
( while true; do nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv,noheader; sleep 30; done ) > "logs/gpu_during_${m//\//__}.txt" &
mon=$!
python gen/gen.py --model "$m" --smoke 42 --out "${OUT:-runs/smoke}" "$@" > "logs/${TAG:-smoke}_${m//\//__}.log" 2>&1
rc=$?
kill $mon
echo "exit $rc" >> "logs/${TAG:-smoke}_${m//\//__}.log"
