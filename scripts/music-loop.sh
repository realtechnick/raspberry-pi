#!/bin/sh
# music-loop.sh — loop a theme's background music through PipeWire
# (default sink = the panel's HDMI speakers; mixes cleanly with
# Soloist, which shares the same sink).
#   music-loop.sh /path/to/track.wav   — loop one file
#   music-loop.sh /path/to/tunes/      — cycle every .wav in
#                                        filename order, forever
while true; do
  if [ -d "$1" ]; then
    for f in "$1"/*.wav; do
      pw-play "$f" || sleep 2
    done
  else
    pw-play "$1" || sleep 2
  fi
done
