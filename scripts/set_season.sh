#!/bin/sh
# set_season.sh — switch the board's season pack, seamlessly.
#
#   set_season.sh christmas   board wears the christmas pack + its
#                             lofi loop starts
#   set_season.sh off         back to the standard board, music stops
#
# The visual swap needs no restart: board.py reads
# ~/board/season_override on every render, so boardd picks the new
# pack up on its next 30-second cycle (music-mode tiles keep their
# own rhythm). Per-pack extras (music today) start/stop here; a
# future pack adds its own case arm.
export XDG_RUNTIME_DIR=/run/user/1000
case "$1" in
    christmas)
        echo christmas > "$HOME/board/season_override"
        systemctl --user start xmas-music.service
        systemctl --user start lightsd.service
        systemctl --user start snowd.service
        echo "season: christmas"
        ;;
    off|"")
        rm -f "$HOME/board/season_override"
        systemctl --user stop xmas-music.service 2>/dev/null
        systemctl --user stop snowd.service 2>/dev/null
        systemctl --user stop lightsd.service 2>/dev/null
        echo "season: off (standard board)"
        ;;
    *)
        echo "unknown season pack: $1" >&2
        exit 1
        ;;
esac
