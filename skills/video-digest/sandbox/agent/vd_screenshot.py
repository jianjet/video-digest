#!/usr/bin/env python3
"""vd_screenshot.py - a screenshot of the sandbox VM's desktop on GNOME Wayland (Ubuntu 26.04, GNOME 50), where
gnome-screenshot and the Shell screenshot API refuse background programs. It goes through the desktop's screenshot
portal without a dialog: setup_vm.sh grants that permission once, for programs outside a sandbox.

    python3 vd_screenshot.py <output.png>     run as tester, with the desktop session's D-Bus address
Exit 0 and the PNG at <output.png>, or exit 1 and the reason on stderr.
"""
import shutil
import sys
from urllib.parse import unquote, urlparse

from gi.repository import Gio, GLib

TIMEOUT_MS = 15000


def main(out):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    token = "vd" + str(GLib.random_int_range(100000, 999999))
    sender = bus.get_unique_name().lstrip(":").replace(".", "_")
    request_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
    loop, result = GLib.MainLoop(), {}

    def on_response(_conn, _sender, _path, _iface, _signal, params):
        code, results = params.unpack()
        result["code"], result["uri"] = code, results.get("uri")
        loop.quit()

    bus.signal_subscribe("org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response",
                         request_path, None, Gio.DBusSignalFlags.NO_MATCH_RULE, on_response)
    options = {"handle_token": GLib.Variant("s", token), "interactive": GLib.Variant("b", False),
               "modal": GLib.Variant("b", False)}
    bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                  "org.freedesktop.portal.Screenshot", "Screenshot", GLib.Variant("(sa{sv})", ("", options)),
                  None, Gio.DBusCallFlags.NONE, TIMEOUT_MS, None)
    GLib.timeout_add(TIMEOUT_MS, loop.quit)
    loop.run()
    if result.get("code") != 0 or not result.get("uri"):
        print(f"screenshot refused or timed out: {result}", file=sys.stderr)
        return 1
    path = unquote(urlparse(result["uri"]).path)
    shutil.move(path, out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
