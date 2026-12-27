"""One packet each way. The guard answers only with a lock state or a problem."""
import json
import socket

from . import Problem

SOCKET = "/run/pureline/guard"
LIMIT = 2048


def ask(action, **values):
    packet = json.dumps(dict(action=action, **values)).encode()
    if len(packet) > LIMIT:
        raise Problem("lock.short" if action == "lock" else "error.system")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as link:
            link.settimeout(15 if action == "lock" else 1)
            link.connect(SOCKET)
            link.sendall(packet)
            answer = json.loads(link.recv(128))
    except (OSError, ValueError):
        raise Problem("error.system") from None
    if isinstance(answer, bool):
        return answer
    raise Problem(answer if isinstance(answer, str) else "error.system")
