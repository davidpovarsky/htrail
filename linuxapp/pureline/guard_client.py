"""One packet each way. Only a successful unlock returns a membership."""
import json
import socket
import struct
import time

from . import Problem

SOCKET = "/run/pureline/guard"
LIMIT = 2048
REPLY_LIMIT = 32768


def peer_uid(link):
    return struct.unpack("3i", link.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def ask(action, **values):
    packet = json.dumps(dict(action=action, **values)).encode()
    if len(packet) > LIMIT:
        raise Problem("lock.short" if action == "lock" else "error.system")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as link:
            link.settimeout(1 if action == "state" else 20)
            # A full Unix socket queue reports EAGAIN immediately, even with a timeout.
            deadline = time.monotonic() + 1
            while True:
                try:
                    link.connect(SOCKET)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
            if peer_uid(link) != 0:
                raise Problem("error.system")
            link.sendall(packet)
            answer = json.loads(link.recv(REPLY_LIMIT))
    except (OSError, ValueError):
        raise Problem("error.system") from None
    if isinstance(answer, dict) and (isinstance(answer.get("locked"), bool) or
                                     (action == "unlock" and "receipt" in answer)):
        return answer
    raise Problem(answer if isinstance(answer, str) else "error.system")
