# raspberry-pi — Boss's Pi 4 baseline

The recipe book for rebuilding Boss's Raspberry Pi from a blank microSD card.
This repo is a **baseline save**: not a disk image, but everything needed to
recreate the Pi's setup from scratch — hardware inventory, build order,
service configs, and restore notes. Home chat: "RasPi Lab" side chat in Muse
(working memory lives there).

## The machine
- Raspberry Pi 4 Model B, **1GB RAM** — Halloween Muse Showdown prize
  (Kelsie's Maddy, 2nd place; arrived 2026-11-09)
- Case + heatsinks + cooling fan, HDMI-to-micro-HDMI cable
- Full checklist: [inventory.md](inventory.md)

## The stack (all services on Raspberry Pi OS Lite, running concurrently)
1. **Muse gadget service** (muse-gadget-sdk/linux) — Secundo's native door:
   paired Muse device; `system.run` / `file.read` / `file.write` /
   `device.health` as the install account (sudo-capable).
2. **Pi-hole** — whole-house DNS filtering + web admin dashboard.
3. **Tailscale** — optional second door (generic VPN/SSH); TBD at setup.
4. **WirePod** — staged; installed only when an Anki Vector exists.
5. **SSH** — Boss's own door + rescue path if the gadget service breaks.

## Rules
- **No secrets in this repo. Ever.** No passwords, no SDK tokens, no Wi-Fi
  credentials. The gadget SDK token lives only on the Pi
  (`/var/lib/musegadget/sdk_token`, root-only) and in Muse's pairing.
- Every config change on the Pi gets mirrored here the same session it is
  made, so the repo and the Pi never drift apart.
- One repo, one `main`. (Boss's standing model.)

## Restore from zero (outline — fleshed out on build day)
1. Flash Raspberry Pi OS Lite with Raspberry Pi Imager (set hostname,
   user, SSH, network in Imager settings).
2. Run through [SETUP.md](SETUP.md) in order — or hand it to Secundo once
   the gadget service is up and let him run it.
3. Re-apply configs from `configs/`.
4. For the TV board system (renderer, daemon, announcements, pantry
   alerts), the operating manual is [BOARD_MANUAL.md](BOARD_MANUAL.md).
