#!/usr/bin/env python3
"""Actual HTTP objects and fake bounded verdicts; no image models or sockets."""
import asyncio
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from PIL import Image
from mitmproxy import http
from local_image_filter.domain.models import FilterAction
from local_image_filter.proxy.filters import ResponseEligibility
from downstream.http_input import image_destination, image_response
from downstream.fair_admission import BODYLESS_KEY, TERMINAL_KEY
from downstream.pureline_addon_v2 import PurelineRemoteFilter
from downstream.pureline_addon_candidate import PurelineVerifiedFilter

JPEG_SIGNATURE_CONTROL = b'\xff\xd8\xff' + b'owned-routing-control-not-a-model-fixture'
stream = BytesIO(); Image.new('RGB', (2, 2), (128, 128, 128)).save(stream, 'PNG')
SAFE = stream.getvalue()


def flow(*, headers=None, mime='text/plain', body=JPEG_SIGNATURE_CONTROL, status=200, method='GET'):
    item = SimpleNamespace(id='image-destination-control', metadata={BODYLESS_KEY: True},
        client_conn=SimpleNamespace(id='controlled-client', peername=('10.0.0.2', 12345)),
        request=http.Request.make(method, 'https://example.test/opaque', headers=headers or {}),
        response=http.Response.make(status, body, {'content-type': mime}), error=None)
    return item


