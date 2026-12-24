"""The WireGuard side: one kernel interface for all devices, feeding the proxy's TUN interface.

The proxy's built-in WireGuard server cannot serve several customers: it does not check
which inner address a device uses, so one device could pose as another, and its list of
devices is fixed until a restart. The kernel enforces the address of every key.
"""
import subprocess

from registry import NETWORK

DNS = "10.0.0.53"  # answered inside the proxy
TABLE = "7764"


def run(*command, text=None):
    done = subprocess.run(command, input=text, text=True, capture_output=True, timeout=20)
    if done.returncode:
        raise RuntimeError(f"{command[0]} {command[1] if len(command) > 1 else ''} failed: {done.stderr.strip()[:200]}")
    return done.stdout.strip()


def config(private_key, port, peers):
    lines = ["[Interface]", f"PrivateKey = {private_key}", f"ListenPort = {port}"]
    for key, address in peers:
        lines += ["[Peer]", f"PublicKey = {key}", f"AllowedIPs = {address}/32"]
    return "\n".join(lines) + "\n"


class Tunnel:
    def __init__(self, interface, private_key, port, wg="wg"):
        self.interface, self.private_key, self.port, self.wg = interface, private_key, port, wg

    def public_key(self):
        return run(self.wg, "pubkey", text=self.private_key + "\n")

    def sync(self, peers):
        # syncconf changes only what differs, so connected devices keep their session. It
        # clears the server key when it is left out, hence the full file, on stdin only.
        run(self.wg, "syncconf", self.interface, "/dev/stdin", text=config(self.private_key, self.port, peers))


def set_up(tunnel, tun, user, mtu=1420):
    """Create both interfaces and the only path between them. Needs root."""
    wg = tunnel.interface
    run("ip", "link", "add", wg, "type", "wireguard")
    run("ip", "tuntap", "add", tun, "mode", "tun", "user", user)
    # First, so that no packet can pass before it. Devices reach the proxy and nothing
    # else: not this server, its containers or each other.
    run("nft", "-f", "-", text=f"""table inet pureline_devices {{
  chain input {{ type filter hook input priority -10; iifname {{ "{wg}", "{tun}" }} drop; }}
  chain forward {{ type filter hook forward priority -10;
    iifname "{wg}" oifname != "{tun}" drop; iifname "{tun}" oifname != "{wg}" drop;
    iifname != "{wg}" oifname "{tun}" drop; iifname != "{tun}" oifname "{wg}" drop; }}
}}""")
    for name in (wg, tun):
        run("sysctl", "-qw", f"net.ipv6.conf.{name}.disable_ipv6=1")
        run("ip", "link", "set", name, "mtu", str(mtu), "up")
    # Loose: replies come back from the internet's addresses through the TUN side.
    run("sysctl", "-qw", f"net.ipv4.conf.{tun}.rp_filter=0", f"net.ipv4.conf.{wg}.rp_filter=2",
        f"net.ipv4.conf.{wg}.forwarding=1", f"net.ipv4.conf.{tun}.forwarding=1")
    run("ip", "route", "add", str(NETWORK), "dev", wg)
    run("ip", "route", "add", "default", "dev", tun, "table", TABLE)
    run("ip", "rule", "add", "iif", wg, "lookup", TABLE, "priority", "100")
