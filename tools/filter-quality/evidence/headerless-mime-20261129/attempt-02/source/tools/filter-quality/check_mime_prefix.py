#!/usr/bin/env python3
"""Synthetic signatures, compressed text and bounds; zero model/network calls."""
import gzip
import json
import unittest
import zlib
from downstream.mime_prefix import (PrefixProbe, PrefixFailure, classify_prefix,
    buffered_prefix, supported_accept_encoding, DECODED_PREFIX, ENCODED_PREFIX)
from types import SimpleNamespace


class PrefixControls(unittest.TestCase):
    def classify(self, raw, encoding='', chunks=1):
        p = PrefixProbe(encoding)
        result = None
        for offset in range(0, len(raw), chunks):
            result, used = p.feed(raw[offset:offset+chunks])
            self.assertLessEqual(len(p.raw), ENCODED_PREFIX)
            if result is not None:
                # The retained raw bytes plus untouched tail reproduce the
                # exact original representation, never a transcoded version.
                self.assertEqual(p.take() + raw[offset+used:], raw)
                return result, p
        result, _ = p.feed(b'', final=True)
        return result, p

    def test_all_raster_signatures_across_byte_boundaries(self):
        for raw, mime in [(b'\xff\xd8\xffjunk','image/jpeg'), (b'\x89PNG\r\n\x1a\njunk','image/png'),
                          (b'GIF87ax','image/gif'),(b'GIF89ax','image/gif'),(b'BMxx','image/bmp'),
                          (b'II\x2a\x00x','image/tiff'),(b'MM\x00\x2ax','image/tiff'),
                          (b'\x00\x00\x01\x00x','image/x-icon'),(b'RIFFxxxxWEBPx','image/webp'),
                          (b'\x00\x00\x00\x20ftypavif0000x','image/avif'),
                          (b'\x00\x00\x00\x20ftypheic0000x','image/heif'),(b'\xff\x0ax','image/jxl')]:
            for chunk in [1, 2, 7, 65536]:
                with self.subTest(mime=mime,chunk=chunk):self.assertEqual(self.classify(raw,chunks=chunk)[0],mime)

    def test_svg_prologs_namespaces_and_splits(self):
        for raw in [b'<svg/>', b' \r\n<svg xmlns="http://www.w3.org/2000/svg"/>',
                    b'\xef\xbb\xbf<?xml version="1.0"?><!--comment--><svg/>',
                    b'<!DOCTYPE svg><svg/>', b'<s:svg xmlns:s="http://www.w3.org/2000/svg"/>']:
            for chunk in [1, 5, 65536]:
                self.assertEqual(self.classify(raw,chunks=chunk)[0],'image/svg+xml')

    def test_nonimage_critical_resources_preserved(self):
        for raw in [b'<!DOCTYPE html><html>hello</html>', b'<html><body>x</body></html>', b'body{color:red}',
                    b'/*comment*/window.x=1;',b'{"ok":true}',b': SSE keepalive\n\n',b'RIFFxxxxWAVEx',
                    b'\x00\x00\x00\x20ftypmp420000x',b'%PDF-1.7',b'<?xml version="1.0"?><rss/>']:
            for chunk in [1, 65536]:self.assertEqual(self.classify(raw,chunks=chunk)[0],'nonimage')

    def test_unicode_xml_prefixes_remain_private_across_single_bytes(self):
        for codec,bom in [('utf-16-le',b'\xff\xfe'),('utf-16-be',b'\xfe\xff'),
                          ('utf-32-le',b'\xff\xfe\x00\x00'),('utf-32-be',b'\x00\x00\xfe\xff')]:
            for marker in [bom,b'']:
                for root,expected in [('<svg/>','image/svg+xml'),('<html/>','nonimage')]:
                    self.assertEqual(self.classify(marker+root.encode(codec),chunks=1)[0],expected)

    def test_gzip_deflate_and_nested_prefix_decoding(self):
        image=b'\xff\xd8\xff'+b'x'*100000
        text=b'const x=1;'+b'x'*100000
        for raw,expected in [(image,'image/jpeg'),(text,'nonimage')]:
            examples=[(gzip.compress(raw),'gzip'),(zlib.compress(raw),'deflate'),
                      (zlib.compress(raw)[2:-4],'deflate'),(gzip.compress(zlib.compress(raw)),'deflate,gzip')]
            for encoded,encoding in examples:
                for chunk in [1,13,65536]:
                    result,p=self.classify(encoded,encoding,chunk)
                    self.assertEqual(result,expected);self.assertLessEqual(p.decoded_attempts,12)

    def test_large_prolog_and_truncated_signatures_fail_closed(self):
        for raw in [b' '*513+b'<svg/>',b'<!--'+b'x'*100000+b'--><svg/>',b'\xff\xd8',b'RIFFxx']:
            with self.assertRaises(PrefixFailure):self.classify(raw,chunks=1)

    def test_encoded_bomb_prolog_stays_bounded(self):
        raw=gzip.compress(b' '*10000000+b'<svg/>')
        with self.assertRaises(PrefixFailure):self.classify(raw,'gzip',1)

    def test_unknown_bad_and_excess_encodings_fail_closed(self):
        for encoding in ['zstd','gzip,gzip,gzip','x'*129]:
            with self.assertRaises(PrefixFailure):PrefixProbe(encoding)
        with self.assertRaises(PrefixFailure):self.classify(b'notgzip'*16,'gzip',32)

    def test_empty_and_identity_semantics(self):
        p=PrefixProbe('IDENTITY');self.assertEqual(p.feed(b'',final=True)[0],'nonimage')
        self.assertEqual(p.take(),b'')

    def test_materialized_uses_same_decision(self):
        for encoding, raw in [('',b'\xff\xd8\xffhello'),('gzip',gzip.compress(b'\xff\xd8\xffhello'))]:
            response=SimpleNamespace(headers={'content-encoding':encoding},raw_content=raw)
            self.assertEqual(buffered_prefix(response),'image/jpeg')

    def test_codec_negotiation_does_not_add_unaccepted_brotli(self):
        self.assertEqual(supported_accept_encoding('gzip, deflate, br, zstd'), 'gzip, deflate, br, identity')
        self.assertEqual(supported_accept_encoding('gzip'), 'gzip, identity')
        self.assertEqual(supported_accept_encoding('br;q=0,gzip;q=0.5,identity;q=0'), 'gzip;q=0.5')
        self.assertEqual(supported_accept_encoding('zstd,identity;q=0'), 'identity;q=0')
        self.assertEqual(supported_accept_encoding('*;q=0.5,br;q=0'), 'gzip;q=0.5, x-gzip;q=0.5, deflate;q=0.5, identity;q=0.5')


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(PrefixControls))
    print(json.dumps({'passed':result.wasSuccessful(),'methods':result.testsRun,'failures':len(result.failures),
                      'errors':len(result.errors),'real_model_calls':0,'network_requests':0}))
    raise SystemExit(not result.wasSuccessful())
