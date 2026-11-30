#!/bin/bash
# musepi virtual GUI — OFF. Kills wayvnc + sway (exact-name pkill only: the
# 2026-11-10 lesson was that pkill -f can match this shell's own command line).
# The virtual display ceases to exist; musepi returns to its headless idle.
# Lives on the Pi as ~/gui-off.sh; this is the repo copy.
pkill -x wayvnc 2>/dev/null
pkill -x sway 2>/dev/null
sleep 2
pkill -9 -x sway 2>/dev/null
sleep 1
if pgrep -x sway >/dev/null 2>&1 || pgrep -x wayvnc >/dev/null 2>&1; then
  echo "Something is still running:"
  pgrep -a -x sway; pgrep -a -x wayvnc
  exit 1
fi
rm -rf /tmp/gui-xdg
echo "GUI is off. musepi available memory now:"
grep MemAvailable /proc/meminfo
