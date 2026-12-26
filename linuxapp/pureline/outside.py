"""A way out beside the tunnel, only for asking about this computer's own membership.

A blocked or removed computer gets no answer through the tunnel, so without this it would never
learn that its level was raised or that it was removed.
"""
import socket
from pathlib import Path

from .network import INTERFACE


def networks(table=None):
    """The other connections that lead out, the preferred one first. The tunnel's own route is in a table of its own."""
    lines = (table or Path("/proc/net/route").read_text()).splitlines()[1:]
    found = [(int(fields[6]), fields[0]) for fields in map(str.split, lines)
             if fields[1] == fields[7] == "00000000" and fields[0] != INTERFACE]
    return [name for _, name in sorted(found)]


def connect(host, port, known=""):
    # The known address first, because looking a name up may wait long when the tunnel does not answer.
    # An old address is safe to try: the server still has to prove its name with its certificate.
    failure = OSError("no way out")
    for find in (lambda: known, lambda: socket.getaddrinfo(host, port, socket.AF_INET)[0][4][0]):
        try:
            address = find()
        except OSError as error:
            failure = error
            continue
        for network in networks() if address else ():
            link = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                link.settimeout(4)
                link.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, network.encode())
                link.connect((address, port))
                return link
            except OSError as error:
                link.close()
                failure = error
    raise failure
