#!/bin/sh
# Panel off for the night (Boss, 2026-12-11): Kelsie goes to bed
# at 23:00 and asked for the board dark overnight. Fired by
# panel-off.timer. boardd and the overlays keep running
# underneath - wake is instant (swaymsg output HDMI-A-1 enable).
export XDG_RUNTIME_DIR=/run/user/1000
SWAYSOCK=$(ls /run/user/1000/sway-ipc.*.sock 2>/dev/null | head -1)
export SWAYSOCK
echo "$(date '+%F %T') panel off (nightly timer)" >> /home/technick/board/panel_off.log
swaymsg output HDMI-A-1 disable
