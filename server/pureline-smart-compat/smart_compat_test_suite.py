"""Isolated unit, adaptive TLS, ChatGPT compatibility, and Modal proxy regression suite."""
import asyncio
import concurrent.futures
import io
import ipaddress
import json
import os
import pathlib
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image

B = pathlib.Path("/srv/pureline-poc")
# Environments are replaced, never changed in place, so that going back is only a path.
VENV = pathlib.Path(os.environ.get("PURELINE_VENV", "/srv/pureline-poc/.venv-20261226b"))
GATE = B / "video-gate/venv-2/bin/python"
R = B / "releases/20261227-v21-refused"
OUT_DIR = pathlib.Path(os.environ.get("PURELINE_TEST_OUT", B / "modal-client/v21-refused-20261227"))
MANIFEST = json.loads((R / "runtime-manifest.json").read_text())["identity"]

sys.path.insert(0, str(R))
import tls_compatibility as tc


def run_unit_tests():
    results = {}

    refused = unittest.defaultTestLoader.loadTestsFromNames(
        ["test_tls_catalog.RefusedAddresses", "test_tls_catalog.ChatGPTFiles", "test_tls_catalog.LearnedOpenings"])
    review = unittest.TextTestRunner().run(refused)
    results["refused_addresses"] = review.testsRun > 0 and review.wasSuccessful()

    apple = unittest.defaultTestLoader.loadTestsFromName("test_tls_catalog.ApplePrivateRoot")
    sign_in = unittest.TextTestRunner().run(apple)
    results["apple_private_root"] = sign_in.testsRun > 0 and sign_in.wasSuccessful()

    crl = unittest.defaultTestLoader.loadTestsFromName("test_crl_renewal")
    renewal = unittest.TextTestRunner().run(crl)
    results["crl_renewal"] = renewal.testsRun > 0 and renewal.wasSuccessful()

    # 0. Image files fetched by scripts wait for a place; pages, scripts and data never do.
    from downstream.pureline_addon_candidate import critical_resource
    asks = lambda path, accept="*/*", dest="empty": critical_resource(types.SimpleNamespace(
        path=path, headers={"sec-fetch-dest": dest, "accept": accept}))
    assert not asks("/icons/all.svg?v=2", "application/json, text/plain, */*") and not asks("/a.PNG")
    assert asks("/api/x.svg/list", "application/json") and asks("/a.svg", dest="document") and asks("/x", "text/html")
    results["script_images_are_queued"] = True
    # Only the proxy's own revocation list skips the queue; any other .crl address is judged as before.
    from downstream import pureline_addon_candidate as candidate
    real, tls = candidate.ctx, types.SimpleNamespace(crl_path=lambda: "/mitmproxy-7.crl")
    candidate.ctx = types.SimpleNamespace(master=types.SimpleNamespace(addons={"tlsconfig": tls}))
    try:
        own = lambda path: candidate.own_revocation_list(types.SimpleNamespace(path=path))
        assert own("/mitmproxy-7.crl") and not own("/mitmproxy-8.crl") and not own("/a.png")
        candidate.ctx.master.addons = {}
        assert not own("/mitmproxy-7.crl")
    finally:
        candidate.ctx = real
    results["own_revocation_list_is_not_queued"] = True
    from downstream.pureline_addon_candidate import as_svg_for_scripts
    from mitmproxy import http

    def answered(action, dest, path="/icons.svg"):
        flow = types.SimpleNamespace(request=types.SimpleNamespace(path=path, headers={"sec-fetch-dest": dest}),
                                     metadata={}, response=http.Response.make(200, b"PIXELS", {
                                         "content-type": "image/png", "x-local-image-filter": action}))
        as_svg_for_scripts(flow)
        return flow.response.content
    assert answered("replace", "empty") == b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
    assert b"base64,UElYRUxT" in answered("blur", "empty")
    assert answered("replace", "image") == answered("replace", "empty", "/a.png") == b"PIXELS"
    results["scripts_never_get_png_for_svg"] = True

    from downstream.http_input import image_response
    from downstream.pureline_addon_v2 import PurelineRemoteFilter
    from local_image_filter.domain.models import FilterAction
    from local_image_filter.proxy.filters import ResponseEligibility

    def handled(status, headers, body=b"\x89PNG\r\n\x1a\nrest"):
        seen = []

        class Filter(PurelineRemoteFilter):
            async def inspect(self, content, mime, flow):
                seen.append(mime)
                return types.SimpleNamespace(decision=types.SimpleNamespace(action=FilterAction.BLUR), cache_hit=False,
                                             replacement_bytes=b"BLURRED", replacement_mime_type="image/png", response={})
        f = Filter()
        f.runtime = types.SimpleNamespace(settings=types.SimpleNamespace(section=lambda name: {}))
        f.eligibility = ResponseEligibility({"allowed_content_types": ["image/png"]})
        f.semaphore = object()
        flow = types.SimpleNamespace(request=types.SimpleNamespace(method="GET", headers={}, pretty_host="a.example"),
                                     metadata={}, response=http.Response.make(status, body, headers))
        picture = image_response(flow)
        asyncio.run(f.response(flow))
        return picture, seen, flow.response.status_code, flow.response.content
    png = ["image/png"]
    assert handled(301, {"location": "https://a.example/"}, b"")[:3] == (False, [], 301)
    assert handled(301, {"content-type": "image/png"})[0]
    assert handled(200, {"content-type": "image/png"}) == (True, png, 200, b"BLURRED")
    assert handled(404, {"content-type": "image/png"}) == handled(404, {}) == (True, png, 404, b"BLURRED")
    assert handled(404, {}, b"<html>") == (True, [], 404, b"<html>")
    results["redirects_pass_and_error_pictures_are_judged"] = True

    from downstream.pureline_addon_candidate import PurelineVerifiedFilter, TERMINAL_KEY

    def when_full(status, headers, untyped_free=False):
        f = PurelineVerifiedFilter()
        f.bounds, f.pool = object(), types.SimpleNamespace(closed=False)
        if not untyped_free:
            f.untyped = {str(i) for i in range(24)}
        for i in range(f.header_capacity):
            assert f.admission.try_acquire(f"other{i}", f"client{i}")
        flow = types.SimpleNamespace(id="page", client_conn=types.SimpleNamespace(id="me"), metadata={},
                                     request=types.SimpleNamespace(method="GET", path="/", headers={"sec-fetch-dest": "document"}),
                                     response=http.Response.make(status, b"", headers))
        f.responseheaders(flow)
        return flow.metadata.get(TERMINAL_KEY), flow.response.status_code, len(f.untyped)
    assert when_full(301, {"location": "https://a.example/"}) == (None, 301, 24)
    assert when_full(200, {"content-type": "image/png"}, True)[0] == "image-admission-full"
    assert when_full(200, {"content-type": "application/octet-stream"}, True) == (None, 200, 1)
    assert when_full(200, {"content-type": "application/octet-stream"})[0] == "image-admission-full"
    results["a_full_queue_never_replaces_a_redirect"] = True

    # 1. Valid policy parse
    pol = tc.read_policy(R / "tls-compatibility.json")
    assert pol.revision == 2026122701 and pol.counts["opaque"] == 54 and pol.counts["adaptive"] == 125
    results["policy_parse"] = True

    # 2. Reject invalid schemas: wildcard, duplicate host, duplicate service id, missing source, IP host
    bad_cases = [
        {"schema": 1, "revision": 1, "source": "x", "services": [{"id": "a", "rules": [{"host": "a.com", "mode": "opaque"}]}]},
        {"schema": 2, "revision": 1, "source": "", "services": [{"id": "a", "rules": [{"host": "a.com", "mode": "opaque"}]}]},
        {"schema": 2, "revision": 1, "source": "x", "services": [{"id": "a", "rules": [{"host": "*.chatgpt.com", "mode": "opaque"}]}]},
        {"schema": 2, "revision": 1, "source": "x", "services": [{"id": "a", "rules": [{"host": "1.1.1.1", "mode": "opaque"}]}]},
        {"schema": 2, "revision": 1, "source": "x", "services": [{"id": "a", "rules": [{"host": "a.com", "mode": "opaque"}, {"host": "a.com", "mode": "adaptive"}]}]},
        {"schema": 2, "revision": 1, "source": "x", "services": [{"id": "a", "rules": [{"host": "a.com", "mode": "opaque"}]}, {"id": "a", "rules": [{"host": "b.com", "mode": "opaque"}]}]},
        {"schema": 2, "revision": 1, "source": "x", "services": [{"id": "a", "rules": []}]},
    ]
    for i, bad in enumerate(bad_cases):
        try:
            tc.parse_policy(bad)
            raise AssertionError(f"bad case {i} accepted")
        except ValueError:
            pass
    results["policy_rejects_invalid"] = True

    # 3. Decision & adaptive cache matrix with fake monotonic clock
    now = [1000.0]
    def clock():
        return now[0]

    def fake_resolver(host):
        return {"93.184.216.34"}

    compat = tc.TLSCompatibility(R / "tls-compatibility.json", clock=clock, resolver=fake_resolver)
    compat.refresh()

    def mk_ctx(host_or_ip="93.184.216.34", port=443, client_ip="10.0.0.2", transport="tcp", peer=None, tls_est=False, cid="c1", sni=None):
        client = types.SimpleNamespace(
            transport_protocol=transport, tls_established=tls_est,
            peername=(client_ip, 50000), id=cid, sni=sni
        )
        server = types.SimpleNamespace(address=(host_or_ip, port), peername=peer)
        return types.SimpleNamespace(client=client, server=server)

    # Opaque host checks
    assert compat.decision(mk_ctx("93.184.216.34"), "ios.chat.openai.com") == "opaque"
    assert compat.decision(mk_ctx("ios.chat.openai.com"), "ios.chat.openai.com") == "opaque"
    assert compat.decision(mk_ctx("8.8.8.8"), "ios.chat.openai.com") == "deny"
    assert compat.decision(mk_ctx("127.0.0.1"), "ios.chat.openai.com") == "deny"
    assert compat.decision(mk_ctx("203.0.113.10"), "ios.chat.openai.com") == "deny"
    assert compat.decision(mk_ctx("93.184.216.34", port=80), "ios.chat.openai.com") == "deny"
    assert compat.decision(mk_ctx("93.184.216.34", transport="udp"), "ios.chat.openai.com") == "deny"
    assert compat.decision(mk_ctx("93.184.216.34", peer=("8.8.8.8", 443)), "ios.chat.openai.com") == "deny"
    results["opaque_routing_and_dns_binding"] = True

    # Adaptive host starts as inspect
    host = "cdn.workos.com"
    ctx1 = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid="c1", sni=host)
    assert compat.decision(ctx1, host) == "inspect"

    # Non-cert errors NEVER promote
    for bad_cat in ("timeout", "reset", "network_unreachable", "handshake_failure", "other"):
        for cid in ("n1", "n2", "n3"):
            c = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid=cid, sni=host)
            assert compat.failure(types.SimpleNamespace(conn=c.client, context=c, is_dtls=False), bad_cat) is False
    assert compat.decision(ctx1, host) == "inspect"
    results["non_cert_errors_never_promote"] = True

    # Unknown host NEVER promotes even on unknown_ca
    for cid in ("u1", "u2", "u3"):
        c = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid=cid, sni="unknown.example.org")
        assert compat.failure(types.SimpleNamespace(conn=c.client, context=c, is_dtls=False), "unknown_ca") is False
    assert compat.decision(ctx1, "unknown.example.org") == "inspect"
    results["unknown_host_never_promotes"] = True

    # A drop with no TLS evidence still needs repeats until a success clears it.
    c1 = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid="a1", sni=host)
    assert compat.failure(types.SimpleNamespace(conn=c1.client, context=c1, is_dtls=False), tc.DISCONNECT) is False
    assert compat.decision(c1, host) == "inspect"
    compat.successful_inspection(types.SimpleNamespace(conn=c1.client, context=c1))
    assert compat.snapshot()["adaptive_pending_entries"] == 0
    results["success_clears_pending"] = True

    # A single alert opens only this device. Repeats do not extend the day.
    c1 = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid="p1", sni=host)
    c2 = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid="p2", sni=host)
    assert compat.failure(types.SimpleNamespace(conn=c1.client, context=c1, is_dtls=False), "unknown_ca") is True
    assert compat.failure(types.SimpleNamespace(conn=c1.client, context=c1, is_dtls=False), "unknown_ca") is False
    assert compat.failure(types.SimpleNamespace(conn=c2.client, context=c2, is_dtls=False), "certificate_rejected") is False
    assert compat.decision(c1, host) == "adaptive_opaque"
    # Different device IP remains inspect
    c_other = mk_ctx("93.184.216.34", client_ip="10.0.0.99", cid="o1", sni=host)
    assert compat.decision(c_other, host) == "inspect"
    results["adaptive_promotion_and_device_isolation"] = True

    # Cache TTL expiry
    now[0] += tc.CACHE_TTL + tc.FAIL_WINDOW
    compat.refresh()  # refresh DNS so DNS TTL doesn't expire
    assert compat.decision(c1, host) == "inspect"
    results["adaptive_cache_ttl_expiry"] = True

    # Policy revision install clears cache & rollback restores previous policy
    c3 = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid="r1", sni=host)
    c4 = mk_ctx("93.184.216.34", client_ip="10.0.0.2", cid="r2", sni=host)
    compat.failure(types.SimpleNamespace(conn=c3.client, context=c3, is_dtls=False), "unknown_ca")
    compat.failure(types.SimpleNamespace(conn=c4.client, context=c4, is_dtls=False), "unknown_ca")
    assert compat.decision(c3, host) == "adaptive_opaque"

    newer = tc.Policy(revision=pol.revision + 1, rules={**pol.rules, "blocked.example.com": "deny"}, source="test")
    assert compat.install(newer) is True
    compat.refresh()
    assert compat.snapshot()["adaptive_cache_entries"] == 0
    assert compat.decision(c3, host) == "inspect"
    assert compat.decision(c3, "blocked.example.com") == "deny"
    # Lower/equal revision rejected
    assert compat.install(pol) is False
    # Explicit rollback restores previous policy
    assert compat.rollback() is True
    compat.refresh()
    assert compat.policy.revision == pol.revision
    assert compat.decision(c3, "blocked.example.com") == "inspect"
    results["policy_reload_and_rollback"] = True

    # Any site can send Brotli to this process, and decoders before 1.2.1 could be made to write
    # outside their buffer (CVE-2026-111497). mitmproxy 12.2.3 still asks pip for 1.2.0, so
    # an ordinary reinstall would quietly bring the old one back.
    import brotli
    from downstream.http_input import BoundedContentError, _brotli_decode
    assert tuple(map(int, brotli.__version__.split(".")[:3])) >= (1, 2, 1), brotli.__version__
    # Pillow before 13 has several known ways to write outside its memory from a crafted picture.
    import PIL
    gate = subprocess.check_output([str(GATE), "-c", "import PIL;print(PIL.__version__)"], text=True)
    assert all(int(v.split(".")[0]) >= 13 for v in (PIL.__version__, gate)), (PIL.__version__, gate)
    picture = secrets.token_bytes(200_000) + bytes(400_000)
    packed = brotli.compress(picture, quality=5)
    assert _brotli_decode(packed, 1_000_000) == picture
    for bad, limit in ((packed[:-9], 1_000_000), (packed, 500_000)):
        try:
            _brotli_decode(bad, limit)
        except BoundedContentError:
            continue
        raise AssertionError("a cut or oversized picture was accepted")
    results["libraries_that_open_foreign_data"] = True

    return results


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def curl_probe(proxy, url, ca=None, extra_args=(), timeout=15):
    cmd = ["curl", "-sS", "--noproxy", "", "-x", f"http://127.0.0.1:{proxy}", "--max-time", str(timeout),
           "-o", "/dev/null", "-w", "%{http_code} %{ssl_verify_result}"]
    if ca:
        cmd += ["--cacert", str(ca)]
    cmd += list(extra_args) + [url]
    t = time.monotonic()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 3)
    bits = r.stdout.split()
    return {
        "rc": r.returncode,
        "http": bits[0] if bits else None,
        "ssl_verify": bits[1] if len(bits) > 1 else None,
        "ms": round((time.monotonic() - t) * 1000, 1),
    }


