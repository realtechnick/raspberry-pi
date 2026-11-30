#!/bin/bash
# musepi virtual GUI — ON. Starts a headless sway desktop (1920x1200, exists
# only in memory; no physical monitor) with wayvnc serving it on localhost.
# Connect from the Mac through an SSH tunnel (see the printed instructions).
# Mirrors the proven mule recipe: own XDG_RUNTIME_DIR, WLR headless backend,
# dbus-run-session. Lives on the Pi as ~/gui-on.sh; this is the repo copy.
# Staged 2026-11-26; needs one sudo install first (wayvnc sway foot).

GUI_DIR="$HOME/gui"
RUNTIME=/tmp/gui-xdg
LOG="$GUI_DIR/gui.log"

missing=""
for b in sway foot wayvnc; do
  command -v "$b" >/dev/null 2>&1 || missing="$missing $b"
done
if [ -n "$missing" ]; then
  echo "GUI stack not installed yet (missing:$missing ). One-time install, run on musepi:"
  echo "  sudo apt install -y wayvnc sway foot"
  exit 1
fi

if pgrep -x sway >/dev/null 2>&1; then
  echo "GUI is already running."
else
  mkdir -p "$GUI_DIR" "$RUNTIME" && chmod 700 "$RUNTIME"
  export XDG_RUNTIME_DIR="$RUNTIME"
  export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1
  setsid nohup dbus-run-session -- sway -c "$GUI_DIR/sway.conf" >>"$LOG" 2>&1 &
  # wait for sway and the VNC listener
  ok=0
  for i in $(seq 1 20); do
    sleep 1
    if pgrep -x sway >/dev/null 2>&1 && ss -tln 2>/dev/null | grep -q '127.0.0.1:5900'; then ok=1; break; fi
  done
  if [ "$ok" != 1 ]; then
    echo "GUI did not come up cleanly — check the log: tail -20 $LOG"
    exit 1
  fi
  echo "GUI is up: sway + wayvnc on 127.0.0.1:5900 (log: $LOG)"
fi

cat <<'EOF'

Connect from your Mac:
  1) In a Mac terminal, open the tunnel (leave it running):
       ssh -L 5900:127.0.0.1:5900 technick@musepi.local -N
  2) Finder -> Go -> Connect to Server ->  vnc://localhost
Inside the GUI: Super+Return = terminal, Super+B = browser (one only, guarded), Super+X = close window.
Turn it off with:  ~/gui-off.sh
EOF
