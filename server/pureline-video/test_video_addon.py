"""Unit checks for page injection, CSP edits and the frame endpoint."""
import asyncio
import json
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from mitmproxy.test import tflow, tutils

sys.path.append(str(Path(__file__).resolve().parent.parent / "pureline-video-apps"))
import video_addon as v
from policy import WholeVideo


def page(headers=None, response=None, **request):
    flow = tflow.tflow(req=tutils.treq(headers=tutils.http.Headers(
        **{"sec_fetch_dest": "document", **(headers or {})}), **request))
    flow.response = tutils.tresp(headers=tutils.http.Headers(
        **{"content_type": "text/html", **(response or {})}))
    return flow


def run(injector, body, size=7):
    out = b"".join(injector(body[i:i + size]) for i in range(0, len(body), size))
    return out + injector(b"")


@pytest.mark.parametrize("size", [1, 7, 10_000])
@pytest.mark.parametrize("start", [
    b"<!doctype html><html lang=he><head>", b"<HTML><HEAD data-x='1'>",
    b"<!doctype html>", b"", b"\xef\xbb\xbf"])
def test_script_is_first_and_page_is_kept(size, start):
    rest = "<title>שלום</title><p>x</p>".encode()
    assert run(v.Injector(""), start + rest, size) == start + v.INJECTED + rest


def test_header_element_is_not_head():
    body = b"<!doctype html><header>a</header>"
    assert run(v.Injector(""), body) == b"<!doctype html>" + v.INJECTED + b"<header>a</header>"


def test_gzip_stream_roundtrip():
    pack = zlib.compressobj(wbits=31)
    body = pack.compress(b"<head></head>" + b"a" * 100_000) + pack.flush()
    out = zlib.decompress(run(v.Injector("gzip"), body, 50), 31)
    assert out == b"<head>" + v.INJECTED + b"</head>" + b"a" * 100_000


def test_empty_packets_inside_a_page_do_not_end_it():
    pack = zlib.compressobj(wbits=31)
    body = pack.compress(b"<head></head>" + bytes(range(256)) * 400) + pack.flush()
    injector = v.Injector("gzip")
    out = b"".join(injector(body[i:i + 50]) + injector(b"") for i in range(0, len(body), 50))
    assert zlib.decompress(out, 31) == b"<head>" + v.INJECTED + b"</head>" + bytes(range(256)) * 400


def test_held_back_packets_send_nothing():
    # On HTTP/1.1 an empty piece ends the page: it came out blank.
    pack = zlib.compressobj(wbits=31)
    body = pack.compress(b"<head></head>" + b"a" * 1000) + pack.flush()
    addon, flow = v.PurelineVideo(), page(response={"content_encoding": "gzip"})
    addon.responseheaders(flow)
    pieces = [flow.response.stream(body[i:i + 1]) for i in range(len(body))] + [flow.response.stream(b"")]
    assert [] in pieces and all(p for piece in pieces for p in piece)
    assert zlib.decompress(b"".join(sum(pieces, [])), 31) == b"<head>" + v.INJECTED + b"</head>" + b"a" * 1000


def test_damaged_page_does_not_raise():
    injector = v.Injector("gzip")
    assert injector(b"\x1f\x8b\x08\0\0\0\0\0\0\x03" + b"\xff" * 50) == b""
    assert injector(b"more") == injector(b"") == b""


def test_csp_adds_only_what_the_guard_needs():
    got = v.allow_guard("default-src 'none'; script-src 'nonce-a' 'strict-dynamic'; "
                        "style-src 'unsafe-inline'; img-src *")
    rules = {p.split()[0]: p.split()[1:] for p in got.split(";")}
    assert rules["script-src"] == ["'nonce-a'", "'strict-dynamic'", v.SCRIPT_HASH]
    assert rules["style-src"] == ["'unsafe-inline'"]     # a hash here would break the site
    assert rules["connect-src"] == ["'self'"]
    assert rules["media-src"] == ["blob:"]
    assert rules["default-src"] == ["'none'"]


def test_csp_without_relevant_rules_is_unchanged():
    assert v.allow_guard("frame-ancestors 'self'") == "frame-ancestors 'self'"


def test_only_documents_are_touched():
    addon = v.PurelineVideo()
    for flow in (page({"sec_fetch_dest": "empty"}), page(response={"content_type": "application/json"}),
                 page(response={"content_disposition": "attachment"})):
        flow.response.stream = True
        addon.responseheaders(flow)
        assert flow.response.stream is True
    flow = page(response={"content_length": "5"})
    addon.responseheaders(flow)
    assert flow.response.stream(b"<head>") == [b"<head>" + v.INJECTED]
    assert "content-length" not in flow.response.headers


