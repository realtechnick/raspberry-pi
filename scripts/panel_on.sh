#!/bin/sh
# Panel on for the day (Boss, 2026-12-11): the board wakes at
# 08:00, paired with the 23:00 panel-off. Silent - just the
# output enable; boardd has kept the frame current all night.
export XDG_RUNTIME_DIR=/run/user/1000
SWAYSOCK=$(ls /run/user/1000/sway-ipc.*.sock 2>/dev/null | head -1)
export SWAYSOCK
echo "$(date '+%F %T') panel on (morning timer)" >> /home/technick/board/panel_off.log
swaymsg output HDMI-A-1 enable
