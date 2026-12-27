"""Synthetic responses through the server hooks and the repository's HTTP adapter."""
import base64
from enum import Enum
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace as Info
import unittest
from unittest.mock import AsyncMock, Mock, patch


class Action(Enum):
    ALLOW = "allow"
    BLUR = "blur"
    REPLACE = "replace"
    ERROR = "error"


HERE = Path(__file__).resolve().parent
MODELS = Info(FilterAction=Action, FilterOutcome=Info, FilterDecision=Info)
DISPOSITION = Info(IGNORE="ignore", FAIL_CLOSED_IMAGE="closed")
STUBS = {
    "runtime_contract": Info(prepare_runtime=Mock()),
    "mitmproxy": Info(ctx=Mock(), http=Mock()),
    "local_image_filter.config": Info(load_settings=Mock()),
    "local_image_filter.domain.models": MODELS,
    "local_image_filter.image.rewrite": Info(create_failure_placeholder=lambda *a, **kw: (b"hidden", "image/png")),
    "local_image_filter.proxy.filters": Info(ResponseDisposition=DISPOSITION, ResponseEligibility=Mock()),
    "local_image_filter.runtime.container": Info(RuntimeContainer=Mock(), build_runtime=Mock()),
    "downstream.http_body_bounds": Info(install_http_body_bounds=Mock()),
}
with patch.object(sys, "path", [str(HERE), str(HERE.parent / "pureline-image-speed"),
                               str(HERE.parents[1] / "tools/filter-quality"), *sys.path]), patch.dict(sys.modules, STUBS):
    from downstream.pureline_addon_candidate import PurelineVerifiedFilter


def eligibility(**data):
    mime = data["content_type"]
    return Info(disposition="inspect" if mime.startswith("image/") else "ignore", mime_type=mime)


