#!/bin/bash
# apply_staged.sh — staged-at-wake (adopted by Kelsie, 2026-12-28).
# If ~/board/staged/day_outline.json exists and its sidecar
# ~/board/staged/date equals today's date, install it as the live
# outline and clear the stage. A staged pack whose date has passed
# is discarded as stale. Anything else is a no-op. Kelsie's
# approved pack supersedes whenever it lands: applying one by
# hand must also clear the stage.
set -u
STAGE="$HOME/board/staged"
LOG="$HOME/board/staged.log"
today=$(date +%F)
[ -f "$STAGE/day_outline.json" ] || exit 0
sdate=$(cat "$STAGE/date" 2>/dev/null || echo "")
if [ "$sdate" = "$today" ]; then
  cp "$HOME/board/day_outline.json" "$HOME/board/day_outline.prev.json" 2>/dev/null || true
  cp "$STAGE/day_outline.json" "$HOME/board/day_outline.json"
  echo "$(date -Is) applied staged pack for $today" >> "$LOG"
  rm -f "$STAGE/day_outline.json" "$STAGE/date"
elif [ -n "$sdate" ] && [ "$sdate" \< "$today" ]; then
  echo "$(date -Is) discarded stale staged pack ($sdate)" >> "$LOG"
  rm -f "$STAGE/day_outline.json" "$STAGE/date"
else
  echo "$(date -Is) staged pack is for $sdate; holding" >> "$LOG"
fi
