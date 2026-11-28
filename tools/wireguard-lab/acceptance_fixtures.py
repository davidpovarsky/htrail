"""Isolated public corpus origin; never loaded by the production service.

Paths and expected hashes come from a separately frozen manifest. Original bytes
are supplied to the normal filtering hooks; no decision is supplied by this
origin. A body is read only after the normal request-admission hook completes.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from mitmproxy import http

PREFIX = '/pureline-acceptance-20261128/'
MAXIMUM = 4 * 1024 * 1024

class AcceptanceFixtureOrigin:
    def __init__(self):
        manifest = json.loads(Path(os.environ['PURELINE_ACCEPTANCE_FIXTURES']).read_text())
        self.root = Path(manifest['root']).resolve()
        self.rows = {str(row['index']): row for row in manifest['rows']}
        self.controls = {
            'document.html': (b'<!doctype html><title>Pureline acceptance</title><p>Critical document control</p>', 'text/html'),
            'style.css': (b'body { color: #123456; background: #fff; }', 'text/css'),
            'script.js': (b'window.purelineCriticalScriptLoaded = true;', 'application/javascript'),
        }

    def request(self, flow):
        # Respect an earlier fail-closed admission response. This synthetic
        # origin must never overwrite an already completed security decision.
        if flow.response is not None:
            return
        request = flow.request
        if request.pretty_host not in {'pureline.test', '192.0.2.1'}:
            return
        path = urlsplit(request.path).path
        if not path.startswith(PREFIX):
            return
        headers = {'cache-control':'no-store', 'x-pureline-controlled-origin':'public-corpus'}
        if request.method != 'GET':
            flow.response = http.Response.make(405, b'Method not allowed', headers)
            return
        name = path[len(PREFIX):]
        if name in self.controls:
            body, mime = self.controls[name]
            headers['content-type'] = mime
            flow.response = http.Response.make(200, body, headers)
            return
        match = re.fullmatch(r'image-([0-9]{1,3})\.(?:jpg|png|webp|gif|svg)', name)
        row = self.rows.get(match.group(1)) if match else None
        if row is None:
            flow.response = http.Response.make(404, b'Unknown fixture', headers)
            return
        location = (self.root / row['path']).resolve()
        if not location.is_relative_to(self.root) or not location.is_file() or location.stat().st_size > MAXIMUM:
            raise ValueError('Fixture path or size mismatch')
        body = location.read_bytes()
        if hashlib.sha256(body).hexdigest() != row['sha256']:
            raise ValueError('Frozen fixture hash mismatch')
        headers['content-type'] = row['mime']
        headers['x-pureline-fixture-index'] = str(row['index'])
        flow.response = http.Response.make(200, body, headers)

addons = [AcceptanceFixtureOrigin()]
