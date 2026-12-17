#!/bin/bash
# Swap the musepi board style (Boss, 2026-12-11):
#   set_view.sh timeview  -> the sun-arc time view
#   set_view.sh droplets   -> Kelsie's droplets board (2026-12-17)
#   set_view.sh classic    -> the standard board
# The droplets board carries no seasonal overlays: snowd and
# lightsd stop for droplets and start again for the other views
# (Boss, 2026-12-17). Droplets has its own weather snow.
# Droplets runs SPLIT (2026-12-17): swaybg shows bg.png, bubbled
# animates the middle layer (underlay discs + thread beads) and
# glassd presents the glass (fg.png). split.on tells board.py to
# serve the background; without it the composite frame is used.
export XDG_RUNTIME_DIR=/run/user/$(id -u)
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus
cd ~/board || exit 1
case "$1" in
  timeview) systemctl --user stop bubbled glassd; rm -f droplets/split.on; systemctl --user start snowd lightsd; echo timeview > page_override; python3 board.py --page timeview ;;
  droplets) systemctl --user stop snowd lightsd; echo droplets > page_override; touch droplets/split.on; python3 board.py --page droplets; systemctl --user start glassd bubbled ;;
  classic)  systemctl --user stop bubbled glassd; rm -f droplets/split.on; systemctl --user start snowd lightsd; rm -f page_override; python3 board.py ;;
  *) echo "usage: set_view.sh timeview|droplets|classic"; exit 1 ;;
esac
