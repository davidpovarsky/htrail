"""Create a fresh isolated lab peer; prints paths only, never credentials."""
import argparse
import json
import os
from pathlib import Path
import mitmproxy_rs


def initialize(runtime, endpoint):
    runtime = Path(runtime)
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    if runtime.is_symlink():
        raise ValueError("runtime must be a dedicated directory")
    os.chmod(runtime, 0o700)
    keys, client = runtime / "wireguard.json", runtime / "client.json"
    if keys.exists() or client.exists():
        raise FileExistsError("refuse to replace existing lab peer")
    values = {"server_key": mitmproxy_rs.wireguard.genkey(), "client_key": mitmproxy_rs.wireguard.genkey()}
    configs = [(keys, values), (client, {"private_key": values["client_key"],
        "public_key": mitmproxy_rs.wireguard.pubkey(values["server_key"]), "endpoint": endpoint,
        "address": "10.0.0.1", "dns": "10.0.0.53", "mtu": 1280})]
    for path, content in configs:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as output:
            json.dump(content, output)
    (runtime / "ca").mkdir(mode=0o700)
    return {"runtime": str(runtime), "wireguard_key_file": str(keys), "client_config": str(client),
            "ca_directory": str(runtime / "ca"), "public_ca_certificate_after_start": str(runtime / "ca/mitmproxy-ca-cert.pem")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--endpoint", required=True)
    arguments = parser.parse_args()
    print(json.dumps(initialize(arguments.runtime, arguments.endpoint)))
