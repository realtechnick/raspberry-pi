#!/bin/bash
# musepi alert pulse driver — cycles the alert frames as the desktop
# background: each new swaybg starts BEFORE the old one dies, so swaps
# never flash black. Runs ~15s, then settles on the bright frame.
# Launched by announce.py --alert via swaymsg exec (session env
# inherited). Stopped by announce.py (show/dismiss) via pkill -f.
A=$HOME/announce
frames=(alert-0 alert-1 alert-2 alert-1)
prev=""
i=0
end=$((SECONDS + 15))
while [ $SECONDS -lt $end ]; do
  swaybg -o '*' -i "$A/${frames[$((i % 4))]}.png" -m fill &
  newpid=$!
  sleep 0.18
  [ -n "$prev" ] && kill "$prev" 2>/dev/null
  prev=$newpid
  i=$((i + 1))
  sleep 0.5
done
swaybg -o '*' -i "$A/alert-0.png" -m fill &
newpid=$!
sleep 0.18
[ -n "$prev" ] && kill "$prev" 2>/dev/null
