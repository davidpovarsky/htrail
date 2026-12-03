"""Hash and decode the exact safe replacements for the public soak fixtures.

No inference, original-image output, secret material, or production changes.
"""
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
LAB = Path('/mnt/development/projects/pureline-throughput-lab-20261128')
sys.path.insert(0, str(ROOT / 'tools/filter-quality'))
from runtime_contract import prepare_runtime
prepare_runtime()
from local_image_filter.image.rewrite import create_failure_placeholder
from PIL import Image


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(content, text):
    body, mime = create_failure_placeholder(content, text=text)
    assert mime == 'image/png' and body != content
    with Image.open(io.BytesIO(body)) as image:
        image.load()
        assert image.format == 'PNG' and image.width > 0 and image.height > 0
    return sha(body)


public_path = LAB / 'fixtures-public.json'
public = json.loads(public_path.read_text())
private = json.loads((LAB / 'fixtures-private.json').read_text())
data_root = Path(private['root']).resolve()
fixed = {text: checked(b'', text) for text in [
    'Image temporarily unavailable', 'Image decoding unavailable',
    'Image not inspected', 'Image analysis unavailable',
    'Image unavailable', 'Image analysis failed']}
rows = []
assert len(public['rows']) == len(private['rows']) == 240
for expected, source in zip(public['rows'], private['rows']):
    assert expected['index'] == source['index']
    path = (data_root / source['path']).resolve()
    assert path.is_relative_to(data_root)
    body = path.read_bytes()
    assert sha(body) == source['sha256'] == expected['sha256']
    rows.append({'index': source['index'], 'sha256': checked(body, 'Image unavailable')})
result = {'schema': 1, 'fixture_manifest_sha256': sha(public_path.read_bytes()),
          'scope': 'Decoded fixed PNG replacements and dimension-only failure placeholders; no source image pixels',
          'fixed': fixed, 'rows': rows}
destination = LAB / 'failure-placeholders.json'
destination.write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps({'rows': len(rows), 'fixed': len(fixed),
                  'manifest_sha256': sha(destination.read_bytes())}))
