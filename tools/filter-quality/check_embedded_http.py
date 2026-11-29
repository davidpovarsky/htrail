#!/usr/bin/env python3
"""Actual mitmproxy response/header objects; zero model or network calls."""
import asyncio
import base64
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
import zlib
from PIL import Image
from mitmproxy import http
from downstream.embedded_http import EmbeddedHTTP, ENTRY_KEY, TRANSFORMED_KEY
from downstream.embedded_images import PREFIX, CONTAINMENT_POLICY
from downstream.fair_admission import BODYLESS_KEY, TERMINAL_KEY

URI = 'data:image/png;base64,' + base64.b64encode(b'public-original-control').decode()


def flow(url='https://example.test/', *, method='GET', peer='10.0.0.2', response=None):
    return SimpleNamespace(id='flow', client_conn=SimpleNamespace(id='client', peername=(peer, 12345)),
        request=http.Request.make(method, url), response=response, metadata={})


class HTTPControls(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.adapter = EmbeddedHTTP()

    async def asyncTearDown(self):
        await self.adapter.close()

    def create_document(self, *, headers=None, body=None):
        return flow(response=http.Response.make(200, body if body is not None else ('<img src="' + URI + '">').encode(),
            headers or {'content-type': 'text/html; charset=utf-8'}))

    def transform(self, item):
        raw = item.response.raw_content
        # A network response head has no materialized body. Synthetic
        # request-created responses have a separate real lifecycle below.
        item.response.raw_content = None
        self.assertTrue(self.adapter.responseheaders(item))
        content = b''.join(item.response.stream(raw)) + b''.join(item.response.stream(b''))
        self.adapter.finish_response(item)
        return content

    def test_request_created_response_is_rewritten_before_direct_send(self):
        item = self.create_document()
        item.response.headers['transfer-encoding'] = 'chunked'
        self.assertTrue(self.adapter.responseheaders(item))
        self.assertIs(item.response.stream, False)
        self.assertNotIn(b'data:image', item.response.content)
        self.assertIn(PREFIX.encode(), item.response.content)
        self.assertEqual(int(item.response.headers['content-length']), len(item.response.raw_content))
        self.assertNotIn('transfer-encoding', item.response.headers)
        self.assertFalse(self.adapter.store.documents)
        self.assertEqual(len(self.adapter.store.entries), 1)
        self.adapter.finish_response(item)
        self.assertEqual(len(self.adapter.store.entries), 1)

    def test_request_created_gzip_uses_wire_representation_exactly_once(self):
        raw = ('<img src="' + URI + '">').encode()
        item = self.create_document(body=raw, headers={'content-type': 'text/html', 'content-encoding': 'gzip'})
        self.assertTrue(self.adapter.responseheaders(item))
        self.assertIs(item.response.stream, False)
        decoded = zlib.decompress(item.response.raw_content, wbits=31)
        self.assertNotIn(b'data:image', decoded)
        self.assertIn(PREFIX.encode(), decoded)
        self.assertEqual(item.response.content, decoded)
        self.assertEqual(int(item.response.headers['content-length']), len(item.response.raw_content))

    def test_empty_materialized_document_finishes_once_without_live_parser(self):
        item = self.create_document(body=b'')
        self.assertTrue(self.adapter.responseheaders(item))
        self.assertEqual(item.response.raw_content, b'')
        self.assertIs(item.response.stream, False)
        self.assertEqual(item.response.headers['content-length'], '0')
        self.assertEqual(self.adapter.store.counts['documents_completed'], 1)
        self.assertFalse(self.adapter.store.documents)

    def test_truncated_materialized_gzip_discards_unfinished_capabilities(self):
        item = self.create_document(headers={'content-type': 'text/html', 'content-encoding': 'gzip'})
        item.response.raw_content = item.response.raw_content[:-8]
        self.assertTrue(self.adapter.responseheaders(item))
        self.assertIs(item.response.stream, False)
        decoded = zlib.decompress(item.response.raw_content, wbits=31)
        self.assertNotIn(b'data:image', decoded)
        self.assertIn(b'temporarily unavailable', decoded)
        self.assertFalse(self.adapter.store.entries)
        self.assertFalse(self.adapter.store.documents)
        self.assertEqual(self.adapter.store.counts['document_failed_closed'], 1)

    def test_all_origin_security_policies_preserved_as_separate_fields(self):
        item = self.create_document()
        policies = ["script-src 'nonce-fixed'; img-src https:", "default-src 'self'"]
        item.response.headers.set_all('content-security-policy', policies)
        item.response.headers['content-security-policy-report-only'] = "default-src 'none'; report-uri /synthetic-report"
        self.transform(item)
        self.assertEqual(item.response.headers.get_all('content-security-policy'), policies + [CONTAINMENT_POLICY])
        self.assertEqual(item.response.headers['content-security-policy-report-only'], "default-src 'none'; report-uri /synthetic-report")

    def test_stale_representation_and_trailer_digests_invalidated(self):
        item = self.create_document()
        for key in ('etag', 'content-md5', 'digest', 'content-digest', 'repr-digest', 'last-modified', 'content-range', 'accept-ranges'):
            item.response.headers[key] = 'synthetic'
        item.response.trailers = http.Headers(digest='synthetic', other='preserved')
        self.transform(item)
        for key in ('content-length', 'etag', 'content-md5', 'digest', 'content-digest', 'repr-digest', 'last-modified', 'content-range', 'accept-ranges'):
            self.assertNotIn(key, item.response.headers)
        self.assertNotIn('digest', item.response.trailers)
        self.assertEqual(item.response.trailers['other'], 'preserved')
        self.assertEqual(item.response.headers['cache-control'], 'no-store')

    def test_virtual_original_requires_normal_image_inspection(self):
        self.transform(self.create_document())
        token = next(iter(self.adapter.store.entries))
        item = flow('https://example.test' + PREFIX + token)
        self.adapter.requestheaders(item)
        self.adapter.request(item)
        self.assertEqual(item.response.content, b'public-original-control')
        self.assertEqual(item.response.headers['content-type'], 'image/png')
        self.assertIn(ENTRY_KEY, item.metadata)
        self.assertNotIn(TERMINAL_KEY, item.metadata)
        self.assertNotIn('x-local-image-filter', item.response.headers)
        self.assertFalse(self.adapter.responseheaders(item))

    def test_only_verified_allow_or_blur_can_skip_reinspection(self):
        self.transform(self.create_document())
        token = next(iter(self.adapter.store.entries))
        item = flow('https://example.test' + PREFIX + token)
        self.adapter.requestheaders(item); self.adapter.request(item)
        item.response.content = b'verified-safe-output'
        item.response.headers['x-local-image-filter'] = 'blur'
        self.adapter.complete_image(item)
        again = flow('https://example.test' + PREFIX + token)
        self.adapter.requestheaders(again); self.adapter.request(again)
        self.assertEqual(again.response.content, b'verified-safe-output')
        self.assertEqual(again.metadata[TERMINAL_KEY], 'embedded-verified-cache')
        self.assertEqual(again.response.headers['x-local-image-filter'], 'blur')

    def assert_placeholder(self, item):
        self.adapter.requestheaders(item)
        self.assertIsNotNone(item.response)
        self.assertEqual(item.metadata[TERMINAL_KEY], 'embedded-image-unavailable')
        self.assertFalse(item.request.stream)
        with Image.open(BytesIO(item.response.content)) as image:
            image.load()
            self.assertGreater(image.width, 0)
            self.assertGreater(image.height, 0)
        self.assertEqual(item.response.headers['x-local-image-filter'], 'replace')

    def test_unknown_capability_never_reaches_origin(self):
        self.assert_placeholder(flow('https://example.test' + PREFIX + 'a' * 48))

    def test_peer_origin_scheme_port_and_query_binding(self):
        self.transform(self.create_document())
        token = next(iter(self.adapter.store.entries))
        for item in [flow('https://example.test' + PREFIX + token, peer='10.0.0.3'),
                     flow('https://other.test' + PREFIX + token),
                     flow('https://example.test.' + PREFIX + token),
                     flow('http://example.test' + PREFIX + token),
                     flow('https://example.test:444' + PREFIX + token),
                     flow('https://example.test' + PREFIX + token + '?extra=1')]:
            self.assert_placeholder(item)

    def test_virtual_post_is_stopped_before_request_body_stream(self):
        item = flow('https://example.test' + PREFIX + 'a' * 48, method='POST')
        item.request.content = b'synthetic-private-upload-control'
        self.assert_placeholder(item)
        self.assertNotIn(item.request.content, item.response.content)

    def test_incoming_allow_header_cannot_authorize_bytes(self):
        item = flow('https://example.test' + PREFIX + 'a' * 48)
        item.request.headers['x-local-image-filter'] = 'allow'
        self.assert_placeholder(item)

    async def test_invalid_capability_cannot_wait_or_consume_a_payload_permit(self):
        from downstream.pureline_addon_candidate import PurelineVerifiedFilter
        addon = PurelineVerifiedFilter()
        addon.embedded = self.adapter
        item = flow('https://example.test' + PREFIX + 'a' * 48)
        item.metadata[BODYLESS_KEY] = True
        await addon.requestheaders(item)
        self.assertEqual(item.metadata[TERMINAL_KEY], 'embedded-image-unavailable')
        self.assertFalse(addon.reserved_images)
        self.assertFalse(addon.request_waiters)

    async def test_uninspected_virtual_image_keeps_normal_bounded_admission(self):
        from downstream.pureline_addon_candidate import PurelineVerifiedFilter
        self.transform(self.create_document())
        token = next(iter(self.adapter.store.entries))
        addon = PurelineVerifiedFilter()
        addon.embedded = self.adapter
        addon.bounds = object()
        addon.pool = SimpleNamespace(closed=False)
        item = flow('https://example.test' + PREFIX + token)
        item.metadata[BODYLESS_KEY] = True
        await addon.requestheaders(item)
        self.assertIn(item.id, addon.reserved_images)
        addon.request(item)
        addon.responseheaders(item)
        self.assertEqual(item.response.content, b'public-original-control')
        self.assertIs(item.response.stream, False)
        self.assertNotIn(TERMINAL_KEY, item.metadata)
        self.assertNotIn('x-local-image-filter', item.response.headers)
        addon._cancel_flow(item.id)
        self.assertFalse(addon.reserved_images)
        self.assertFalse(addon.request_waiters)

    async def test_already_verified_virtual_bytes_need_no_new_payload_permit(self):
        from downstream.pureline_addon_candidate import PurelineVerifiedFilter
        self.transform(self.create_document())
        token = next(iter(self.adapter.store.entries))
        self.adapter.store.complete(token, '10.0.0.2', ('https', 'example.test', 443),
                                    b'verified-blur', 'image/png', 'blur')
        addon = PurelineVerifiedFilter()
        addon.embedded = self.adapter
        item = flow('https://example.test' + PREFIX + token)
        item.metadata[BODYLESS_KEY] = True
        await addon.requestheaders(item)
        self.assertEqual(item.response.content, b'verified-blur')
        self.assertEqual(item.metadata[TERMINAL_KEY], 'embedded-verified-cache')
        self.assertFalse(addon.reserved_images)
        self.assertFalse(addon.request_waiters)

    def test_document_revalidation_is_fresh_and_unrelated_headers_retained(self):
        item = flow()
        item.request.headers.update({'accept': 'text/html', 'if-none-match': 'old', 'if-modified-since': 'old',
                                    'range': 'bytes=0-1', 'if-range': 'old', 'accept-encoding': 'br, gzip',
                                    'authorization': 'synthetic-control', 'cookie': 'synthetic-control'})
        self.adapter.requestheaders(item)
        for key in ('if-none-match', 'if-modified-since', 'range', 'if-range'):
            self.assertNotIn(key, item.request.headers)
        self.assertEqual(item.request.headers['accept-encoding'], 'gzip, identity')
        self.assertEqual(item.request.headers['authorization'], 'synthetic-control')
        self.assertEqual(item.request.headers['cookie'], 'synthetic-control')

    def test_external_css_javascript_and_image_not_rewritten(self):
        for mime in ['text/css', 'application/javascript', 'image/png']:
            raw = b'unchanged-public-resource'
            item = flow(response=http.Response.make(200, raw, {'content-type': mime, 'etag': 'original'}))
            self.assertFalse(self.adapter.responseheaders(item))
            self.assertEqual(item.response.content, raw)
            self.assertEqual(item.response.headers['etag'], 'original')
            self.assertNotIn('content-security-policy', item.response.headers)

    def test_gzip_representation_matches_header_and_decodes(self):
        raw = ('<img src="' + URI + '">').encode()
        # Response.make accepts decoded content and applies content-encoding.
        # Double-compressing the fixture is not representative of a wire body.
        item = self.create_document(body=raw, headers={'content-type': 'text/html', 'content-encoding': 'gzip'})
        self.assertEqual(zlib.decompress(item.response.raw_content, wbits=31), raw)
        out = self.transform(item)
        self.assertEqual(item.response.headers['content-encoding'], 'gzip')
        decoded = zlib.decompress(out, wbits=31)
        self.assertNotIn(b'data:image', decoded)
        self.assertIn(PREFIX.encode(), decoded)

    def test_unsupported_encoding_is_explicit_containment_only(self):
        item = self.create_document(headers={'content-type': 'text/html; charset=utf-16'})
        original = item.response.content
        self.assertTrue(self.adapter.responseheaders(item))
        self.assertEqual(item.response.headers['x-pureline-embedded-images'], 'contained')
        self.assertEqual(item.response.headers['content-security-policy'], CONTAINMENT_POLICY)
        self.assertIs(item.response.stream, True)
        self.assertEqual(item.response.content, original)
        self.assertFalse(self.adapter.store.documents)

    async def test_disconnect_and_expiry_task_have_owned_cleanup(self):
        self.adapter.start()
        task = self.adapter.reaper
        item = self.create_document()
        item.response.raw_content = None
        self.adapter.responseheaders(item)
        b''.join(item.response.stream(b'<script>pending'))
        self.assertEqual(len(self.adapter.store.documents), 1)
        self.adapter.client_disconnected(item.client_conn)
        self.assertFalse(self.adapter.store.documents)
        await self.adapter.close()
        self.assertTrue(task.done())

    async def test_owned_expiry_task_is_awaited_on_shutdown(self):
        self.adapter.start()
        task = self.adapter.reaper
        self.adapter.store.register(URI, 'peer', ('https', 'example.test', 443))
        await self.adapter.close()
        self.assertTrue(task.done())
        self.assertIsNone(self.adapter.reaper)
        self.assertEqual(self.adapter.store.bytes, 0)
        self.assertFalse(self.adapter.store.entries)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(HTTPControls)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    print(json.dumps({'schema': 1, 'passed': result.wasSuccessful(), 'tests': result.testsRun,
        'failures': len(result.failures), 'errors': len(result.errors), 'model_forwards': 0, 'network_requests': 0}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