def fetch_full(proxy, url, ca=None, timeout=62):
    cmd = ["curl", "-fsS", "--noproxy", "", "--max-time", str(timeout), "-x", f"http://127.0.0.1:{proxy}", "-D", "-"]
    if ca:
        cmd += ["--cacert", str(ca)]
    t = time.monotonic()
    data = subprocess.check_output(cmd + [url], timeout=timeout + 3)
    h, b = data.split(b"\r\n\r\n", 1)
    if h.startswith(b"HTTP/1.1 200 Connection established"):
        h, b = b.split(b"\r\n\r\n", 1)
    lines = h.decode("latin1").split("\r\n")
    status = int(lines[0].split()[1])
    headers = {k.lower(): v.strip() for k, v in (l.split(":", 1) for l in lines[1:] if ":" in l)}
    return status, headers, b, round((time.monotonic() - t) * 1000, 2)


def get_health(proxy):
    nonce = secrets.token_hex(16)
    status, h, b, ms = fetch_full(proxy, f"http://192.0.2.2/.well-known/pureline/health?nonce={nonce}", timeout=4)
    x = json.loads(b)
    assert status == 200 and x["ready"] is True and x["nonce"] == nonce and x["runtime_manifest"] == MANIFEST
    return x, ms


def run_staging_integration(mode="staging"):
    fixture = B / "official-candidate/fixtures"
    names = ["nature.jpg", "man_portrait_1.jpg", "woman_portrait_1.jpg", "woman_portrait_2.jpg"]
    items = {n: ((fixture / n).read_bytes(), "image/jpeg", "blur" if n.startswith("woman") else "allow") for n in names}
    items["static.svg"] = (b'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="#4488aa"/></svg>', "image/svg+xml", "allow")
    items["normalized.svg"] = (b'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" style="isolation:isolate"><rect width="32" height="32" fill="#4488aa"/></svg>', "image/svg+xml", "allow")
    items["unsafe.svg"] = (b'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><script>void(0)</script><rect width="32" height="32"/></svg>', "image/svg+xml", "replace")

    class Origin(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_GET(self):
            n = self.path.lstrip("/")
            raw, mime, _ = items[n] if n in items else (b"<!doctype html><title>Pureline Smart Compat</title>", "text/html", "")
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    origin = ThreadingHTTPServer(("127.0.0.1", 0), Origin)
    threading.Thread(target=origin.serve_forever, daemon=True).start()
    proc = None
    log_f = gate = None
    report = {"mode": mode, "manifest": MANIFEST, "passed": False}

    try:
        with tempfile.TemporaryDirectory(prefix="pureline-smart-compat-") as tmp:
            d = pathlib.Path(tmp)
            if mode == "staging":
                proxy = free_port()
                env = dict(
                    os.environ,
                    PURELINE_RELAY_PORT=os.environ.get("PURELINE_RELAY_PORT", "18220"),
                    PURELINE_RUNTIME_MANIFEST_ID=MANIFEST,
                    PURELINE_TRANSPORT_DIAGNOSTICS_PATH=str(d / "transport.json"),
                    PURELINE_TRANSPORT_LIFECYCLE_PATH=str(d / "lifecycle.json"),
                    PYTHONDONTWRITEBYTECODE="1",
                )
                conf = d / "proxy.toml"
                conf.write_text((R / "production.toml").read_text().replace("enabled = true", "enabled = false"))
                OUT_DIR.mkdir(parents=True, exist_ok=True)
                log_f = (OUT_DIR / "staging-proxy.log").open("w")
                args = [
                    str(VENV / "bin/mitmdump"),
                    "--mode", f"regular@127.0.0.1:{proxy}",
                    "--set", "confdir=" + str(d / "certs"),
                    "--set", "local_image_filter_config=" + str(conf),
                    "--set", "flow_detail=0",
                    "--set", "connection_strategy=lazy",
                    "--set", "ssl_insecure=false",
                    "--set", "pureline_http3_mode=tcp",
                    "--set", "pureline_quic_fast_reject=true",
                    "-q",
                ]
                for addon in ["media_route.py", "modal_addon.py", "video_addon.py", "network_policy.py", "transport_diagnostics_v3.py", "pureline_health.py"]:
                    args += ["-s", str(R / addon)]
                # The same video service as in production, on a port of its own.
                env["PURELINE_VIDEO_PORT"] = str(free_port())
                gate = subprocess.Popen([str(GATE), "-B", str(R / "gateway.py")],
                                        env=env, stdout=log_f, stderr=subprocess.STDOUT)
                proc = subprocess.Popen(args, env=env, stdout=log_f, stderr=subprocess.STDOUT, start_new_session=True)
                ca = d / "certs/mitmproxy-ca-cert.pem"
            else:
                proxy = 18530
                ca = B / "wg-profile/mitmproxy-ca-cert.pem"

            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                if proc is not None and proc.poll() is not None:
                    raise RuntimeError("staging proxy exited early")
                try:
                    health_before, hms = get_health(proxy)
                    break
                except Exception:
                    time.sleep(0.4)
            else:
                raise TimeoutError("proxy health timeout")

            report["health_before"] = health_before
            cov = health_before["coverage"]
            full = tc.read_policy(R / "tls-compatibility.json", catalog=R / "cloudflare-do-not-inspect.json").counts
            assert cov["tls_passthrough_hosts"] == full["opaque"] and cov["tls_adaptive_hosts"] == full["adaptive"]
            assert cov["tls_policy_revision"] == 2026122701 and cov["opaque_content_inspection"] is False

            # A. ChatGPT core opaque hosts (system CA, NO Pureline CA!)
            core_hosts = [
                "chatgpt.com", "chat.openai.com", "ios.chat.openai.com",
                "ab.chatgpt.com", "api.openai.com", "auth.openai.com", "ws.chatgpt.com",
            ]
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                core_res = list(ex.map(lambda h: curl_probe(proxy, f"https://{h}/"), core_hosts))
            report["chatgpt_core_opaque"] = core_res
            assert all(r["rc"] == 0 and r["ssl_verify"] == "0" and r["http"] != "000" for r in core_res), report["chatgpt_core_opaque"]

            # A2. A subdomain that no exact rule lists: first use may only resolve it.
            curl_probe(proxy, "https://cdn.openai.com/")
            time.sleep(1.5)
            suffix_probe = curl_probe(proxy, "https://cdn.openai.com/")
            report["openai_suffix"] = suffix_probe
            assert suffix_probe["rc"] == 0 and suffix_probe["ssl_verify"] == "0"

            # B. ChatGPT WebSocket Upgrade probe on ws.chatgpt.com (system CA)
            ws_probe = curl_probe(
                proxy, "https://ws.chatgpt.com/",
                extra_args=("-H", "Connection: Upgrade", "-H", "Upgrade: websocket", "-H", "Sec-WebSocket-Version: 13", "-H", "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==")
            )
            report["chatgpt_ws_probe"] = ws_probe
            assert ws_probe["rc"] == 0 and ws_probe["ssl_verify"] == "0"

            # C. Adaptive host:
            # 1) Inspected when client trusts Pureline CA
            ad_host = "cdn.workos.com"
            ad_inspected = curl_probe(proxy, f"https://{ad_host}/", ca=ca)
            # 2) One certificate alert permits the next attempt with the system CA.
            ad_fail1 = curl_probe(proxy, f"https://{ad_host}/")
            ad_after = curl_probe(proxy, f"https://{ad_host}/")
            health_after_ad, _ = get_health(proxy)
            report["adaptive_lifecycle"] = {
                "inspected_with_pureline_ca": ad_inspected,
                "pin_reject_1": ad_fail1,
                "after_promotion_system_ca": ad_after,
                "adaptive_active_count": health_after_ad["coverage"]["tls_adaptive_active"],
            }
            assert ad_inspected["rc"] == 0 and ad_inspected["ssl_verify"] == "0"
            assert ad_fail1["rc"] == 60
            assert ad_after["rc"] == 0 and ad_after["ssl_verify"] == "0" and ad_after["http"] != "000"
            assert health_after_ad["coverage"]["tls_adaptive_active"] >= 1

            # C2. A pinned Gemini backend recovers after its rejections; Google image hosts never do.
            gemini, images = "https://proactivebackend-pa.googleapis.com/", "https://encrypted-tbn0.gstatic.com/"
            # A rejection counts only once the host's address was looked up, in the background. On a
            # busy server four quick tries ended before that, so keep trying for a few seconds.
            gem = [curl_probe(proxy, gemini) for _ in range(4)]
            while gem[-1]["rc"] and len(gem) < 16:
                threading.Event().wait(0.5)
                gem.append(curl_probe(proxy, gemini))
            img = [curl_probe(proxy, images) for _ in range(max(4, len(gem)))]
            report["gemini_lifecycle"] = {"backend": gem, "google_images": img}
            assert gem[0]["rc"] == 60 and gem[-1]["rc"] == 0 and gem[-1]["ssl_verify"] == "0"
            assert all(r["rc"] == 60 for r in img)

            # D. Unapproved host (example.com) NEVER promotes even after 3 rejections
            un_f1 = curl_probe(proxy, "https://example.com/")
            un_f2 = curl_probe(proxy, "https://example.com/")
            un_f3 = curl_probe(proxy, "https://example.com/")
            un_ca = curl_probe(proxy, "https://example.com/", ca=ca)
            report["unapproved_never_promotes"] = {"f1": un_f1, "f2": un_f2, "f3": un_f3, "with_pureline_ca": un_ca}
            assert un_f1["rc"] == 60 and un_f2["rc"] == 60 and un_f3["rc"] == 60
            assert un_ca["rc"] == 0 and un_ca["http"] == "200"

            # E. Modal EU T4 Image Filtering Regression (allow, blur, SVG allow/normalized/unsafe, cache hit)
            def check_img(n):
                raw, mime, expected = items[n]
                status, h, b, ms = fetch_full(proxy, f"http://127.0.0.1:{origin.server_port}/{n}")
                action = h.get("x-local-image-filter")
                assert status == 200 and action == expected, (n, status, action, expected)
                if mime == "image/svg+xml" and action == "allow" and h.get("x-local-image-filter-presentation") != "rasterized_allow":
                    assert b == raw
                elif action == "allow" and mime != "image/svg+xml":
                    assert b == raw
                else:
                    assert b != raw
                    with Image.open(io.BytesIO(b)) as im:
                        im.verify()
                return {"fixture": n, "action": action, "ms": ms, "cache": h.get("x-local-image-filter-cache"), "worker_ms": h.get("x-pureline-worker-ms")}

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                img_rows = list(pool.map(check_img, list(items)))
                rep_rows = list(pool.map(check_img, names[:2]))
            report["modal_images"] = img_rows
            report["modal_cache_repeat"] = rep_rows
            assert all(r["cache"] == "hit" for r in rep_rows)

            # F. Video guard: pages get the script, and frames get the same verdicts as images.
            page = subprocess.check_output(
                ["curl", "-fsS", "--noproxy", "", "--max-time", "10", "-x", f"http://127.0.0.1:{proxy}",
                 "-H", "Accept: text/html", "-H", "Sec-Fetch-Dest: document", f"http://127.0.0.1:{origin.server_port}/"])
            assert b"pureline-video-style" in page and b"Pureline Smart Compat" in page

            def check_frame(n, kind="frame", edge=960):
                shot = io.BytesIO()
                with Image.open(io.BytesIO(items[n][0])) as im:
                    im = im.convert("RGB")
                    im.thumbnail((edge, edge))
                    im.save(shot, "JPEG", quality=80)
                answer = subprocess.run(
                    ["curl", "-fsS", "--noproxy", "", "--max-time", "25", "-x", f"http://127.0.0.1:{proxy}",
                     "-H", "Content-Type: image/jpeg", "--data-binary", "@-",
                     f"http://127.0.0.1:{origin.server_port}/.well-known/pureline/{kind}"],
                    input=shot.getvalue(), capture_output=True, timeout=30, check=True)
                return json.loads(answer.stdout)["action"]

            report["video_frames"] = {n: check_frame(n) for n in names}
            assert all(a == items[n][2] for n, a in report["video_frames"].items()), report["video_frames"]
            # Pictures written into a page, at the size Google Images uses for them.
            report["embedded_pictures"] = {n: check_frame(n, "picture", 260) for n in names}
            assert all(a == items[n][2] for n, a in report["embedded_pictures"].items()), report["embedded_pictures"]

            # G. App video goes through the video service: a public Apple test stream, unchanged in size.
            token = (B / "modal-client/relay.token").read_text().strip()
            video_port = env["PURELINE_VIDEO_PORT"] if mode == "staging" else "18240"

            def local_status(port, path):
                answer = subprocess.run(["curl", "-q", "--noproxy", "*", "-fsS", "--max-time", "5", "--retry", "5", "--retry-connrefused", "-H", "@-",
                                         f"http://127.0.0.1:{port}/{path}"], input=f"X-Pureline-Token: {token}\n",
                                        capture_output=True, text=True, check=True, timeout=30)
                return json.loads(answer.stdout)

            relay_port = env["PURELINE_RELAY_PORT"] if mode == "staging" else "18220"
            identity = local_status(int(relay_port), "engine")
            assert identity["app"] == json.loads((R / "runtime-manifest.json").read_text())["gpu_app"]
            report["engine"] = identity["engine"]
            before = local_status(video_port, "health")["counts"]
            base = "https://devstreaming-cdn.apple.com/videos/streaming/examples/bipbop_4x3/gear1/"
            _, _, playlist, _ = fetch_full(proxy, base + "prog_index.m3u8", ca=ca)
            name = next(x for x in playlist.decode().splitlines() if x.endswith(".ts"))
            status, _, clip, ms = fetch_full(proxy, base + name, ca=ca)
            after = local_status(video_port, "health")["counts"]
            report["app_video"] = {"bytes": len(clip), "ms": ms, "segments": after.get("ts_segments", 0) - before.get("ts_segments", 0)}
            assert status == 200 and len(clip) % 188 == 0 and report["app_video"]["segments"] >= 1, report["app_video"]

            health_final, _ = get_health(proxy)
            report["health_final_ready"] = health_final["ready"]
            report["passed"] = True
    except Exception as e:
        report["error"] = f"{type(e).__name__}: {str(e)[:250]}"
    finally:
        if gate is not None:
            gate.kill()
            gate.wait()
        if proc is not None:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            if log_f:
                log_f.close()
            report["staging_terminated"] = proc.poll() is not None
        origin.shutdown()
        origin.server_close()

    return report


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "staging"
    assert pathlib.Path(sys.prefix) == VENV, "run this with the Python of the environment it tests"
    out = {"unit": run_unit_tests(), "integration": run_staging_integration(mode)}
    out["environment"] = sys.prefix
    out["passed"] = all(out["unit"].values()) and out["integration"]["passed"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{mode}-receipt.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2), flush=True)
    sys.exit(0 if out["passed"] else 1)
