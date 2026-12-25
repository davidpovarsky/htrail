"""Asks the filter itself, through the tunnel. The address is reserved and exists nowhere else."""
import http.client
import json
import re
import secrets
import socket
import time

from .network import HEALTH_ADDRESS as ADDRESS, INTERFACE


def ready():
    nonce = secrets.token_hex(16)
    connection = http.client.HTTPConnection(ADDRESS, timeout=6)
    try:
        connection.sock = link = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        link.settimeout(6)
        # Bound to the tunnel, so an answer from any other network can never count.
        link.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, INTERFACE.encode())
        link.connect((ADDRESS, 80))
        connection.request("GET", f"/.well-known/pureline/health?nonce={nonce}",
                           headers={"Accept": "application/json", "Cache-Control": "no-store"})
        answer = connection.getresponse()
        return (answer.status == 200 and "no-store" in (answer.getheader("Cache-Control") or "").lower()
                and valid(answer.read(513), nonce, time.time()))
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def valid(data, nonce, now):
    try:
        answer = json.loads(data)
        return (len(data) <= 512 and answer["schema"] == 1 and answer["nonce"] == nonce and answer["ready"] is True
                and re.fullmatch(r"[0-9a-f]{64}", answer["runtime_manifest"]) is not None
                and abs(now - answer["timestamp"]) <= 15 and answer["coverage"]["ipv4"] == "filtered")
    except (ValueError, KeyError, TypeError):
        return False
