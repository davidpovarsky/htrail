#!/usr/bin/env python3
"""Pure security/streaming controls: no proxy, model, network or private data."""
import base64
import hashlib
import json
import re
import unittest
import zlib
from unittest.mock import patch

import embedded_images as e

ORIGIN = ("https", "example.test", 443)
URI = "data:image/png;base64," + base64.b64encode(b"frozen-public-placeholder-control").decode()


def stream(raw, *, policies=(), encoding="", chunks=13, store=None):
    store = store or e.EmbeddedStore()
    processor = e.DocumentStream(store, "document", "connection", "peer", ORIGIN, policies, encoding)
    wire = zlib.compress(raw, wbits=31 if encoding == "gzip" else 15) if encoding else raw
    result = b"".join(b"".join(processor(wire[i:i + chunks])) for i in range(0, len(wire), chunks))
    result += b"".join(processor(b""))
    if encoding:
        result = zlib.decompress(result, wbits=31 if encoding == "gzip" else 15)
    return store, result, processor


class EmbeddedControls(unittest.TestCase):
    def test_all_chunk_boundaries_preserve_every_non_uri_byte(self):
        raw = ("<!DOCTYPE HTML>\r\n<!--x--><IMG SRC='" + URI + "' alt='a &amp; b'><p>אב</p></HTML>").encode()
        for split in range(1, len(raw)):
            store = e.EmbeddedStore()
            p = e.DocumentStream(store, "document", "client", "peer", ORIGIN, [], "")
            out = b"".join(p(raw[:split])) + b"".join(p(raw[split:])) + b"".join(p(b""))
            self.assertEqual(len(store.entries), 1)
            token = next(iter(store.entries))
            url = (e.origin_url(ORIGIN) + e.PREFIX + token).encode()
            self.assertEqual(out.replace(url, URI.encode()), raw)
            self.assertEqual(store.entries[token].body, b"frozen-public-placeholder-control")
            self.assertFalse(store.documents)

    def test_compressed_document_fidelity_and_end(self):
        raw = ("<p>first content</p><img src=\"" + URI + "\">").encode()
        for encoding in ["gzip", "deflate"]:
            store, out, p = stream(raw, encoding=encoding, chunks=3)
            token = next(iter(store.entries))
            self.assertEqual(out.replace((e.origin_url(ORIGIN) + e.PREFIX + token).encode(), URI.encode()), raw)
            self.assertTrue(p.closed)
            self.assertFalse(p.failed)

    def test_initial_html_streams_before_image_arrives(self):
        store = e.EmbeddedStore()
        p = e.DocumentStream(store, "d", "c", "peer", ORIGIN, [], "")
        prefix = b"<!doctype html><p>Initial visible content</p>"
        self.assertEqual(b"".join(p(prefix)), prefix)
        self.assertEqual(len(store.entries), 0)
        self.assertTrue(b"".join(p(("<img src=\"" + URI + "\">").encode())))
        b"".join(p(b""))

    def test_hash_authorized_script_is_byte_identical(self):
        body = ("var image = '" + URI + "';").encode()
        digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
        raw = b"<script>" + body + b"</script>"
        store, out, _ = stream(raw, policies=["script-src 'sha256-" + digest + "'"])
        self.assertEqual(out, raw)
        self.assertFalse(store.entries)

    def test_matching_nonce_can_route_literal_without_other_changes(self):
        raw = ("<script nonce='known'>let i='" + URI + "';</script>").encode()
        store, out, _ = stream(raw, policies=["script-src 'nonce-known'"])
        self.assertEqual(len(store.entries), 1)
        token = next(iter(store.entries))
        self.assertEqual(out.replace((e.origin_url(ORIGIN) + e.PREFIX + token).encode(), URI.encode()), raw)

    def test_intersection_does_not_relax_second_policy(self):
        raw = ("<script nonce='known'>let i='" + URI + "';</script>").encode()
        store, out, _ = stream(raw, policies=["script-src 'nonce-known'", "default-src 'self'"])
        self.assertEqual(out, raw)
        self.assertFalse(store.entries)

    def test_meta_csp_is_preserved_and_applies_to_later_script(self):
        raw = ("<meta http-equiv='Content-Security-Policy' content=\"script-src 'sha256-abcdef'\"><script>let x='" + URI + "';</script>").encode()
        store, out, _ = stream(raw)
        self.assertEqual(out, raw)
        self.assertFalse(store.entries)

    def test_external_sri_and_other_markup_unchanged(self):
        raw = b'<script src="/public.js" integrity="sha384-abc" crossorigin="anonymous"></script><style nonce="q">body {color:red}</style>'
        _, out, _ = stream(raw)
        self.assertEqual(out, raw)

    def test_srcset_descriptors_and_distinct_images(self):
        second = "data:image/png;base64,ZGlmZmVyZW50"
        raw = ("<img srcset='" + URI + " 1x, " + second + " 2x'>").encode()
        store, out, _ = stream(raw)
        self.assertEqual(len(store.entries), 2)
        self.assertIn(b" 1x, ", out)
        self.assertIn(b" 2x'", out)
        self.assertNotIn(b"data:image", out)

    def test_explicit_javascript_padding_escape_decodes_actual_bytes(self):
        escaped = "data:image/png;base64,YQ\\x3d\\x3d"
        store, out, _ = stream(("<script>let i='" + escaped + "';</script>").encode())
        self.assertEqual(next(iter(store.entries.values())).body, b"a")
        self.assertNotIn(b"data:image", out)

    def test_json_escaped_mime_slash_is_decoded_without_changing_script_structure(self):
        escaped = r'data:image\/png;base64,YQ=='
        raw = ('<script type="application/json">{"image":"' + escaped + '"}</script>').encode()
        store, out, _ = stream(raw)
        self.assertEqual(next(iter(store.entries.values())).body, b'a')
        token = next(iter(store.entries))
        self.assertEqual(out.replace((e.origin_url(ORIGIN) + e.PREFIX + token).encode(), escaped.encode()), raw)

    def test_script_comments_and_non_uri_strings_stay_byte_identical(self):
        body = "/* '" + URI + "' */\n// \"" + URI + "\"\nconst text='prefix " + URI + " suffix';const image='" + URI + "';"
        raw = ('<script>' + body + '</script>').encode()
        store, out, _ = stream(raw)
        self.assertEqual(len(store.entries), 1)
        url = (e.origin_url(ORIGIN) + e.PREFIX + next(iter(store.entries))).encode()
        self.assertEqual(out.replace(url, URI.encode()), raw)
        self.assertEqual(out.count(URI.encode()), 3)

    def test_regex_templates_or_late_ambiguity_never_get_partial_script_rewrites(self):
        for suffix in [r'const expression=/"data:image\/png;base64,YQ=="/;',
                       'const ratio=one/two;', 'const template=`' + URI + '`;',
                       "const unclosed='", '/* unclosed', '<!-- legacy\n']:
            raw = ("<script>const first='" + URI + "';" + suffix + '</script>').encode()
            store, out, _ = stream(raw)
            self.assertEqual(out, raw)
            self.assertFalse(store.entries)

    def test_escaped_html_and_quote_suffix_are_not_whole_image_literals(self):
        for body in [r'const html="<img src=\"' + URI + r'\">";',
                     r'const text="' + URI + r'\"suffix";']:
            raw = ('<script>' + body + '</script>').encode()
            store, out, _ = stream(raw)
            self.assertEqual(out, raw)
            self.assertFalse(store.entries)

    def test_css_changes_only_complete_url_arguments(self):
        body = ('/* url(' + URI + ') */ p:before{content:"' + URI + '";} '
                'a{background:URL( "' + URI + '" )} b{background:url(' + URI + ')}')
        raw = ('<style>' + body + '</style>').encode()
        store, out, _ = stream(raw)
        self.assertEqual(len(store.entries), 1)
        url = (e.origin_url(ORIGIN) + e.PREFIX + next(iter(store.entries))).encode()
        self.assertEqual(out.count(url), 2)
        self.assertEqual(out.replace(url, URI.encode()), raw)
        self.assertEqual(out.count(URI.encode()), 2)

    def test_invalid_late_css_keeps_entire_style_unmodified(self):
        raw = ('<style>a{background:url(' + URI + ')} b{background:url("unclosed)}</style>').encode()
        store, out, _ = stream(raw)
        self.assertEqual(out, raw)
        self.assertFalse(store.entries)

    def test_srcset_trailing_comma_is_not_consumed_into_image_payload(self):
        raw = ("<img srcset='" + URI + ", https://example.test/ordinary.png 2x'>").encode()
        store, out, _ = stream(raw)
        token = next(iter(store.entries))
        self.assertEqual(out.replace((e.origin_url(ORIGIN) + e.PREFIX + token).encode(), URI.encode()), raw)

    def test_data_uri_substring_in_ordinary_attribute_is_untouched(self):
        raw = ('<img src="https://example.test/#' + URI + '"><div data-note="' + URI + '"></div>').encode()
        store, out, _ = stream(raw)
        self.assertEqual(out, raw)
        self.assertFalse(store.entries)

    def test_bad_data_encoding_gets_placeholder_not_original(self):
        for value in ["data:image/png;base64,%%%bad", "data:image/png;base64,YQ\\n", "data:image/png;unexpected=yes;base64,YQ=="]:
            store, out, _ = stream(("<img src='" + value + "'>").encode())
            self.assertFalse(store.entries)
            self.assertIn((e.PREFIX + "unavailable").encode(), out)
            self.assertNotIn(b"data:image", out)

    def test_query_path_origin_and_peer_are_distinct_authority(self):
        store = e.EmbeddedStore()
        url = store.register(URI, "peer-a", ORIGIN)
        token = url.rsplit("/", 1)[1]
        self.assertIsNotNone(store.resolve(token, "peer-a", ORIGIN))
        self.assertIsNone(store.resolve(token, "peer-b", ORIGIN))
        self.assertIsNone(store.resolve(token, "peer-a", ("http", "example.test", 80)))
        self.assertIsNone(store.resolve(token, "peer-a", ("https", "elsewhere.test", 443)))
        self.assertIsNone(store.resolve(token, "peer-a", ("https", "example.test", 444)))
        self.assertIsNone(store.resolve("a" * 48, "peer-a", ORIGIN))

    def test_exact_duplicate_shares_one_bounded_entry(self):
        store = e.EmbeddedStore()
        one = store.register(URI, "peer", ORIGIN)
        two = store.register(URI, "peer", ORIGIN)
        self.assertEqual(one, two)
        self.assertEqual(len(store.entries), 1)
        self.assertEqual(store.bytes, len(b"frozen-public-placeholder-control"))

    def test_complete_only_retains_qualified_terminal_bytes(self):
        store = e.EmbeddedStore()
        token = store.register(URI, "peer", ORIGIN).rsplit("/", 1)[1]
        store.complete(token, "peer", ORIGIN, b"failure-placeholder", "image/png", "replace")
        self.assertFalse(store.entries[token].filtered)
        store.complete(token, "peer", ORIGIN, b"verified-safe-output", "image/png", "blur")
        self.assertTrue(store.entries[token].filtered)
        self.assertEqual(store.entries[token].body, b"verified-safe-output")
        self.assertEqual(store.register(URI, "peer", ORIGIN).rsplit("/", 1)[1], token)
        self.assertEqual(store.bytes, len(b"verified-safe-output"))

    def test_expiry_releases_bytes_and_capability(self):
        now = [1.0]
        store = e.EmbeddedStore(clock=lambda: now[0])
        token = store.register(URI, "peer", ORIGIN).rsplit("/", 1)[1]
        now[0] += e.TOKEN_TTL + 1
        store.expire()
        self.assertFalse(store.entries)
        self.assertFalse(store.identities)
        self.assertFalse(store.owner_bytes)
        self.assertFalse(store.owner_entries)
        self.assertEqual(store.bytes, 0)
        self.assertIsNone(store.resolve(token, "peer", ORIGIN))

    def test_owner_capacity_does_not_consume_every_peer_slot(self):
        with patch.object(e, "MAXIMUM_OWNER_ENTRIES", 1):
            store = e.EmbeddedStore()
            store.register(URI, "one", ORIGIN)
            self.assertTrue(store.register("data:image/png;base64,YQ==", "one", ORIGIN).endswith("unavailable"))
            self.assertFalse(store.register("data:image/png;base64,YQ==", "two", ORIGIN).endswith("unavailable"))
            self.assertEqual(len(store.entries), 2)

    def test_decoded_image_cap_is_real(self):
        value = "data:image/png;base64," + base64.b64encode(b"x" * (e.MAXIMUM_IMAGE + 1)).decode()
        store = e.EmbeddedStore()
        self.assertTrue(store.register(value, "peer", ORIGIN).endswith("unavailable"))
        self.assertEqual(store.bytes, 0)

    def test_large_raw_text_keeps_page_bytes_but_releases_parser_buffer(self):
        for prefix in [b'<img src="data:image/png;base64,', b"<script>var x='data:image/png;base64,"]:
            store = e.EmbeddedStore()
            p = e.DocumentStream(store, "d", "c", "peer", ORIGIN, [], "")
            result = b"".join(p(prefix))
            raw = prefix
            for _ in range(e.MAXIMUM_BUFFER // e.CHUNK + 2):
                result += b"".join(p(b"a" * e.CHUNK))
                raw += b"a" * e.CHUNK
                self.assertLessEqual(len(p.parser.pending), e.MAXIMUM_BUFFER)
            result += b"".join(p(b""))
            self.assertTrue(p.containment_only)
            self.assertFalse(p.failed)
            self.assertEqual(store.bytes, 0)
            self.assertFalse(store.documents)
            self.assertEqual(result, raw)

    def test_large_valid_script_does_not_remove_later_critical_html(self):
        raw = (b'<p>first</p><script>var longText="' + b'a' * (e.MAXIMUM_BUFFER + 10)
               + b'";</script><p>last</p>')
        store, out, p = stream(raw, encoding='gzip', chunks=32768)
        self.assertTrue(p.containment_only)
        self.assertFalse(p.failed)
        self.assertEqual(out, raw)
        self.assertEqual(store.counts['document_containment_buffer_budget'], 1)

    def test_compression_bomb_stops_at_document_bound(self):
        raw = b"x" * (e.MAXIMUM_DOCUMENT + 1)
        store = e.EmbeddedStore()
        p = e.DocumentStream(store, "d", "c", "peer", ORIGIN, [], "gzip")
        wire = zlib.compress(raw, wbits=31)
        out = b"".join(p(wire)) + b"".join(p(b""))
        decoded = zlib.decompress(out, wbits=31)
        self.assertTrue(p.failed)
        self.assertLess(len(decoded), e.MAXIMUM_DOCUMENT + 200)
        self.assertFalse(store.documents)

    def test_incomplete_gzip_is_not_claimed_complete(self):
        wire = zlib.compress(b"<p>public</p>", wbits=31)[:-5]
        store = e.EmbeddedStore()
        p = e.DocumentStream(store, "d", "c", "peer", ORIGIN, [], "gzip")
        out = b"".join(p(wire)) + b"".join(p(b""))
        self.assertTrue(p.failed)
        self.assertIn(b"temporarily unavailable", zlib.decompress(out, wbits=31))

    def test_disconnect_and_shutdown_release_owned_parser_state(self):
        store = e.EmbeddedStore()
        a = e.DocumentStream(store, "one", "client-one", "peer", ORIGIN, [], "")
        b = e.DocumentStream(store, "two", "client-two", "peer", ORIGIN, [], "")
        b"".join(a(b'<img src="'))
        b"".join(b(b'<script>pending'))
        store.register(URI, "peer", ORIGIN)
        store.close_client("client-one")
        self.assertTrue(a.closed)
        self.assertFalse(b.closed)
        store.close()
        self.assertTrue(b.closed)
        self.assertFalse(store.documents)
        self.assertEqual(store.bytes, 0)

    def test_cancelled_document_discards_unshared_pending_image_bytes(self):
        store = e.EmbeddedStore()
        p = e.DocumentStream(store, 'cancelled', 'client', 'peer', ORIGIN, [], '')
        b''.join(p(('<img src="' + URI + '">').encode()))
        self.assertEqual(len(store.entries), 1)
        store.close_client('client')
        self.assertFalse(store.entries)
        self.assertEqual(store.bytes, 0)

    def test_cancellation_cannot_remove_another_document_shared_source(self):
        store = e.EmbeddedStore()
        a = e.DocumentStream(store, 'one', 'client-a', 'peer', ORIGIN, [], '')
        b = e.DocumentStream(store, 'two', 'client-b', 'peer', ORIGIN, [], '')
        raw = ('<img src="' + URI + '">').encode()
        b''.join(a(raw)); b''.join(b(raw))
        self.assertEqual(len(store.entries), 1)
        store.close_client('client-a')
        self.assertEqual(len(store.entries), 1)
        b''.join(b(b''))
        self.assertEqual(len(store.entries), 1)
        store.close()


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(EmbeddedControls)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    print(json.dumps({"schema": 1, "passed": result.wasSuccessful(), "tests": result.testsRun,
                      "failures": len(result.failures), "errors": len(result.errors), "model_forwards": 0, "network_requests": 0}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
