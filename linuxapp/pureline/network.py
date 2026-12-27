"""The tunnel: one WireGuard connection that belongs to NetworkManager.

NetworkManager keeps it, with its key, in a file only the system can read, and brings it back
after a restart. It holds for the whole computer, not only for the person who joined.
"""
import time

from gi.repository import Gio, GLib

from . import Cancelled, Problem

INTERFACE = "pureline"
HEALTH_ADDRESS = "192.0.2.2"
# Fixed, so there is never more than one and it is found again after a reinstall.
UUID = "5a1f6f0e-3c0b-4b8e-9d0e-707572656c69"

_NM = "org.freedesktop.NetworkManager"
_ROOT = "/org/freedesktop/NetworkManager"
_ACTIVE = _NM + ".Connection.Active"
_PROFILE = _NM + ".Settings.Connection"
_TO_DISK, _BLOCK_AUTOCONNECT = 0x1, 0x20


def settings_for(joined, private_key):
    # Without the default route everything would go around the filter.
    if "0.0.0.0/0" not in joined.allowed_ips:
        raise Problem("join.rejected")

    def text(value):
        return GLib.Variant("s", value)

    def number(value):
        return GLib.Variant("u", value)

    # The filter's own two addresses by name too: many home networks use 10.0.0.x, and that nearer
    # route would win over the tunnel's, so names would be asked at home and go around the filter.
    routes = list(dict.fromkeys([*joined.allowed_ips, joined.dns + "/32", HEALTH_ADDRESS + "/32"]))

    def address(value, prefix):
        return GLib.Variant("aa{sv}", [{"address": text(value), "prefix": number(prefix)}])
    return {
        "connection": {"id": text("Pureline"), "uuid": text(UUID), "type": text("wireguard"),
                       "interface-name": text(INTERFACE), "autoconnect": GLib.Variant("b", True)},
        "wireguard": {"private-key": text(private_key), "mtu": number(1280), "peers": GLib.Variant("aa{sv}", [{
            "public-key": text(joined.server_public_key), "endpoint": text(joined.endpoint),
            "persistent-keepalive": number(25), "allowed-ips": GLib.Variant("as", routes)}])},
        # A negative priority with the domain "~." means that no other name server is asked.
        "ipv4": {"method": text("manual"), "address-data": address(joined.address, 32),
                 "dns-data": GLib.Variant("as", [joined.dns]), "dns-search": GLib.Variant("as", ["~."]),
                 "dns-priority": GLib.Variant("i", -100)},
        # The server stops IPv6. Without an address here NetworkManager would add no IPv6 route,
        # and IPv6 would go around the filter. A private address also makes programs prefer IPv4.
        "ipv6": {"method": text("manual"), "address-data": address("fd70:7572:656c::2", 128)},
    }


