"""A staged release beside the live one, for real browsing before activation.

Run as the service user: python -B serve_beside.py RELEASE_DIR PROXY_PORT RELAY_PORT [ENGINE_RELEASE_DIR]
With ENGINE_RELEASE_DIR an older release is judged by that release's engine, so that only the
proxies are compared and the live engine is left alone.
It listens on loopback only and has its own certificate, caches, relay and video service.
Ends on SIGTERM, or when its standard input closes (so it never outlives the ssh session).
"""
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

B = pathlib.Path("/srv/pureline-poc")
# Environments are replaced, never changed in place, so that going back is only a path.
VENV = pathlib.Path(os.environ.get("PURELINE_VENV", "/srv/pureline-poc/.venv-20261226b"))
LIVE_PORTS = {18220, 18240, 18530}
ADDONS = ("media_route.py", "modal_addon.py", "video_addon.py", "network_policy.py",
          "transport_diagnostics_v3.py", "pureline_health.py")


def awake(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3)
    except urllib.error.HTTPError as error:
        return error.code == 403  # awake, and it refuses a caller without the secret
    except OSError:
        pass
    return False


def main(release, port, relay, engine=None):
    release = pathlib.Path(release).resolve()
    engine = pathlib.Path(engine or release).resolve()
    assert not {int(port), int(relay)} & LIVE_PORTS, "those ports belong to the live service"
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    running = []
    with tempfile.TemporaryDirectory(prefix="pureline-beside-") as folder:
        tmp = pathlib.Path(folder)
        with socket.socket() as spare:
            spare.bind(("127.0.0.1", 0))
            video = str(spare.getsockname()[1])
        config = (release / "production.toml").read_text()
        for old, new in ((f"/srv/pureline-poc/cache/{release.name}/decisions.sqlite3", tmp / "decisions.sqlite3"),
                         ("/srv/pureline-poc/cache/verdicts/verdicts.sqlite3", tmp / "verdicts.sqlite3"),
                         (f"/srv/pureline-poc/diagnostics/{release.name}", tmp / "diagnostics")):
            assert config.count(old) == 1, old  # never write into the live cache
            config = config.replace(old, str(new))
        (tmp / "diagnostics").mkdir()
        (tmp / "proxy.toml").write_text(config)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PURELINE_RELAY_PORT=relay, PURELINE_VIDEO_PORT=video,
                   MODAL_CONFIG_PATH="/home/chatgpt-agent/.modal.toml",
                   PURELINE_RUNTIME_MANIFEST_ID=json.loads((release / "runtime-manifest.json").read_text())["identity"],
                   PURELINE_TRANSPORT_DIAGNOSTICS_PATH=str(tmp / "transport.json"),
                   PURELINE_TRANSPORT_LIFECYCLE_PATH=str(tmp / "stop.json"))

        def start(*command, **more):
            running.append(subprocess.Popen(["nice", "-n", "10", *map(str, command)], env=env,
                                            stdin=subprocess.DEVNULL, **more))

        try:
            start(B / "modal-client/.venv/bin/python", "-B", engine / "modal_relay.py",
                  cwd=B / "modal-client", stdout=subprocess.DEVNULL)
            start(B / "video-gate/venv-2/bin/python", "-B", release / "gateway.py", stdout=subprocess.DEVNULL)
            # Not the release's relay_wait.py: that one always asks the live relay.
            assert any(awake(relay) or threading.Event().wait(1) for _ in range(130)), "relay did not start"
            options = (f"confdir={tmp}/certs", f"local_image_filter_config={tmp}/proxy.toml", "flow_detail=0",
                       "connection_strategy=lazy", "ssl_insecure=false", "pureline_http3_mode=tcp",
                       "pureline_quic_fast_reject=true")
            start(VENV / "bin/mitmdump", "--mode", f"regular@127.0.0.1:{port}", "-q",
                  *(x for o in options for x in ("--set", o)), *(x for a in ADDONS for x in ("-s", release / a)))
            print("READY", flush=True)
            sys.stdin.read()
        finally:
            codes = [p.poll() for p in running]  # all None while everything still runs
            print("ENDED", codes, flush=True)
            for p in reversed(running):
                p.terminate()
            for p in running:
                try:
                    p.wait(15)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    main(*sys.argv[1:5])
