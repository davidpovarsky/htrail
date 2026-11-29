"""Isolated public corpus origin; never loaded by the production service.

Paths and expected hashes come from a separately frozen manifest. Original bytes
are supplied to the normal filtering hooks; no decision is supplied by this
origin. A body is read only after the normal request-admission hook completes.
"""
from __future__ import annotations
import base64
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
            'misdeclared-blocked.html': (b'<!doctype html><meta charset="utf-8"><title>Pureline image destination control</title><p>Fixed public misdeclared image</p><img src="/pureline-acceptance-20261128/misdeclared-0.txt">', 'text/html; charset=utf-8'),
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
        if name == 'inline-blocked.html':
            # A fixed public positive control, never a production origin. This
            # exercises image bytes embedded inside a non-image HTTP response.
            row = self.rows['0']
            if row['id'] != 'randomuser-women-03' or row['expected'] != 'block':
                raise ValueError('Inline fixture identity mismatch')
            location = (self.root / row['path']).resolve()
            if not location.is_relative_to(self.root) or location.stat().st_size > 128 * 1024:
                raise ValueError('Inline fixture bound mismatch')
            original = location.read_bytes()
            if hashlib.sha256(original).hexdigest() != row['sha256']:
                raise ValueError('Frozen inline fixture hash mismatch')
            data_uri = b'data:image/jpeg;base64,' + base64.b64encode(original)
            body = (b'<!doctype html><meta charset="utf-8"><title>Pureline inline coverage control</title>'
                    b'<p>Public frozen image coverage fixture</p><img id="inline-blocked" src="'
                    + data_uri + b'">')
            headers['content-type'] = 'text/html; charset=utf-8'
            headers['x-pureline-inline-fixture-sha256'] = row['sha256']
            flow.response = http.Response.make(200, body, headers)
            return
        match = re.fullmatch(r'image-([0-9]{1,3})\.(?:jpg|png|webp|gif|svg)', name)
        row = self.rows['0'] if name == 'misdeclared-0.txt' else self.rows.get(match.group(1)) if match else None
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
        if name == 'misdeclared-0.txt':
            if row['id'] != 'randomuser-women-03' or row['expected'] != 'block':
                raise ValueError('Misdeclared fixture identity mismatch')
            headers['content-type'] = 'text/plain'
            # An origin label must not be mistaken for the filter's verdict.
            headers['x-local-image-filter'] = 'allow'
        headers['x-pureline-fixture-index'] = str(row['index'])
        flow.response = http.Response.make(200, body, headers)

addons = [AcceptanceFixtureOrigin()]