class Pictures(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # decode_outcome imports the classifier's data types at call time.
        models = patch.dict(sys.modules, {"local_image_filter.domain.models": MODELS})
        models.start()
        self.addCleanup(models.stop)
        self.proxy = PurelineVerifiedFilter()
        self.proxy.bounds = self.proxy.semaphore = object()
        self.proxy.runtime = Info(settings=Info(section=lambda section: {}))
        self.proxy.eligibility = Info(classify=eligibility)
        self.proxy.pool = Info(closed=False, inspect=AsyncMock())
        self.inspect = self.proxy.pool.inspect

    async def send(self, body, headers, *, status=200, request=None):
        response = Info(status_code=status, headers=headers, raw_content=body, content=body)
        flow = Info(id="test", metadata={}, client_conn=Info(id="client"), response=response,
                    request=Info(method="GET", headers=request or {}, path="/", pretty_host="synthetic.invalid"))
        self.proxy.responseheaders(flow)
        await self.proxy.response(flow)
        return response

    async def test_allow_requires_complete_evidence_and_the_promised_svg_raster(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
        png = b"\x89PNG\r\n\x1a\nchecked"
        pipeline = {"svgPresentation": "rasterized_allow", "svgInspectedRasterSHA256": hashlib.sha256(png).hexdigest()}
        for complete, presentation, raster, expected in (
            (True, {}, None, svg), (True, pipeline, png, png),
            (True, pipeline, None, b"hidden"), (True, pipeline, b"other", b"hidden"),
            (False, {}, None, b"hidden"), ("false", {}, None, b"hidden"),
        ):
            with self.subTest(complete=complete, presentation=bool(presentation), raster=raster):
                self.inspect.return_value = {
                    "content_hash": hashlib.sha256(svg).hexdigest(), "cache_hit": True,
                    "decision": {"action": "allow", "reasons": [], "modelEvidenceComplete": complete},
                    "response": {"pipeline": presentation}, "replacement_mime_type": "image/png" if raster else None,
                    "replacement": base64.b64encode(raster).decode() if raster else None,
                }
                response = await self.send(svg, {"content-type": "image/svg+xml"})
                self.assertEqual(response.content, expected)

    async def test_script_gets_svg_when_the_type_is_discovered_in_the_body(self):
        svg = b'<!--icon--><svg xmlns="http://www.w3.org/2000/svg"/>'
        self.inspect.side_effect = TimeoutError
        response = await self.send(svg, {"transfer-encoding": "chunked"},
                                   request={"sec-fetch-dest": "empty", "accept": "image/svg+xml"})
        self.inspect.assert_awaited_once_with(svg, "image/svg+xml", timeout=unittest.mock.ANY)
        self.assertEqual(response.headers["x-local-image-filter"], "replace")
        self.assertEqual(response.headers["content-type"], "image/svg+xml")
        self.assertEqual(response.content, b'<svg xmlns="http://www.w3.org/2000/svg"></svg>')
        self.assertNotIn("content-length", response.headers)

    async def test_sniff_ambiguous_bodies_after_decoding(self):
        import gzip
        self.inspect.side_effect = TimeoutError
        svg = '<svg xmlns="http://www.w3.org/2000/svg"/>'
        for body, mime in (
            (b"\xef\xbb\xbf<!--icon-->" + svg.encode(), "image/svg+xml"),
            (("<?xml version='1.0'?>" + "<!--" + " " * 4096 + "-->" + svg).encode(), "image/svg+xml"),
            (svg.encode("utf-16"), "image/svg+xml"),
            (b"\0\0\0\x18ftypmif1\0\0\0\0miafavif", "image/avif"),
            (b"\0\0\0\x14ftypisom\0\0\0\0avis", "image/avif"),
            (b"\0\0\0\1ftyp" + b"\xff" * 8 + b"avif\0\0\0\0", "image/avif"),
            (b"\xff\x0aexample", "image/jxl"),
            (b"II*\0example", "image/tiff"),
        ):
            with self.subTest(mime=mime, prefix=body[:16]):
                self.inspect.reset_mock()
                response = await self.send(gzip.compress(body), {"content-encoding": "gzip"})
                self.inspect.assert_awaited_once_with(body, mime, timeout=unittest.mock.ANY)
                self.assertEqual(response.content, b"hidden")

    async def test_xml_declaration_cannot_override_the_actual_root(self):
        import xml.etree.ElementTree as ET
        self.inspect.side_effect = TimeoutError
        svg = (b'<?xml version="1.0"?><!DOCTYPE doc [<!-- ]> --><?note ]> ?><!ENTITY note "a>b">]>'
               b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        doc = b'<!DOCTYPE svg SYSTEM "a>b"><doc><svg/></doc>'
        self.assertEqual(ET.fromstring(svg).tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(ET.fromstring(doc).tag, "doc")
        with self.subTest(root="svg"):
            response = await self.send(svg, {})
            self.inspect.assert_awaited_once_with(svg, "image/svg+xml", timeout=unittest.mock.ANY)
            self.assertEqual(response.content, b"hidden")
        with self.subTest(root="doc"):
            self.inspect.reset_mock()
            response = await self.send(doc, {})
            self.inspect.assert_not_awaited()
            self.assertEqual(response.content, doc)

    async def test_nonimage_xml_and_non_brand_bytes_stay_unchanged(self):
        for body in (b'<?xml version="1.0"?><doc><svg/></doc>', b"<svgdescription/>",
                     b"\0\0\0\x10ftypisomavif", b"\0\0\0\x10ftypisom\0\0\0\0avif"):
            with self.subTest(body=body):
                response = await self.send(body, {})
                self.inspect.assert_not_awaited()
                self.assertEqual(response.content, body)
                self.assertNotIn("x-local-image-filter", response.headers)

    async def test_image_destination_and_untyped_statuses_are_checked(self):
        self.inspect.side_effect = TimeoutError
        gif = b"GIF89a" + b"damaged"
        for status, headers in ((200, {"content-type": "text/plain"}), (203, {}), (302, {}), (404, {})):
            with self.subTest(status=status):
                self.inspect.reset_mock()
                response = await self.send(gif, headers, status=status, request={"sec-fetch-dest": "image"})
                self.assertFalse(response.stream)
                self.inspect.assert_awaited_once_with(gif, "image/gif", timeout=unittest.mock.ANY)
                self.assertEqual(response.content, b"hidden")

    async def test_partial_image_destination_cannot_pass_as_text(self):
        response = await self.send(b"fragment", {"content-type": "text/plain", "content-range": "bytes 5-12/15"},
                                   status=206, request={"sec-fetch-dest": "image"})
        self.assertEqual(response.content, b"hidden")
        self.assertNotIn("content-range", response.headers)
        self.inspect.assert_not_awaited()

    async def test_pages_and_real_redirects_still_pass_during_outage(self):
        self.proxy.pool = None
        for status, headers, dest in ((200, {"content-type": "text/html"}, "document"),
                                      (302, {"location": "/next"}, "image"),
                                      (304, {}, "image"), (204, {}, "image")):
            with self.subTest(status=status):
                body = b"<p>text</p>" if status == 200 else b""
                response = await self.send(body, headers, status=status, request={"sec-fetch-dest": dest})
                self.assertEqual((response.content, response.status_code), (body, status))
                self.assertNotIn("x-local-image-filter", response.headers)

    async def test_allowed_picture_keeps_origin_status(self):
        body = b"GIF89a"
        self.inspect.return_value = {
            "content_hash": hashlib.sha256(body).hexdigest(), "cache_hit": False,
            "decision": {"action": "allow", "reasons": [], "modelEvidenceComplete": True},
            "response": {}, "replacement_mime_type": None, "replacement": None,
        }
        for status in (203, 302, 404):
            response = await self.send(body, {}, status=status)
            self.assertEqual((response.status_code, response.content), (status, body))
            self.assertEqual(response.headers["x-local-image-filter"], "allow")

    async def test_chunked_rewrites_keep_one_length_rule_and_preserve_trailers(self):
        import gzip
        self.proxy.runtime.settings.section = lambda section: {"max_body_bytes": 64}
        self.inspect.side_effect = TimeoutError
        for reason, body in (("image-decoded-too-large", gzip.compress(b"A" * 65)),
                             ("image-decode-error", gzip.compress(b"A")[:-1]),
                             ("model-failure", gzip.compress(b"A" * 64)),
                             ("runtime-not-ready", b"")):
            with self.subTest(reason=reason):
                if reason == "runtime-not-ready":
                    self.proxy.pool = None
                response = await self.send(body, {"content-type": "image/png", "transfer-encoding": "chunked",
                                                  "content-encoding": "gzip", "trailer": "Digest, Server-Timing"})
                self.assertEqual(response.headers["x-local-image-filter-reason"], reason)
                self.assertEqual(response.content, b"hidden")
                self.assertEqual(response.headers["trailer"], "Server-Timing")
                self.assertEqual(response.headers["transfer-encoding"], "chunked")
                self.assertNotIn("content-length", response.headers)
        self.inspect.assert_awaited_once()

    async def test_fixed_length_failure_still_declares_replacement_size(self):
        self.inspect.side_effect = TimeoutError
        response = await self.send(b"picture", {"content-type": "image/png", "content-length": "7"})
        self.assertEqual(response.headers["content-length"], str(len(b"hidden")))
