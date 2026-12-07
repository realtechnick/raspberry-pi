#!/bin/sh
# Play Boss's song at full volume with the christmas loop paused;
# the loop resumes when the song ends. (2026-12-06.)
export XDG_RUNTIME_DIR=/run/user/1000
TUNES=$(pgrep -f 'pw-play.*themes/christmas/tune[s]' | head -1)
[ -n "$TUNES" ] && kill -STOP $TUNES
# wake the suspended HDMI sink with silence first, so the wake-up
# does not eat the song's opening (Boss, 2026-12-06)
pw-play /home/technick/announce/preroll1.wav
pw-play "$1" &
PID=$!
python3 /home/technick/announce/stream_vol.py '!tunes' 1.0
wait $PID
[ -n "$TUNES" ] && kill -CONT $TUNES
