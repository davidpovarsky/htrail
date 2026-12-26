"""The WireGuard side: one kernel interface for all devices, feeding the proxy's TUN interface.

The proxy's built-in WireGuard server cannot serve several customers: it does not check
which inner address a device uses, so one device could pose as another, and its list of
devices is fixed until a restart. The kernel enforces the address of every key.

One proxy process uses one processor core. With `--parts N` there are N of them, each with
its own TUN interface, and the kernel always gives a device to the same one.
"""
import argparse
import subprocess

from registry import NETWORK

DNS = "10.0.0.53"  # answered inside the proxy
TABLE = 7764  # and the following numbers, one for each part
MARK = 0x70640
SHARES = 16  # devices are dealt out in this many shares, so there cannot be more parts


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


def names(tun, parts):
    """pltun0, pltun1, ... The first is the only one when nothing is divided."""
    if not 1 <= parts <= SHARES:
        raise ValueError(f"between 1 and {SHARES} parts")
    return [tun.rstrip("0123456789") + str(n) for n in range(parts)]


def routes(wg, parts):
    """Which part a device goes to. Undivided this is exactly the rule used since v13."""
    if parts == 1:
        return [("iif", wg, "lookup", str(TABLE), "priority", "100")]
    return [("iif", wg, "fwmark", hex(MARK + n), "lookup", str(TABLE + n), "priority", "100") for n in range(parts)]


def divide(wg, tuns):
    """The nft chain that marks packets by the device's address.

    By address and not by connection: the proxy remembers per device which apps refuse our
    certificate, and it closes a device's connections when its level changes.
    Answers get their part's mark too: where the kernel checks the way back (rp_filter), it
    finds the right interface only with it, and otherwise drops every answer.
    """
    parts = len(tuns)
    if parts == 1:
        return ""
    shares = ", ".join(f"0.0.0.{n} : {hex(MARK + n % parts)}" for n in range(SHARES))
    answers = ", ".join(f'"{tun}" : {hex(MARK + n)}' for n, tun in enumerate(tuns))
    return f"""
  chain divide {{ type filter hook prerouting priority -150;
    iifname "{wg}" meta mark set ip saddr & 0.0.0.{SHARES - 1} map {{ {shares} }};
    iifname != "{wg}" meta mark set iifname map {{ {answers} }}; }}"""


def holes(wg, tuns, port):
    """The host's own firewall rejects forwarding and unknown ports, so these must be let through.

    They only undo that rejection: the table in set_up still decides what a device may reach.
    """
    rules = [rule for tun in tuns for rule in
             (("FORWARD", "-i", wg, "-o", tun, "-j", "ACCEPT"), ("FORWARD", "-i", tun, "-o", wg, "-j", "ACCEPT"))]
    return rules + ([("INPUT", "-p", "udp", "--dport", str(port), "-j", "ACCEPT")] if port else [])


def tear_down(wg, tun, port=0):
    """Remove everything set_up made, however many parts it had; what is missing is fine."""
    tuns = names(tun, SHARES)
    for command in (*(("iptables", "-D", *rule) for rule in holes(wg, tuns, port)),
                    *(("ip", "rule", "del", *rule) for parts in (1, SHARES) for rule in routes(wg, parts)),
                    ("ip", "link", "del", wg), *(("ip", "link", "del", tun) for tun in tuns),
                    ("nft", "delete", "table", "inet", "pureline_devices")):
        subprocess.run(command, capture_output=True, timeout=20)


def set_up(tunnel, tun, user, mtu=1420, parts=1):
    """Create the interfaces and the only path between them. Needs root."""
    wg, tuns = tunnel.interface, names(tun, parts)
    inside = "{ " + ", ".join(f'"{t}"' for t in tuns) + " }"
    run("ip", "link", "add", wg, "type", "wireguard")
    for tun in tuns:
        run("ip", "tuntap", "add", tun, "mode", "tun", "user", user)
    # First, so that no packet can pass before it. Devices reach the proxy and nothing
    # else: not this server, its containers or each other.
    run("nft", "-f", "-", text=f"""table inet pureline_devices {{
  chain input {{ type filter hook input priority -10; iifname "{wg}" drop; iifname {inside} drop; }}
  chain forward {{ type filter hook forward priority -10;
    iifname "{wg}" oifname != {inside} drop; iifname {inside} oifname != "{wg}" drop;
    iifname != "{wg}" oifname {inside} drop; iifname != {inside} oifname "{wg}" drop; }}{divide(wg, tuns)}
}}""")
    for rule in holes(wg, tuns, tunnel.port):
        run("iptables", "-I", rule[0], "1", *rule[1:])
    for name in (wg, *tuns):
        run("sysctl", "-qw", f"net.ipv6.conf.{name}.disable_ipv6=1")
        run("ip", "link", "set", name, "mtu", str(mtu), "up")
    # Loose: replies come back from the internet's addresses through the TUN side.
    run("sysctl", "-qw", f"net.ipv4.conf.{wg}.rp_filter=2", f"net.ipv4.conf.{wg}.forwarding=1",
        *(f"net.ipv4.conf.{tun}.{setting}" for tun in tuns for setting in ("rp_filter=0", "src_valid_mark=1", "forwarding=1")))
    run("ip", "route", "add", str(NETWORK), "dev", wg)
    for n, tun in enumerate(tuns):
        run("ip", "route", "add", "default", "dev", tun, "table", str(TABLE + n))
    for rule in routes(wg, parts):
        run("ip", "rule", "add", *rule)


def main():
    p = argparse.ArgumentParser(description="Create or remove the network of all devices. Needs root.")
    p.add_argument("action", choices=("up", "down"))
    p.add_argument("--interface", default="wgpure0")
    p.add_argument("--tun", default="pltun0")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--user", required=True)
    p.add_argument("--parts", type=int, default=1, help="proxy processes, one for each processor core")
    a = p.parse_args()
    tear_down(a.interface, a.tun, a.port)  # also before "up": a half-made network must not stop the next start
    if a.action == "up":
        try:
            # Keys and devices come from the join service, which alone knows them.
            set_up(Tunnel(a.interface, "", a.port), a.tun, a.user, parts=a.parts)
        except Exception:
            tear_down(a.interface, a.tun, a.port)
            raise


if __name__ == "__main__":
    main()
