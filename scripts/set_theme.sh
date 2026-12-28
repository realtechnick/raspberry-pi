#!/bin/sh
# set_theme.sh — swap the droplets board theme.
#
#   set_theme.sh warm     the warm theme: warmer, deeper
#                         droplet colors at the same
#                         brightness (Kelsie's approved
#                         middle state, 2026-12-28).
#   set_theme.sh classic  the original pastel theme.
#   set_theme.sh          print the current theme.
#
# State is the ~/board/theme file, read by droplets_feed on
# every render — the swap lands on the next render cycle
# (~a minute), no service restarts. Classic = file absent.
case "$1" in
    warm)
        echo warm > "$HOME/board/theme"
        echo "theme: warm"
        ;;
    classic)
        rm -f "$HOME/board/theme"
        echo "theme: classic"
        ;;
    ""|status)
        if [ -f "$HOME/board/theme" ]; then
            echo "theme: $(cat "$HOME/board/theme")"
        else
            echo "theme: classic"
        fi
        ;;
    *)
        echo "usage: set_theme.sh [warm|classic|status]" >&2
        exit 1
        ;;
esac
