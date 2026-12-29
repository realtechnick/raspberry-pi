#!/usr/bin/env python3
"""switchbot_listen.py — passive BLE listener for the SwitchBot outdoor
thermo-hygrometer (W3400010) at 77 Breese St.

The meter is never paired or connected: it broadcasts its readings
inside its BLE advertisements — battery in the service data on UUID
0xFD3D, temperature and humidity in the manufacturer data under
company id 0x0969 (both decodes verified against ground truth on
2026-12-29; see decode_manufacturer). This daemon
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
    """Decode the W3400010's FD3D service-data payload.

    This model only puts a 3-byte header here (verified on the bench
    2026-12-29): [0] device type (0x77 = outdoor meter), [1] state
    byte, [2] battery percent (low 7 bits). The live temperature and
    humidity ride in the manufacturer payload instead.
    """
    if len(data) < 3 or data[0] not in DEVICE_TYPES:
        return None
    return {
        "device_type": DEVICE_TYPES[data[0]],
        "battery_pct": data[2] & 0x7F,
    }


def decode_manufacturer(data, mac):
    """Decode the W3400010 manufacturer payload (company 0x0969).

    Layout (12 bytes, verified against ground truth 2026-12-29 — the
    meter equilibrating from a warm basement to a 65F bedroom):
      [0:6]  the device's own MAC
      [6]    rolling counter (increments per measurement cycle)
      [7]    constant 0x0e on our unit (unassigned)
      [8]    temperature fraction: low nibble = tenths of a degree C
      [9]    temperature integer C: low 7 bits, bit7 set = positive
      [10]   humidity percent (low 7 bits)
      [11]   constant 0x00 on our unit (unassigned)
    """
    if len(data) < 12:
        return None
    if data[0:6] != bytes(int(x, 16) for x in mac.split(":")):
        return None
    temp = (data[9] & 0x7F) + (data[8] & 0x0F) / 10.0
    if not (data[9] & 0x80):
        temp = -temp
    return {
        "temp_c": round(temp, 1),
        "temp_f": round(temp * 9.0 / 5.0 + 32.0, 1),
        "humidity_pct": data[10] & 0x7F,
    }


class Listener:
    def __init__(self, mac, out_path, probe_s):
        self.mac = mac.upper()
        self.out_path = out_path
        self.probe_s = probe_s
        self.latest = {}
        self.last_write = 0.0
        self._last_payload = None
        self._last_emit = 0.0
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
        self.process_props(changed)

    def process_props(self, changed):
        if "ServiceData" not in changed and "ManufacturerData" not in changed \
                and "RSSI" not in changed:
            return
        update = {}
        svc = changed.get("ServiceData", {})
        if FD3D in svc:
            raw = bytes(svc[FD3D])
            part = decode_service(raw)
            if part is not None:
                update.update(part)
            update["service_raw"] = raw.hex()
        man = changed.get("ManufacturerData", {})
        if SWITCHBOT_COMPANY in man:
            raw = bytes(man[SWITCHBOT_COMPANY])
            part = decode_manufacturer(raw, self.mac)
            if part is not None:
                update.update(part)
            update["manufacturer_raw"] = raw.hex()
        if "RSSI" in changed:
            update["rssi"] = int(changed["RSSI"])
        if not update:
            return
        payload_key = (update.get("service_raw"),
                       update.get("manufacturer_raw"))
        now = time.time()
        if payload_key == self._last_payload and now - self._last_emit < 60:
            return  # unchanged reading; heartbeat emit at most once a minute
        self._last_payload = payload_key
        self._last_emit = now
        update["seen_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.latest.update(update)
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

    def adapter_discovering(self):
        try:
            res = self.bus.call_sync(
                "org.bluez", "/org/bluez/hci0",
                "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", ("org.bluez.Adapter1", "Discovering")),
                GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, -1, None)
            return bool(res.unpack()[0])
        except GLib.Error:
            return False

    def poll_once(self):
        # Discovery is a shared adapter resource: another client
        # stopping (a bluetoothctl scan, a probe) can end it under us,
        # and BlueZ then expires the device object. Re-assert it.
        if not self.adapter_discovering():
            try:
                self.start_discovery()
            except GLib.Error:
                pass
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
        self.process_props(changed)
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
