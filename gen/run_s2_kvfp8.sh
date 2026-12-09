#!/usr/bin/env bash
# S2 knob test: FP8 KV cache
export OUT=runs/s2_kvfp8 TAG=s2_kvfp8
exec ~/abda-p1/run_smoke.sh "$@" --kv-cache-dtype fp8
