#!/bin/bash
# Keep wayvnc alive for the kiosk session. If the TV is off when the
# session starts, wayvnc can exit for lack of an output; this loop
# retries until it sticks, and revives it after a crash. Started by
# the exec line in ~/kiosk/sway.conf. Lives on the Pi as
# ~/kiosk/wayvnc-loop.sh; this is the repo copy.
while true; do
  wayvnc --render-cursor -C "$HOME/gui/wayvnc-config"
  sleep 5
done
