#!/usr/bin/env bash
# gpu_watch.sh - watch the shared GPU and notify when it becomes FREE (no other user's job, ~all 48 GB free)
# and when it becomes BUSY again. Also logs every poll, so we learn when the GPU is usually free.
#
#   nohup ~/abda-p1/gen/gpu_watch.sh > /dev/null 2>&1 &      # start (survives logout)
#   tail -f ~/abda-p1/logs/gpu_events.log                    # state changes only
#   pkill -u $USER -f "bash.*gen/gpu_watch.sh"               # stop
#
# Settings (environment variables):
#   FREE_MIB=46000   free memory needed to count as FREE (the card has 49140; the desktop uses ~100)
#   POLL=60          seconds between checks
#   STABLE=3         same state this many polls in a row before notifying (ignores short gaps between someone's jobs)
#   NTFY_TOPIC=...   if set, also push to https://ntfy.sh/<topic> (phone app "ntfy"; pick a long random topic)
#   NOTIFY_CMD=...   if set, also run: $NOTIFY_CMD "<message>"
set -uo pipefail
FREE_MIB=${FREE_MIB:-46000}; POLL=${POLL:-60}; STABLE=${STABLE:-3}
LOG=${LOG_DIR:-$HOME/abda-p1/logs}; mkdir -p "$LOG"
exec 9> "$LOG/.gpu_watch.lock"; flock -n 9 || { echo "already running"; exit 1; }

notify() {
  echo "$(date '+%F %T') $1" >> "$LOG/gpu_events.log"
  [ -n "${NTFY_TOPIC:-}" ] && curl -s -m 10 -H "Title: GPU watch" -d "$1" "https://ntfy.sh/$NTFY_TOPIC" > /dev/null
  [ -n "${NOTIFY_CMD:-}" ] && $NOTIFY_CMD "$1"
  return 0
}

state=UNKNOWN; cand=""; n=0
while true; do
  read -r used util < <(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits | tr -d ',' | head -1)
  total=49140; free=$(( total - used ))
  # compute processes of OTHER users (our own vLLM jobs do not make the GPU "busy" for this purpose)
  others=""
  # (processes under 500 MiB, e.g. snapd-desktop-integration, are desktop noise, not jobs)
  while IFS=', ' read -r pid mem; do
    [ -n "$pid" ] && [ "${mem:-0}" -ge 500 ] || continue
    u=$(ps -o user= -p "$pid" 2>/dev/null) || continue
    [ "$u" != "$USER" ] && others+="$u:$pid "
  done < <(nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits)
  mine=$(pgrep -u "$USER" -f "gen/gen.py" > /dev/null && echo yes || echo no)
  echo "$(date '+%F %T'),$used,$util,$free,${others:-none},$mine" >> "$LOG/gpu_usage.csv"

  if [ -z "$others" ] && [ "$free" -ge "$FREE_MIB" -o "$mine" = yes ]; then now=FREE; else now=BUSY; fi
  if [ "$now" = "$cand" ]; then n=$((n + 1)); else cand=$now; n=1; fi
  if [ "$n" -ge "$STABLE" ] && [ "$now" != "$state" ]; then
    if [ "$now" = FREE ]; then
      notify "GPU FREE: ${free} MiB free, util ${util}%, our job running: $mine. Queue: $(~/bin/gpuq status 2>/dev/null | grep -c needs) waiting"
    else
      notify "GPU BUSY: other users ${others}, ${used} MiB used, util ${util}%"
    fi
    state=$now
  fi
  sleep "$POLL" 9>&-
done
