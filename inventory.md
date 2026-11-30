# Inventory — checked 2026-11-09 (partial)

## In hand (Boss confirmed)
- [x] Raspberry Pi 4 Model B, 1GB RAM (kit)
- [x] Case ("cute little" — model unknown)
- [x] Heatsinks
- [x] Cooling fan
- [x] HDMI to micro-HDMI cable

## Confirmed 2026-11-10 (Boss)
- [x] Power supply — kit includes a power adapter. (Label check for
      5V⎓3A still pending; throttle check at first boot verifies.)
- [x] microSD card — **32GB included in kit.** May be preloaded;
      we reflash with Lite regardless (flashing erases it).
- [x] Way to flash the card from the Mac — Boss has a microSD-to-SD
      adapter for the MacBook Pro's SD slot.

## Still open
- [ ] Ethernet cable — wanted for Pi-hole duty (wired > Wi-Fi for DNS).
- [ ] USB keyboard (any) — for first boot / rescue console via HDMI.

## Assembly notes
- Heatsinks go on BEFORE the case closes.
- Fan wiring: verify against the kit's own instructions before powering
  (typically 5V = pin 4, GND = pin 6 — do not guess blind).
