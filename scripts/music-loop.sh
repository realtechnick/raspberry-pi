#!/bin/sh
# music-loop.sh — loop a theme's background track through PipeWire
# (default sink = the panel's HDMI speakers; mixes cleanly with
# Soloist, which shares the same sink).
#   music-loop.sh /path/to/track.wav
while true; do
    pw-play "$1" || sleep 2
done
