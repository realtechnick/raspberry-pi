#!/bin/bash
# GUI browser launcher — the fix for the 2026-11-26 triple-browser wedge,
# when queued Super+B presses launched three raw Chromium instances and
# swap-thrashed the 1GB Pi until even the gadget channel timed out.
# ONE instance max. Diet flags come from the proven mule recipe, except
# images stay ON — this browser is for human eyes (sign-ins, visual
# checks), not scraping. uBlock Origin rides along via the mule's recipe:
# the unpacked extension lives in the profile's extensions-src, and
# Ungoogled Chromium refuses --load-extension unless the
# DisableLoadExtensionCommandLineSwitch feature is disabled first.
# Lives on the Pi as ~/gui/browser.sh; this is the repo copy.
#
# Guard logic (v3, 2026-11-26 — every line learned the hard way):
#  - The mule and this GUI share ONE Chromium profile; they can never
#    overlap. If the mule is up (its chrome carries
#    --remote-debugging-port), hands off entirely.
#  - A healthy GUI browser = chrome processes AND a window in sway's
#    tree. Processes with NO window = a corpse from a crash or unclean
#    exit; it blocks everything (this guard sees processes, Chromium's
#    singleton sees a "live" owner), so clear it and start fresh.
#  - Flatpak pid namespaces make stale SingletonLock files fatal: the
#    lock names pid 2, which always "exists" in a fresh sandbox, so a
#    new instance concludes the profile is in use and exits silently.
#    Any launch with no chrome running first deletes the stale files.
UD=$HOME/.var/app/io.github.ungoogled_software.ungoogled_chromium/config/chromium
if pgrep -a -x chrome | grep -q 'remote-debugging-port'; then
  exit 0
fi
if pgrep -x chrome >/dev/null 2>&1; then
  tree=$(swaymsg -t get_tree 2>/dev/null)
  case "$tree" in
    *[Cc]hromium*) exit 0 ;;
    "") exit 0 ;;
    *) pkill -9 -x chrome; sleep 1 ;;
  esac
fi
rm -f "$UD/SingletonLock" "$UD/SingletonSocket" "$UD/SingletonCookie"
exec flatpak run io.github.ungoogled_software.ungoogled_chromium \
  --ozone-platform=wayland \
  --disable-dev-shm-usage \
  --process-per-site \
  --renderer-process-limit=2 \
  --js-flags=--max-old-space-size=256 \
  --disable-features=DisableLoadExtensionCommandLineSwitch \
  --load-extension=$HOME/.var/app/io.github.ungoogled_software.ungoogled_chromium/config/chromium/extensions-src/ublock0 \
  about:blank
