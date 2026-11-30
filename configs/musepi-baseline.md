# musepi — baseline snapshot (first boot, 2026-11-10 15:27 EST)

- Board: Raspberry Pi 4 Model B, 1GB RAM
- Hostname: `musepi` · User: `technick` · SSH: `ssh technick@musepi.local`
- SSH host key (ED25519): `SHA256:sloDuVUFDfO4pgv/TRDRiywSAHD2dJmmGsc/3ceQDAE`
- OS: Raspberry Pi OS Lite (64-bit) — Debian 13 (trixie),
  kernel 6.18.50+rpt-rpi-v8, aarch64
- LAN IPv4: 192.168.4.28 (DHCP — reserve before Pi-hole step)
- LAN IPv6: fdfd:dc2b:380f:1:9afe:54ff:fe90:565c
- RAM: 905Mi visible, 162Mi used at idle, 743Mi available; swap 904Mi
- Disk: 29G root, 2.8G used / 25G free (32GB kit microSD, auto-expanded)
- Temp at idle (minutes after first boot): 33.6°C
- Throttle/undervoltage: `get_throttled` = 0x0 (kit power adapter honest)
- Timezone: America/New_York (set in Imager)
- Muse gadget: node `homelink-fbda44`, BLE name MuseGadgetFBDA44,
  service v0.1.0 — PAIRED 2026-11-10, Secundo control verified live
  (device.health + system.run round-trip, exit 0)
- Cooling: heatsinks fitted; fan on 3.3V GPIO pin (quiet mode);
  idle temp 33.6-36.0°C across the first session
- **Stress test 2026-11-10 (4x python FPU burners, all cores 99.9%):**
  36.0°C idle → 65.7°C @60s → 73.5°C @120s → 79.3°C @180s (still
  full 1.8GHz, unthrottled) → **81.3°C peak @240s**, where the 80°C
  soft temp limit engaged (get_throttled 0x80008; clock nudged to
  ~1.78GHz, no cliff). After stop: 72.5°C within seconds, 54.5°C
  at ~1 min. Verdict: heatsinks + 3.3V fan give ~3 minutes of full
  100% load before the soft limit even blinks — far beyond anything
  the planned services will ever ask.
- Pairing gotcha (solved): rfkill soft-blocks Bluetooth out of the
  box. Fix: `sudo rfkill unblock bluetooth`, restart bluetooth
  service if power-on returns Busy, then `sudo musegadget pair`.
