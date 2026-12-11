#!/usr/bin/env python3
"""No-model controls for the exact isolated stream origin route and attestation."""
import ast
import hashlib
import json
from pathlib import Path
import types
import unittest

PATH = Path(__file__).resolve().parent / 'lab_stream_origin.py'
# Load the pure definitions without constructing an addon or opening files in a phase.
tree = ast.parse(PATH.read_text())
tree.body = [node for node in tree.body if not (isinstance(node, ast.ImportFrom) and node.module == 'mitmproxy')
             and not isinstance(node, ast.ClassDef)
             and not (isinstance(node, ast.Assign) and any(isinstance(x, ast.Name) and x.id == 'addons' for x in node.targets))]
module = types.ModuleType('stream_route_controls')
exec(compile(tree, str(PATH), 'exec'), module.__dict__)


class RouteControls(unittest.TestCase):
    def test_exact_seven_routes(self):
        for label in module.LABELS:
            with self.subTest(label=label):
                self.assertEqual(module.route('GET', module.SOURCE_PREFIX + label),
                                 (label, module.DESTINATION_PREFIX + label))

    def test_other_hosts_ports_paths_and_methods_unchanged(self):
        base = module.SOURCE_PREFIX + 'headerless'
        cases = [
            ('POST', base), ('HEAD', base), ('get', base), ('GET', None),
            ('GET', base + '?variant=1'), ('GET', base + '#fragment'), ('GET', base + '/'),
            ('GET', module.SOURCE_PREFIX + 'unknown'),
            ('GET', module.SOURCE_PREFIX + '%68eaderless'),
            ('GET', module.SOURCE_PREFIX + '../headerless'),
            ('GET', base.replace('192.0.2.1', '192.0.2.10')),
            ('GET', base.replace('192.0.2.1', '192.0.2.1:18979')),
            ('GET', base.replace('192.0.2.1', 'user@192.0.2.1')),
            ('GET', base.replace('http:', 'https:')),
            ('GET', 'http://192.0.2.2/.well-known/pureline/health'),
        ]
        for method, url in cases:
            with self.subTest(method=method, url=url):
                self.assertIsNone(module.route(method, url))

    def test_exact_manifest_binding_and_negative_boundaries(self):
        data = PATH.read_bytes()
        phase = '/mnt/development/projects/pureline-acceptance-lab-20261128/phases/mime-stream-30-02'
        source = Path(phase) / 'runtime/lab_stream_origin.py'
        files = {'lab_stream_origin.py': hashlib.sha256(data).hexdigest()}
        identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        manifest = {'schema': 1, 'files': files, 'identity': identity}
        self.assertEqual(module.validate_binding(source, data, manifest, phase, identity), Path(phase))
        changed_manifest = dict(manifest, files=dict(files, **{'other.py': '0' * 64}))
        bad_cases = [
            (Path('/srv/pureline-poc/lab_stream_origin.py'), data, manifest, phase, identity),
            (source, data, manifest, None, identity),
            (source, data, manifest, phase + '-other', identity),
            (source, data, manifest, phase, None),
            (source, data, manifest, phase, '0' * 64),
            (source, data + b'changed', manifest, phase, identity),
            (source, data, dict(manifest, schema=True), phase, identity),
            (source, data, dict(manifest, files=[]), phase, identity),
            (source, data, changed_manifest, phase, identity),
            (source, data, dict(manifest, identity='0' * 64), phase, identity),
        ]
        for case in bad_cases:
            with self.subTest(source=str(case[0]), manifest_environment=case[-1]):
                with self.assertRaises(ValueError):
                    module.validate_binding(*case)


if __name__ == '__main__':
    unittest.main()
