#!/bin/sh
# set_perf.sh — set the board's output mode.
#
#   set_perf.sh on      1920x1080@60 output (perf mode).
#                       The compositor's per-frame cost drops
#                       ~4x; overlays run at ~50-60 fps.
#                       Text softens visibly up close.
#   set_perf.sh mid     2560x1440@60 output (Boss, 2026-12-28:
#                       the middle ground). The 4K scene was
#                       the frame-rate wall for the animated
#                       layer (~16 fps); at 1440p the same
#                       draw runs ~28-30 fps, and the glass
#                       stays much crisper than 1080p.
#   set_perf.sh off     back to 3840x2160@60, the full board.
#   set_perf.sh         print the current mode.
#
# State lives in two places, always written together: the
# ~/board/perf_mode file (read by the overlay daemons at
# startup — "1080p"/"1440p" set their surface/buffer sizes)
# and the mode line in ~/kiosk/sway.conf, so a reboot lands
# in the same mode this script set. The live switch is a
# swaymsg mode change plus a restart of the overlay
# services; boardd is untouched.
#
# Known limit: lightsd/portraitd (classic page) still speak
# the old binary contract — they halve for "1080p" and treat
# anything else as native 4K. In mid mode they are stopped
# anyway (droplets page); flip to off/on before the classic
# page if they ever look wrong.
export XDG_RUNTIME_DIR=/run/user/1000
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
SWAYSOCK=$(ls /run/user/1000/sway-ipc.*.sock 2>/dev/null | head -1)
export SWAYSOCK
case "$1" in
    on)
        echo 1080p > "$HOME/board/perf_mode"
        MODESTR=1920x1080@60Hz
        LABEL="on (1920x1080@60)"
        ;;
    mid)
        echo 1440p > "$HOME/board/perf_mode"
        MODESTR=2560x1440@59.951Hz
        LABEL="mid (2560x1440@60)"
        ;;
    off)
        rm -f "$HOME/board/perf_mode"
        MODESTR=3840x2160@60Hz
        LABEL="off (3840x2160@60)"
        ;;
    ""|status)
        if [ -f "$HOME/board/perf_mode" ]; then
            echo "perf mode: $(cat "$HOME/board/perf_mode")"
        else
            echo "perf mode: off"
        fi
        grep 'output HDMI-A-1 mode' "$HOME/kiosk/sway.conf"
        exit 0
        ;;
    *)
        echo "usage: set_perf.sh [on|mid|off|status]" >&2
        exit 1
        ;;
esac
sed -i -E "s/mode [0-9]+x[0-9]+@[0-9.]+Hz/mode $MODESTR/" \
    "$HOME/kiosk/sway.conf"
swaymsg output HDMI-A-1 mode "$MODESTR"
systemctl --user restart snowd lightsd portraitd glassd bubbled
echo "perf mode: $LABEL"
