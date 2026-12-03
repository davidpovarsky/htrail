"""Isolated phase-only upstream origin route for seven fixed MIME controls.

This addon never creates a response or supplies a filter decision. Its exact
bytes are part of the lab runtime manifest; production staging does not copy it.
"""
import hashlib
import json
import os
from pathlib import Path
import re

from mitmproxy import exceptions

LABELS = frozenset({'headerless', 'text-plain', 'gzip', 'double-gzip',
                    'deflate-html', 'gzip-css', 'identity-script'})
SOURCE_PREFIX = 'http://192.0.2.1/pureline-mime-stream/'
DESTINATION_PREFIX = 'http://127.0.0.1:18979/pureline-mime-stream/'
PHASE_PATTERN = r'/mnt/development/projects/pureline-acceptance-lab-20261128/phases/mime-stream-30-[0-9]{2}'


def route(method, url):
    if method != 'GET' or not isinstance(url, str) or not url.startswith(SOURCE_PREFIX):
        return None
    label = url[len(SOURCE_PREFIX):]
    return (label, DESTINATION_PREFIX + label) if label in LABELS else None


def validate_binding(source, source_bytes, manifest, phase_environment, manifest_environment):
    source = Path(source)
    phase = source.parent.parent
    if (source.name != 'lab_stream_origin.py' or source.parent.name != 'runtime'
            or re.fullmatch(PHASE_PATTERN, str(phase)) is None
            or phase_environment != str(phase)):
        raise ValueError('isolated-stream-phase-required')
    if (type(manifest.get('schema')) is not int or manifest['schema'] != 1
            or not isinstance(manifest.get('files'), dict)
            or not isinstance(manifest_environment, str)
            or re.fullmatch('[a-f0-9]{64}', manifest_environment) is None):
        raise ValueError('bound-runtime-manifest-required')
    files = manifest['files']
    identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if (manifest.get('identity') != identity or manifest_environment != identity
            or files.get('lab_stream_origin.py') != hashlib.sha256(source_bytes).hexdigest()):
        raise ValueError('stream-route-manifest-mismatch')
    return phase


class LabStreamOrigin:
    def __init__(self):
        source = Path(__file__).resolve()
        try:
            # Fail on any production/non-phase load, before any request hook.
            self.phase = validate_binding(source, source.read_bytes(),
                json.loads((source.parent / 'runtime-manifest.json').read_text()),
                os.environ.get('PURELINE_LAB_STREAM_ORIGIN'),
                os.environ.get('PURELINE_RUNTIME_MANIFEST_ID'))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise exceptions.OptionsError('isolated stream-origin binding failed') from exc
        self.counts = {label: 0 for label in sorted(LABELS)}

    def requestheaders(self, flow):
        mapped = route(flow.request.method, flow.request.url)
        if mapped is None:
            return
        label, destination = mapped
        # Keep the standard HTTP stack, MIME prefix gate and filtering hooks.
        # Only the fixed test origin's destination changes.
        flow.request.url = destination
        self.counts[label] += 1

    def done(self):
        (self.phase / 'diagnostics/lab-stream-origin.json').write_text(
            json.dumps({'schema': 1, 'route_counts': self.counts,
                        'synthetic_responses_created': 0}, indent=2, sort_keys=True) + '\n')


addons = [LabStreamOrigin()]
