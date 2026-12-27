"""Read-only checks for the running proxy, enrollment service and public app routes."""
import argparse
import json
import secrets
from contextlib import closing
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from pathlib import Path


def proxy_ready(*, require_tables=True, choices_only=False):
    """An older proxy can be healthy while ignoring every app choice."""
    nonce = secrets.token_hex(16)
    try:
        manifest = json.loads(Path(__file__).with_name("runtime-manifest.json").read_text())["identity"]
        with closing(HTTPConnection("127.0.0.1", 18530, timeout=3)) as proxy:
            url = "http://192.0.2.2/.well-known/pureline/health?nonce=" + nonce
            proxy.request("GET", url + ("&choices=1" if choices_only else ""))
            reply = proxy.getresponse()
            if reply.status != 200:
                return False
            body = json.loads(reply.read(513))
        coverage = body["coverage"]
        return (body["nonce"] == nonce and body["ready"] is True and body["runtime_manifest"] == manifest
                and coverage["app_choices"] is True and (not require_tables or coverage["choices_loaded"] is True))
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return False


def check_routes(connect):
    # No credentials and no choice body. Neither request can change a device.
    for method, path in (("GET", "/v1/apps"), ("PUT", "/v1/apps/telegram")):
        with closing(connect()) as conn:
            conn.request(method, path)
            response = conn.getresponse()
            if response.status != 401 or json.loads(response.read(512)) != {"error": "refused"}:
                raise RuntimeError(f"{method} {path} did not reach the app service (HTTP {response.status})")
    # Registry.enroll rejects the key before touching any code, peer or device.
    with closing(connect()) as conn:
        conn.request("POST", "/v1/enroll", b'{"public_key":"!"}', {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 400 or json.loads(response.read(512)) != {"error": "bad_public_key"}:
            raise RuntimeError("POST /v1/enroll did not reach the join service")


def check(stage, host):
    if stage == "routes":
        return check_routes(lambda: HTTPSConnection(host, timeout=10) if host else HTTPConnection("127.0.0.1", 18260, timeout=5))
    if not proxy_ready(require_tables=stage != "proxy"):
        raise RuntimeError("proxy unavailable, mismatched or not enforcing app choices")
    if stage != "proxy":
        check_routes(lambda: HTTPConnection("127.0.0.1", 18260, timeout=5))
    if stage == "public":
        check_routes(lambda: HTTPSConnection(host, timeout=10))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("proxy", "service", "public", "routes"))
    parser.add_argument("--host", help="public HTTPS hostname (required for public)")
    args = parser.parse_args()
    if args.stage == "public" and not args.host:
        parser.error("--host required for public check")
    try:
        check(args.stage, args.host)
    except (RuntimeError, OSError, HTTPException, ValueError) as error:
        raise SystemExit(f"{args.stage} check failed: {error}")
    print(args.stage, "OK")
