#!/bin/bash
# musePi browser mule — Ungoogled Chromium under cage (headless virtual screen)
# FINAL recipe proven 2026-11-13 (bisected launch deaths to ONE bad flag value:
# --autoplay-policy=user-required is invalid and kills this build at startup;
# the correct strict value is document-user-activation-required).
# Diet: images OFF (blink), autoplay blocked, process-per-site, renderer cap 2,
# JS heap cap 256MB, uBlock Origin loaded, Memory Saver = Maximum (profile pref
# performance_tuning.high_efficiency_mode_aggressiveness=2).
# Untested leftovers (were only ever in runs that also had the bad autoplay
# value, so probably innocent but NOT proven): --disk-cache-size,
# --disable-background-networking, --mute-audio.
# Lives on the Pi as ~/launch-mule.sh; this is the repo copy.
mkdir -p /tmp/mule-xdg && chmod 700 /tmp/mule-xdg
export XDG_RUNTIME_DIR=/tmp/mule-xdg
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1
EXT=/home/technick/.var/app/io.github.ungoogled_software.ungoogled_chromium/config/chromium/extensions-src/ublock0
# stale-singleton cleanup (2026-11-26): a crashed GUI browser leaves a
# SingletonLock naming pid 2, which always "exists" inside a fresh flatpak
# sandbox, so Chromium concludes the shared profile is in use and exits
# silently. Only clean when no chrome is running at all.
if ! pgrep -x chrome >/dev/null 2>&1; then
  rm -f /home/technick/.var/app/io.github.ungoogled_software.ungoogled_chromium/config/chromium/Singleton{Lock,Socket,Cookie}
fi
dbus-run-session -- cage -- flatpak run io.github.ungoogled_software.ungoogled_chromium \
  --ozone-platform=wayland \
  --disable-dev-shm-usage \
  --remote-debugging-port=9222 --remote-debugging-address=127.0.0.1 \
  --disable-features=DisableLoadExtensionCommandLineSwitch,Translate,MediaRouter,OptimizationHints \
  --load-extension="$EXT" \
  --blink-settings=imagesEnabled=false \
  --autoplay-policy=document-user-activation-required \
  --process-per-site \
  --renderer-process-limit=2 \
  --js-flags=--max-old-space-size=256 \
  about:blank
