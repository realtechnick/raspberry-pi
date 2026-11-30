# SETUP.md — build order (planned 2026-11-09)

Status: **Steps 0-3 DONE 2026-11-10.** musepi is flashed, updated,
paired, and under Secundo's control (device homelink-fbda44).
Steps 4-7 remain.

0. **Inventory + assembly** — see inventory.md. Heatsinks, fan, case.
1. **Flash** — Raspberry Pi OS Lite (64-bit) via Raspberry Pi Imager on
   the Mac. (Current Lite, verified 2026-11-10: Debian 13 "Trixie" port,
   no desktop environment, ~525 MB download / ~2.9 GB installed,
   kernel 6.18, image dated 6 Oct 2026. In Imager: Choose Device =
   Raspberry Pi 4 → Choose OS → Raspberry Pi OS (other) →
   Raspberry Pi OS Lite (64-bit).) In Imager's customisation settings:
   hostname, Boss's username/password, SSH enabled, network config.
   Minimum card 8 GB; 32 GB preferred. Boot, confirm it answers on
   the LAN.
2. **Baseline OS hygiene** — `apt update && apt full-upgrade`, set
   timezone America/New_York, confirm temperature/throttle state clean
   (`vcgencmd get_throttled` = 0x0 — proves the power supply is honest).
3. **Muse gadget service** — install muse-gadget-sdk/linux
   (install.sh + SDK token from gadgets.muse.ai), pair from the Muse
   phone app (Developer mode > Add Device). From this step on, Secundo
   can run the rest of this list himself via `system.run`.
4. **Pi-hole** — wired Ethernet, DHCP reservation / static IP, router
   DHCP hands out the Pi as sole DNS (secondary blank). Whole-house
   change: schedule the cutover with Boss + Kelsie awake.
5. **Tailscale** — decision point: install as a second door, or leave
   the gadget service as the only remote path. (Also decide Pi vs
   Home Link lane ownership for LAN duties.)
6. **WirePod** — only when a Vector exists. Not before.
7. **Baseline commit** — mirror every config into `configs/`, note
   versions + the Pi's IP/hostname here, commit. This commit is the
   "golden save" the Pi can always be rebuilt to.
