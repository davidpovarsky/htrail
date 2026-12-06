#!/usr/bin/env python3
"""Focused deterministic tests of the URL policy artifacts and release gate."""
import hashlib
import json
import pathlib
import plistlib
import tempfile
import unittest
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pureline_url_filter_dataset as generator
import verify_pureline_url_filter_release as gate

class URLFilterTests(unittest.TestCase):
    def test_apple_reference_vector(self):
        entries = ["example.com"] + [f"example{i}.com" for i in range(2,10)] + ["example10.com/resource?query=bugs"]
        b = generator.make_bloom(entries, 624656550)
        self.assertEqual((b["bitCount"], b["hashCount"], b["byteCount"]), (144,10,18))
        self.assertEqual(b["data"].hex(), "76b4df1fdadd4d4c61f0c33238c1dd8f4d26")

    def test_invalid_inputs(self):
        for bad in ("", "https://example.com", "*.example.com", "a:pass@example.com", "UPPER.example.com", "example.com/%xx"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                generator.canonical_entries(bad)

    def test_deduplicates_and_orders(self):
        self.assertEqual(generator.canonical_entries("example.org/a\nexample.com/b\nexample.org/a\n"), ["example.com/b","example.org/a"])

    def test_test_policy_cannot_ship(self):
        with tempfile.TemporaryDirectory() as t:
            d=pathlib.Path(t)/"policy"
            generator.emit(["example.com/pureline-test"], d, "com.davidpovarsky.pureline.URLFilterLab.URLFilter", "https://example.com/pir", "https://example.com/issuer", "test", 1)
            with self.assertRaises(AssertionError):
                gate.verify(d,"com.davidpovarsky.pureline.URLFilterLab.URLFilter","https://example.com/pir","https://example.com/issuer")

    def test_production_endpoint_restrictions(self):
        for bad in ("https://pir.pureline.invalid/path", "https://pir.pureline.invalid/", "https://pir.pureline.invalid:8443", "http://pir.pureline.invalid"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                generator.endpoint(bad,production=True)

    def test_production_requires_actual_policy(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError):
                generator.emit([generator.APPLE_VALIDATION_URL],pathlib.Path(t)/"policy","com.davidpovarsky.pureline.URLFilter","https://pir.pureline.invalid","https://issuer.pureline.invalid","production",1)

    def test_production_artifact_consistency_and_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            d=pathlib.Path(t)/"policy"
            # These reserved, non-routable example names test the serialization only.
            provider="com.davidpovarsky.pureline.URLFilter"
            server="https://pir.pureline.invalid"
            issuer="https://issuer.pureline.invalid"
            result=generator.emit(["example.com/pureline-test"],d,provider,server,issuer,"production",1)
            self.assertEqual(gate.verify(d,provider,server,issuer),result["datasetID"])
            config=json.loads((d/"service-usecase.json").read_text())
            self.assertEqual(config["name"], "com.davidpovarsky.pureline.url.filtering")
            self.assertEqual(config["shardCount"], 1)
            self.assertIn(generator.APPLE_VALIDATION_URL,(d/"input.txtpb").read_text())
            self.assertEqual(plistlib.loads((d/"bloom_filter.plist").read_bytes())["itemCount"],2)
            with self.assertRaises(AssertionError):
                gate.verify(d,provider,server,server)
            with self.assertRaises(AssertionError):
                gate.verify(d,provider+".other",server,issuer)
            p=d/"bloom_filter.plist"
            p.write_bytes(p.read_bytes()+b"tamper")
            with self.assertRaises(AssertionError):
                gate.verify(d,provider,server,issuer)

if __name__=="__main__":
    unittest.main(verbosity=2)