def test_media_cors_never_for_requests_with_cookies():
    addon = v.PurelineVideo()
    for cookie, expected in (({}, True), ({"cookie": "a=b"}, False)):
        flow = page({"sec_fetch_dest": "video", "origin": "https://a.test", **cookie},
                    {"content_type": "video/mp4"})
        addon.responseheaders(flow)
        assert ("access-control-allow-origin" in flow.response.headers) is expected


def frame(body=b"\xff\xd8\xff rest", method=b"POST", path=v.FRAME_PATH):
    return tflow.tflow(req=tutils.treq(method=method, path=path.encode(), content=body))


def test_embedded_picture_fails_closed_and_only_answers_are_remembered():
    answers = [RuntimeError("down"), "blur", "allow"]

    async def classify(body):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    addon = v.PurelineVideo(classify)

    def ask(body):
        flow = frame(b"\xff\xd8\xff" + body, path=v.PICTURE_PATH)
        asyncio.run(addon.request(flow))
        return flow.response.status_code, flow.response.json()["action"]

    assert ask(b"1") == (503, "error")     # a failure must not become an answer
    assert ask(b"1") == ask(b"1") == (200, "blur")
    assert ask(b"2") == (200, "allow")
    assert not answers


@pytest.mark.parametrize("switch", [True, False])
def test_embedded_picture_rechecks_changed_engine_or_incomplete_answer(monkeypatch, switch):
    calls = []

    async def inspect(*args, **kwargs):
        calls.append(pool.engine)
        return {"decision": {"action": "allow" if switch and pool.engine == "one" else "blur",
                             "modelEvidenceComplete": switch or len(calls) > 1}}

    pool = SimpleNamespace(engine="one", inspect_frame=inspect)
    images = SimpleNamespace(pool=pool, _ready=lambda: True,
                             admission=SimpleNamespace(waves=SimpleNamespace(current=0)))
    monkeypatch.setattr(v, "ctx", SimpleNamespace(master=SimpleNamespace(
        addons={"purelineverifiedfilter": images})))
    addon = v.PurelineVideo()
    pool.cache_generation = object()
    for i in range(2):
        if i and switch:
            pool.engine = "two"
            pool.cache_generation = object()
        flow = frame(path=v.PICTURE_PATH)
        asyncio.run(addon.request(flow))
        assert flow.response.json()["action"] == ("allow" if switch and not i else "blur")
    assert len(calls) == 2


def test_overlapping_embedded_pictures_share_one_judgement():
    calls = []

    async def classify(body):
        calls.append(body)
        await asyncio.sleep(0)
        return "blur"

    async def run_together():
        addon = v.PurelineVideo(classify)
        flows = [frame(path=v.PICTURE_PATH) for _ in range(20)]
        await asyncio.gather(*(addon.request(flow) for flow in flows))
        assert all(f.response.json()["action"] == "blur" for f in flows)
        assert len(calls) == 1

    asyncio.run(run_together())


def test_embedded_pictures_are_hidden_before_any_script_runs():
    assert v.INJECTED.index(b'img:is([src^="data:"') < v.INJECTED.index(b"<script>")


@pytest.mark.parametrize("action,status", [("allow", 200), ("blur", 200), (None, 503)])
def test_frame_endpoint_fails_closed(action, status):
    async def classify(body):
        if action is None:
            raise RuntimeError("down")
        return action

    flow = frame()
    asyncio.run(v.PurelineVideo(classify).request(flow))
    assert flow.response.status_code == status
    assert flow.response.json()["action"] == (action or "error")


@pytest.mark.parametrize("bad", [
    frame(b"nope"), frame(b"\xff\xd8\xff" + b"a" * 400_000), frame(method=b"GET")])
def test_frame_endpoint_rejects_other_input(bad):
    asyncio.run(v.PurelineVideo().request(bad))
    assert bad.response.status_code == 400


@pytest.mark.parametrize("enabled", [True, False])
def test_whole_video_rule_is_sent_only_when_on(enabled, tmp_path):
    async def classify(body):
        return "blur"

    file = tmp_path / "p.json"
    file.write_text(json.dumps({"whole_video": {"enabled": enabled, "share": .4, "at_least": 5}}))
    flow, addon = frame(), v.PurelineVideo(classify)
    addon.limit = WholeVideo(file)
    asyncio.run(addon.request(flow))
    assert flow.response.json() == {"action": "blur", **({"whole_video": {"share": .4, "at_least": 5}} if enabled else {})}
