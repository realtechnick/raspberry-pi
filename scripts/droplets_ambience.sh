#!/bin/bash
# Droplets board background ambience (Boss, 2026-12-16): loops
# the PS2 home ambience while — and only while — the droplets
# page is on the panel, and only during panel hours (08:00-23:00,
# matching panel-on/panel-off). Started by
# droplets-ambience.service; idles silently otherwise.
# The audio file itself is NOT in git (44 MB, and a rip): it
# lives in the Supabase `droplets` bucket and on the Pi at
# ~/board/droplets/ambience.m4a, fetched via a signed URL.
AMBIENCE="$HOME/board/droplets/ambience.opus"
PAGE="$HOME/board/page_override"
VOL=1.00
# pin the HDMI sink by name: left to WirePlumber's restore
# logic, pw-play landed on the analog fallback output and
# the ambience played into nothing (Boss, 2026-12-17)
TARGET="alsa_output.platform-fef00700.hdmi.hdmi-stereo"

gate() {
  [ -f "$PAGE" ] && grep -qx droplets "$PAGE" || return 1
  h=$((10#$(date +%H)))
  [ "$h" -ge 8 ] && [ "$h" -lt 23 ]
}

while true; do
  if gate && [ -f "$AMBIENCE" ]; then
    pw-play --volume "$VOL" --target "$TARGET" "$AMBIENCE" &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
      gate || { kill "$pid" 2>/dev/null; break; }
      sleep 5
    done
    wait "$pid" 2>/dev/null
  else
    sleep 5
  fi
done
