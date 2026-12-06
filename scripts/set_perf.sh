#!/bin/sh
# set_perf.sh — toggle the board's performance mode.
#
#   set_perf.sh on      1920x1080@60 output. The compositor's
#                       per-frame cost drops ~4x, so the snow
#                       runs at the full 60 fps instead of 20.
#                       The board itself (swaybg scaling the
#                       4K board.png down) looks near-identical
#                       from standing distance; text softens
#                       up close.
#   set_perf.sh off     back to 3840x2160@60, the full board.
#   set_perf.sh         print the current mode.
#
# State lives in two places, always written together: the
# ~/board/perf_mode file (read by snowd, lightsd and portraitd
# at startup — each halves its surface and scales its drawing
# when the file says "1080p") and the mode line in
# ~/kiosk/sway.conf, so a reboot lands in the same mode this
# script set. The live switch is a swaymsg mode change plus a
# restart of the three overlay services; boardd is untouched.
export XDG_RUNTIME_DIR=/run/user/1000
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
SWAYSOCK=$(ls /run/user/1000/sway-ipc.*.sock 2>/dev/null | head -1)
export SWAYSOCK
case "$1" in
    on)
        echo 1080p > "$HOME/board/perf_mode"
        sed -i 's/mode 3840x2160@60Hz/mode 1920x1080@60Hz/' \
            "$HOME/kiosk/sway.conf"
        swaymsg output HDMI-A-1 mode 1920x1080@60Hz
        systemctl --user restart snowd lightsd portraitd
        echo "perf mode: on (1920x1080@60)"
        ;;
    off)
        rm -f "$HOME/board/perf_mode"
        sed -i 's/mode 1920x1080@60Hz/mode 3840x2160@60Hz/' \
            "$HOME/kiosk/sway.conf"
        swaymsg output HDMI-A-1 mode 3840x2160@60Hz
        systemctl --user restart snowd lightsd portraitd
        echo "perf mode: off (3840x2160@60)"
        ;;
    ""|status)
        if [ -f "$HOME/board/perf_mode" ]; then
            echo "perf mode: on ($(cat "$HOME/board/perf_mode"))"
        else
            echo "perf mode: off"
        fi
        grep 'output HDMI-A-1 mode' "$HOME/kiosk/sway.conf"
        ;;
    *)
        echo "usage: set_perf.sh [on|off|status]" >&2
        exit 1
        ;;
esac