class DestinationControls(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.addon = PurelineVerifiedFilter()
        self.addon.bounds = object()
        self.addon.pool = SimpleNamespace(closed=False)
        self.addon.runtime = SimpleNamespace(settings=SimpleNamespace(section=lambda name: {'max_body_bytes': 4194304, 'fail_action': 'replace'}))
        self.addon.eligibility = ResponseEligibility({'allowed_content_types': ['image/jpeg', 'image/png', 'image/gif', 'image/svg+xml'], 'ignore_hosts': []})
        self.addon.semaphore = asyncio.Semaphore(1)
        self.calls = []
        async def inspect(content, mime, item):
            self.calls.append({'body': content, 'mime': mime})
            return SimpleNamespace(decision=SimpleNamespace(action=FilterAction.BLUR), cache_hit=False,
                replacement_bytes=SAFE, replacement_mime_type='image/png', response={})
        self.addon.inspect = inspect

    async def asyncTearDown(self):
        await self.addon.embedded.close()

    async def dispatch(self, item):
        response, item.response = item.response, None
        await self.addon.requestheaders(item)
        item.response = response
        self.addon.responseheaders(item)
        await self.addon.response(item)
        self.assertFalse(self.addon.reserved_images)
        self.assertFalse(self.addon.request_waiters)

    async def test_misdeclared_raster_is_admitted_and_inspected_before_delivery(self):
        for mime in ['text/plain', 'text/html', 'text/css', 'application/javascript']:
            item = flow(headers={'sec-fetch-dest': 'image'}, mime=mime)
            await self.dispatch(item)
            self.assertEqual(item.response.content, SAFE)
            self.assertEqual(item.response.headers['x-local-image-filter'], 'blur')
            self.assertNotIn('content-security-policy', item.response.headers)
            self.assertIs(item.response.stream, False)
        self.assertEqual(len(self.calls), 4)
        self.assertTrue(all(c['mime'] == 'image/jpeg' for c in self.calls))

    async def test_legacy_image_only_accept_routes_actual_bytes(self):
        item = flow(headers={'accept': 'image/avif,image/webp,image/png,image/*;q=0.8,*/*;q=0.5'})
        await self.dispatch(item)
        self.assertEqual(item.response.content, SAFE)
        self.assertEqual(len(self.calls), 1)

    async def test_unknown_image_destination_is_safe_replacement_without_model(self):
        item = flow(headers={'sec-fetch-dest': 'image'}, mime='text/html', body=b'<p>not an image</p>')
        await self.dispatch(item)
        self.assertEqual(item.response.headers['x-local-image-filter'], 'replace')
        self.assertEqual(item.response.headers['x-local-image-filter-reason'], 'image-destination-format-unavailable')
        with Image.open(BytesIO(item.response.content)) as image: image.verify()
        self.assertFalse(self.calls)

    async def test_error_status_image_cannot_take_inherited_ignore_branch(self):
        for status in [400, 404, 500]:
            item = flow(headers={'sec-fetch-dest': 'image'}, status=status)
            await self.dispatch(item)
            self.assertNotEqual(item.response.content, JPEG_SIGNATURE_CONTROL)
            self.assertEqual(item.response.headers['x-local-image-filter-reason'], 'image-origin-http-error')
        self.assertFalse(self.calls)

    async def test_redirect_location_preserved_and_unchecked_body_removed(self):
        item = flow(headers={'sec-fetch-dest': 'image'}, status=302)
        item.response.headers['location'] = '/final-image'
        await self.dispatch(item)
        self.assertEqual(item.response.status_code, 302)
        self.assertEqual(item.response.headers['location'], '/final-image')
        self.assertEqual(item.response.raw_content, b'')
        self.assertEqual(item.response.headers['content-length'], '0')
        self.assertFalse(self.calls)

    async def test_css_javascript_and_api_bytes_keep_non_image_streaming(self):
        for dest, mime, raw in [('style', 'text/css', b'body{color:red}'), ('script', 'application/javascript', b'window.x=1'), ('empty', 'application/json', b'{"ok":true}')]:
            item = flow(headers={'sec-fetch-dest': dest, 'accept': '*/*'}, mime=mime, body=raw)
            await self.dispatch(item)
            self.assertIs(item.response.stream, True)
            self.assertEqual(item.response.content, raw)
        self.assertFalse(self.calls)

    async def test_navigation_accept_does_not_turn_html_into_image(self):
        item = flow(headers={'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8'}, mime='text/html', body=b'<p>document</p>')
        await self.dispatch(item)
        self.assertEqual(item.response.content, b'<p>document</p>')
        self.assertEqual(item.response.headers['content-security-policy'], 'img-src http: https:')
        self.assertFalse(self.calls)

    async def test_ambiguous_nonimage_api_error_keeps_original_http_semantics(self):
        item = flow(headers={'sec-fetch-dest': 'empty'}, mime='application/octet-stream', body=b'{"error":"synthetic"}', status=404)
        await self.dispatch(item)
        self.assertEqual(item.response.status_code, 404)
        self.assertEqual(item.response.content, b'{"error":"synthetic"}')
        self.assertFalse(self.calls)

    def test_origin_inspection_headers_are_not_accepted_as_proof(self):
        item = flow(mime='text/css', body=b'body{}')
        item.response.headers['x-local-image-filter'] = 'allow'
        item.response.headers['x-local-image-filter-cache'] = 'hit'
        self.addon.responseheaders(item)
        self.assertNotIn('x-local-image-filter', item.response.headers)
        self.assertNotIn('x-local-image-filter-cache', item.response.headers)

    def test_owned_verified_terminal_keeps_its_proof_headers(self):
        item = flow(mime='image/png', body=SAFE)
        item.metadata[TERMINAL_KEY] = 'embedded-verified-cache'
        item.response.headers['x-local-image-filter'] = 'blur'
        self.addon.responseheaders(item)
        self.assertEqual(item.response.headers['x-local-image-filter'], 'blur')

    def test_fetch_destination_is_additional_not_an_exemption(self):
        for dest in ['document', 'style', 'script', 'empty']:
            self.assertTrue(image_response(flow(headers={'sec-fetch-dest': dest}, mime='image/jpeg')))
            self.assertFalse(image_destination(flow(headers={'sec-fetch-dest': dest, 'accept': 'image/*'}).request))

    def test_accept_is_bounded_and_rejects_mixed_malformed_or_zero_preferences(self):
        for accept in ['*/*', 'text/html,image/png', 'image/png;q=0,*/*', 'image/png;q=nan', 'image/png;q=2', 'image/png;q=1;q=0', 'image/png,', 'image/png;' + 'a'*5000, ','.join(['image/png'] * 33)]:
            self.assertFalse(image_destination(flow(headers={'accept': accept}).request), accept[:100])
        self.assertTrue(image_destination(flow(headers={'accept': 'image/png,text/html;q=0,*/*;q=0.1'}).request))

    def test_bodyless_protocol_cases_do_not_become_image_bodies(self):
        for item in [flow(headers={'sec-fetch-dest': 'image'}, method='HEAD'), flow(headers={'sec-fetch-dest': 'image'}, status=204), flow(headers={'sec-fetch-dest': 'image'}, status=304)]:
            self.assertFalse(image_response(item))


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(DestinationControls))
    print(json.dumps({'passed': result.wasSuccessful(), 'tests': result.testsRun, 'failures': len(result.failures),
                      'errors': len(result.errors), 'real_model_calls': 0, 'network_requests': 0}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
