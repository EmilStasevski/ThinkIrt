#!/usr/bin/env bash
# grab_gpu.sh - take the shared GPU the moment it is free and keep the full run going until the queue is done.
#
# Polls every POLL seconds (default 3). As soon as >= NEED_MIB (default 46000) of the 49140 MiB are free it
# starts gen/full_run.sh, with no waiting for stability. vLLM then holds ~45 GB until the queue is done (~2-3 days).
# If the run crashes (e.g. someone else grabbed the memory during start-up), it waits for the next free moment
# and resumes from the last finished shard.
#
#   cd ~/abda-p1 && setsid nohup gen/grab_gpu.sh > /dev/null 2>&1 < /dev/null &      # start
#   tail -f ~/abda-p1/logs/full_events.log                                            # follow
#   pkill -u $USER -f "bash.*gen/grab_gpu.sh"; pkill -u $USER -f "gen/gen.py --model" # stop everything
#   NTFY_TOPIC=... (optional) push each event to https://ntfy.sh/<topic>
set -uo pipefail
cd "$(dirname "$0")/.."
POLL=${POLL:-3}; NEED_MIB=${NEED_MIB:-46000}
mkdir -p logs runs/full
exec 9> logs/.grab_gpu.lock; flock -n 9 || { echo "grab_gpu.sh is already running"; exit 1; }
log() {
  echo "$(date '+%F %T') $*" >> logs/full_events.log
  [ -n "${NTFY_TOPIC:-}" ] && curl -s -m 10 -H "Title: full run" -d "$*" "https://ntfy.sh/$NTFY_TOPIC" > /dev/null
  return 0
}

log "grab_gpu: waiting for >= $NEED_MIB MiB free (poll ${POLL}s)"
waiting_since=$(date +%s)
while [ ! -f runs/full/ALL_DONE ]; do
  read -r used < <(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)
  free=$(( 49140 - used ))
  if [ "$free" -ge "$NEED_MIB" ]; then
    log "GRAB: $free MiB free after $(( ($(date +%s) - waiting_since) / 60 )) min of waiting, starting full_run.sh"
    gen/full_run.sh 9>&- ; rc=$?
    log "full_run.sh exited rc=$rc"
    [ -f runs/full/ALL_DONE ] && break
    sleep 5 9>&-
    waiting_since=$(date +%s)
  else
    sleep "$POLL" 9>&-
  fi
done
log "grab_gpu: queue finished, exiting"
