#!/bin/bash
# musepi kiosk session launcher: runs sway on the physical TV output.
# Invoked from ~/.profile when technick logs in on tty1 — which at boot
# is the getty autologin (see the getty@tty1 override). Lives on the Pi
# as ~/kiosk/start-sway.sh; this is the repo copy.
# Log: ~/kiosk/sway.log. If sway exits, getty respawns the login and
# this runs again — a natural restart loop.
export XDG_RUNTIME_DIR=/run/user/1000
export XDG_SESSION_TYPE=wayland
exec sway -c "$HOME/kiosk/sway.conf" >>"$HOME/kiosk/sway.log" 2>&1
