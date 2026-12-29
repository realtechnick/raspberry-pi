#!/usr/bin/env python3
"""switchbot_listen.py — passive BLE listener for the SwitchBot outdoor
thermo-hygrometer (W3400010) at 77 Breese St.

The meter is never paired or connected: it broadcasts temperature,
humidity and battery inside its BLE advertisements (service data on
UUID 0xFD3D, manufacturer data under company id 0x0969). This daemon
asks BlueZ (over the system D-Bus) for duplicate-data discovery,
watches the one device address we care about, decodes each fresh
advertisement, and keeps the latest reading in
~/board/sensors/switchbot.json (atomic replace).

No pairing, no connection, no writes to the device. Stdlib + PyGObject
(gi) only — both ship with Pi OS.

Usage:
  switchbot_listen.py [--mac CD:1B:40:C6:57:69] [--out PATH]
                      [--probe SECONDS]   # print every decode, then exit
"""
import argparse
import json
import os
import signal
import sys
import time

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

FD3D = "0000fd3d-0000-1000-8000-00805f9b34fb"
SWITCHBOT_COMPANY = 0x0969
DEVICE_TYPES = {0x54: "meter-indoor", 0x77: "meter-outdoor"}


def decode_service(data):
    """Decode a SwitchBot meter FD3D service-data payload.

    Layout (SwitchBot meter family, 6 bytes):
      [0] device type (0x54 indoor meter, 0x77 outdoor meter)
      [1] group / state byte
      [2] battery percent (low 7 bits)
      [3] temperature fraction: low nibble = tenths, bit7 = positive sign
      [4] temperature integer part
      [5] humidity percent (low 7 bits)
    Returns a dict or None if the payload is not a meter reading.
    """
    if len(data) < 6 or data[0] not in DEVICE_TYPES:
        return None
    battery = data[2] & 0x7F
    temp = data[4] + (data[3] & 0x0F) / 10.0
    if not (data[3] & 0x80):
        temp = -temp
    return {
        "device_type": DEVICE_TYPES[data[0]],
        "battery_pct": battery,
        "temp_c": round(temp, 1),
        "temp_f": round(temp * 9.0 / 5.0 + 32.0, 1),
        "humidity_pct": data[5] & 0x7F,
    }


class Listener:
    def __init__(self, mac, out_path, probe_s):
        self.mac = mac.upper()
        self.out_path = out_path
        self.probe_s = probe_s
        self.latest = {}
        self.last_write = 0.0
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

    # -- BlueZ discovery control -------------------------------------
    def _adapter_call(self, method, params=None):
        self.bus.call_sync(
            "org.bluez", "/org/bluez/hci0", "org.bluez.Adapter1", method,
            params, None, Gio.DBusCallFlags.NONE, -1, None)

    def start_discovery(self):
        filt = GLib.Variant("(a{sv})", ({
            "DuplicateData": GLib.Variant("b", True),
            "Transport": GLib.Variant("s", "le"),
        },))
        self._adapter_call("SetDiscoveryFilter", filt)
        self._adapter_call("StartDiscovery")

    def stop_discovery(self):
        try:
            self._adapter_call("StopDiscovery")
        except GLib.Error:
            pass

    # -- event handling ----------------------------------------------
    def on_properties_changed(self, conn, sender, path, iface, sig, params, _):
        if not path.endswith("dev_" + self.mac.replace(":", "_")):
            return
        _iface_name, changed, _invalidated = params.unpack()
        if "ServiceData" not in changed and "ManufacturerData" not in changed \
                and "RSSI" not in changed:
            return
        svc = changed.get("ServiceData", {})
        reading = None
        if FD3D in svc:
            raw = bytes(svc[FD3D])
            reading = decode_service(raw)
            if reading is not None:
                reading["service_raw"] = raw.hex()
        man = changed.get("ManufacturerData", {})
        if reading is None and SWITCHBOT_COMPANY in man:
            # keep the raw manufacturer payload for later decoding work
            self.latest["manufacturer_raw"] = bytes(
                man[SWITCHBOT_COMPANY]).hex()
        if "RSSI" in changed:
            self.latest["rssi"] = int(changed["RSSI"])
        if reading is None:
            return
        reading["rssi"] = self.latest.get("rssi")
        if "manufacturer_raw" in self.latest:
            reading["manufacturer_raw"] = self.latest["manufacturer_raw"]
        reading["seen_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.latest.update(reading)
        self.emit()

    def emit(self):
        line = json.dumps(self.latest, sort_keys=True)
        if self.probe_s:
            print(line, flush=True)
            return
        now = time.time()
        if now - self.last_write >= 5:  # at most one file write per 5 s
            self.last_write = now
            tmp = self.out_path + ".tmp"
            os.makedirs(os.path.dirname(self.out_path), exist_ok=True)
            with open(tmp, "w") as f:
                f.write(line + "\n")
            os.replace(tmp, self.out_path)

    # -- polling -------------------------------------------------------
    def device_path(self):
        return "/org/bluez/hci0/dev_" + self.mac.replace(":", "_")

    def poll_once(self):
        """Read BlueZ's cached properties for our device and emit on
        change. BlueZ only signals PropertiesChanged when a value
        actually moves, so this poll is what guarantees a current
        reading for a sensor whose payload can sit still for minutes.
        """
        try:
            res = self.bus.call_sync(
                "org.bluez", self.device_path(),
                "org.freedesktop.DBus.Properties", "GetAll",
                GLib.Variant("(s)", ("org.bluez.Device1",)),
                GLib.VariantType("(a{sv})"), Gio.DBusCallFlags.NONE, -1, None)
        except GLib.Error:
            return True  # device not seen yet; keep polling
        props = res.unpack()[0]
        changed = {}
        for key in ("ServiceData", "ManufacturerData", "RSSI"):
            if key in props:
                changed[key] = props[key]
        self.on_properties_changed(self.bus, "org.bluez", self.device_path(),
                                   None, None,
                                   GLib.Variant("(sa{sv}as)",
                                                ("org.bluez.Device1",
                                                 changed, [])),
                                   None)
        return True

    # -- main ----------------------------------------------------------
    def run(self):
        # find our device's object path via the object manager
        self.bus.signal_subscribe(
            "org.bluez", "org.freedesktop.DBus.Properties",
            "PropertiesChanged", None, None, Gio.DBusSignalFlags.NONE,
            self.on_properties_changed, None)
        self.start_discovery()
        print(f"listening for {self.mac}", flush=True)
        self.poll_once()
        GLib.timeout_add_seconds(5, self.poll_once)
        if self.probe_s:
            GLib.timeout_add_seconds(self.probe_s, self._quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._quit)
        self.loop.run()
        self.stop_discovery()
        return 0

    def _quit(self):
        self.loop.quit()
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mac", default="CD:1B:40:C6:57:69")
    ap.add_argument("--out",
                    default=os.path.expanduser("~/board/sensors/switchbot.json"))
    ap.add_argument("--probe", type=int, default=0,
                    help="print decodes for N seconds, then exit")
    args = ap.parse_args()
    return Listener(args.mac, args.out, args.probe).run()


if __name__ == "__main__":
    sys.exit(main())
