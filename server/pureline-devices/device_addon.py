"""Give every connection its device's level. Load before the other add-ons."""
import asyncio
import ipaddress
import logging
import os
import sys
from pathlib import Path

from mitmproxy import ctx
from mitmproxy.proxy.layers import TCPLayer, UDPLayer
from mitmproxy.proxy.layers.modes import TransparentProxy
from mitmproxy.proxy.mode_specs import ProxyMode, TunMode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from registry import Levels

CHECK_SECONDS = 1.0
TUNNEL_DNS = ("10.0.0.53", 53)
HEALTH = ("192.0.2.2", 80)
# Devices arrive through the kernel's WireGuard, so the rest of the proxy (its DNS, the
# health page) must treat them as it treats its own WireGuard clients.
WIREGUARD = ProxyMode.parse("wireguard")


def allowed_target(address):
    """The proxy itself can reach this server's private services; devices must not."""
    if address in (TUNNEL_DNS, HEALTH):
        return True
    try:
        ip = ipaddress.ip_address(address[0])
        return ip.is_global and not ip.is_multicast
    except (ValueError, TypeError, IndexError):
        return False


class PurelineDevices:
    def __init__(self, path=None):
        self.levels = Levels(path or os.environ["PURELINE_DEVICES_DB"])
        self.task = None
        self.refresh()  # Load the initial snapshot before accepting connections.

    def running(self):
        self.task = asyncio.create_task(self.watch())

    def done(self):
        if self.task:
            self.task.cancel()

    async def watch(self):
        while True:
            self.refresh()
            await asyncio.sleep(CHECK_SECONDS)

    def refresh(self):
        try:
            changed = self.levels.refresh()
        except Exception as error:
            # The last known levels stay in force; with none known, everything is refused.
            logging.error(f"Device list unavailable: {type(error).__name__}")
            return False
        if changed:
            self.disconnect(changed)
        return True

    @staticmethod
    def disconnect(addresses):
        """Open connections keep the old level and app choices."""
        server = ctx.master.addons.get("proxyserver")
        for handler in list(server.connections.values()) if server else ():
            client = handler.client
            if hasattr(client, "pureline_tun_mode") and client.peername[0] in addresses:
                io = handler.transports.get(client)
                if io is not None and io.handler is not None:
                    io.handler.cancel("device level changed")

    def client_connected(self, client):
        if not isinstance(client.proxy_mode, TunMode):
            return
        client.pureline_tun_mode = client.proxy_mode  # the shutdown check looks for its own listener
        client.proxy_mode = WIREGUARD
        self.refresh()
        level = self.levels.get(client.peername[0])
        server = ctx.master.addons.get("proxyserver")
        handler = server.connections.get(client.id) if server else None
        top = getattr(handler, "layer", None)
        if (level not in ("high", "none") or not isinstance(top, TransparentProxy)
                or not allowed_target(top.context.server.address)):
            client.error = "refused by device policy"
            return
        client.pureline_enrollment = self.levels.enrollments[client.peername[0]]
        if level == "high":
            client.pureline_app_choices = self.levels.choices.get(client.peername[0], {})
            client.pureline_block_undecided = self.levels.undecided[client.peername[0]] != "today"
        if level == "none" and top.context.server.address not in (TUNNEL_DNS, HEALTH):
            # Without filtering there is no reason to open this person's encryption.
            layer = TCPLayer if client.transport_protocol == "tcp" else UDPLayer
            top.context.layers.clear()
            handler.layer = layer(top.context, ignore=True)


addons = [PurelineDevices()] if "PURELINE_DEVICES_DB" in os.environ else []
