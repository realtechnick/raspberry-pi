#!/bin/sh
# music-loop.sh — loop a theme's background music through PipeWire
# (default sink = the panel's HDMI speakers; mixes cleanly with
# Soloist, which shares the same sink).
#   music-loop.sh /path/to/track.wav   — loop one file
#   music-loop.sh /path/to/tunes/      — cycle every .wav in
#                                        filename order, forever
# Each track's stream volume is asserted to ~/board/music_volume
# (default 0.25) via stream_vol.py: WirePlumber restores ONE
# shared volume for every Music-role stream, and report playback
# asserts that same slot to 1.0 — without this, the music would
# come back from every report at full blast. (2026-12-06.)
VOL_FILE="$HOME/board/music_volume"
play() {
  pw-play "$1" &
  pid=$!
  vol=$(cat "$VOL_FILE" 2>/dev/null || echo 0.25)
  python3 "$HOME/announce/stream_vol.py" "$1" "$vol" >/dev/null 2>&1
  wait $pid
}
while true; do
  if [ -d "$1" ]; then
    for f in "$1"/*.wav; do
      play "$f" || sleep 2
    done
  else
    play "$1" || sleep 2
  fi
done