class Network:
    def __init__(self, interactive=True):
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.interactive = interactive

    def watch(self, changed):
        def properties(bus, sender, path, interface, name, parameters):
            if "ActiveConnections" in parameters.unpack()[1]:
                changed()
        self.bus.signal_subscribe(_NM, "org.freedesktop.DBus.Properties", "PropertiesChanged", _ROOT,
                                  _NM, Gio.DBusSignalFlags.NONE, properties)
        for signal in ("Updated", "Removed"):
            self.bus.signal_subscribe(_NM, _PROFILE, signal, None, None, Gio.DBusSignalFlags.NONE,
                                      lambda *_: changed())

    def profile(self, path=None):
        path = path or self._find()
        if not path:
            raise Problem("lock.notReady")
        settings = self._settings(path, "GetSettings")
        secret = self._settings(path, "GetSecrets", GLib.Variant("(s)", ("wireguard",)))
        settings["wireguard"]["private-key"] = secret["wireguard"]["private-key"]
        # NetworkManager updates this on every successful activation.
        settings["connection"].pop("timestamp", None)
        return GLib.Variant("a{sa{sv}}", settings).print_(True)

    def _settings(self, path, method, values=None):
        # Keep the D-Bus types so addresses, routes and peer settings round-trip unchanged.
        groups = self.bus.call_sync(_NM, path, _PROFILE, method, values, None,
                                    Gio.DBusCallFlags.NONE, 5000).get_child_value(0)
        result = {}
        for name in groups.keys():
            group = groups.lookup_value(name, None)
            result[name] = {key: group.lookup_value(key, None) for key in group.keys()}
        return result

    def restore(self, saved):
        def parse(profile):
            return GLib.Variant.parse(GLib.VariantType("a{sa{sv}}"), profile, None, None)
        path = self._find()
        profile = parse(saved)
        if path:
            try:
                if parse(self.profile(path)).unpack() == profile.unpack():
                    if self.state() == "stopped":
                        self.activate()
                    return
            except (KeyError, GLib.Error):
                pass  # the key itself was removed
            self._call(path, _PROFILE, "Update", GLib.Variant.new_tuple(profile))
        else:
            self._call(_ROOT + "/Settings", _NM + ".Settings", "AddConnection", GLib.Variant.new_tuple(profile))
        self.activate()

    def address(self):
        path, state = self._active()
        if state == "running":
            config = self._property(path, _ACTIVE, "Ip4Config")
            addresses = self._property(config, _NM + ".IP4Config", "AddressData")
            if addresses:
                return addresses[0]["address"]
        return None

    def state(self):
        """"stopped", "starting" or "running"."""
        return self._active()[1]

    def exists(self):
        return self._find() is not None

    def install(self, joined, private_key):
        """Replaces an earlier connection. Does not start it."""
        settings = settings_for(joined, private_key)
        self.remove()
        self._call(_ROOT + "/Settings", _NM + ".Settings", "AddConnection2",
                   GLib.Variant("(a{sa{sv}}ua{sv})", (settings, _TO_DISK | _BLOCK_AUTOCONNECT, {})))

    def start(self):
        self.activate()
        self._settle("running")

    def activate(self):
        path = self._find()
        if path is None:
            raise Problem("error.system")
        self._call(_ROOT, _NM, "ActivateConnection", GLib.Variant("(ooo)", (path, "/", "/")))

    def stop(self):
        path = self._active()[0]
        if path is not None:
            self._call(_ROOT, _NM, "DeactivateConnection", GLib.Variant("(o)", (path,)))
            self._settle("stopped")

    def remove(self):
        path = self._find()
        if path is not None:
            self._call(path, _NM + ".Settings.Connection", "Delete")
            self._settle("stopped")

    def _active(self):
        """(path, state) of our connection while it is up."""
        try:
            for path in self._property(_ROOT, _NM, "ActiveConnections"):
                try:
                    if self._property(path, _ACTIVE, "Uuid") == UUID:
                        state = {1: "starting", 2: "running"}.get(self._property(path, _ACTIVE, "State"))
                        return (path, state) if state else (None, "stopped")
                except GLib.Error:
                    continue  # it ended between the two questions
        except GLib.Error:
            pass  # without NetworkManager there is no tunnel either
        return None, "stopped"

    def _settle(self, wanted, seconds=20):
        end = time.monotonic() + seconds
        while True:
            now = self.state()
            if now == wanted:
                return
            if time.monotonic() > end or (wanted == "running" and now == "stopped"):
                raise Problem("error.system")
            time.sleep(0.2)

    def _find(self):
        try:
            return self._call(_ROOT + "/Settings", _NM + ".Settings", "GetConnectionByUuid",
                              GLib.Variant("(s)", (UUID,)))[0]
        except (Problem, Cancelled):
            return None

    def _property(self, path, interface, name):
        return self.bus.call_sync(_NM, path, "org.freedesktop.DBus.Properties", "Get",
                                  GLib.Variant("(ss)", (interface, name)), GLib.VariantType("(v)"),
                                  Gio.DBusCallFlags.NONE, 5000).unpack()[0]

    def _call(self, path, interface, method, values=None):
        try:
            # Five minutes, because the system may be asking the person for a password.
            flags = Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION if self.interactive else Gio.DBusCallFlags.NONE
            return self.bus.call_sync(_NM, path, interface, method, values, None,
                                      flags, 300_000 if self.interactive else 5000).unpack()
        except GLib.Error as error:
            if (Gio.DBusError.get_remote_error(error) or "").endswith("PermissionDenied"):
                raise Cancelled from None
            raise Problem("error.system") from None
