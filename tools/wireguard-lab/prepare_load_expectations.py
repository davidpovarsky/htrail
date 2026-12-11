"""Versioned V5 delivery oracles; no models, labels, active manifests or keys changed."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess

LAB = Path('/mnt/development/projects/pureline-throughput-lab-20261128')
QUALITY_SHA = '04b7fed24c6409da7cb4e4675b4f904fb1c2e6b9e4be34923b8f1a1ec5712646'
QUALITY_SOURCE = '7d24f151e2080dd9a3d1fa70b7a3c56aac9399f2'
PRIVATE_SHA = 'eed58ca45cf605ef123811a3d8211995a424a08eded7ad703e37134f5ed4cf80'
CONFIG_SHA = '8198c25521d3064a636215cf399a000dd4dd6030b91f463221d8ba609bc6d4eb'
REWRITE_SHA = '0f3ee2d19c3389f5934ac6c422feff5b0afffd591b4c3aeff4f43ebb16b6f64f'
CONTRACT_SHA = '78d496d76a65a2a4c582e9fa0bf61b500e37da413bbb6e1fcdc3d8ad15fb041a'
APPROVED_DELTAS = {
    'downstream/animation_pipeline.py': ('7d0b15d47a1a41bd090d8e2fea69904c0ee30ec8511dc3b30cbf16a0f5114d22', 'owned cancellation checkpoints; no frame/decision/deadline change'),
    'downstream/http_body_bounds.py': ('a24257e8c9b1bcf28383c7bb290560de7bf066cded49ad669dca07883eb945b1', 'admission/body timeout safe response and stream reset cleanup; no classifier verdict change'),
    'downstream/pipeline_worker.py': ('72ad53c24dc6505086339051de67363e5f47e76e09a9de64c43307e7e6261421', 'typed terminal protocol and conservative reusable input-rejection whitelist'),
    'downstream/process_pool.py': ('8aa8aa3705b2d89d61fa38ddbfb5bee136557b27d54f01f36d7a1d4537525c58', 'reviewed 09ae53c single-flight owned-charge release signal and terminal ACK lifetime; unchanged completed-image verdict and bounded cache'),
    'downstream/pureline_addon_candidate.py': ('1aab69b066037d4b13bc41d0c480ecc9cf8d9b9f76a7de2b47a3c58aa844251c', 'reviewed 09ae53c header permit retained until subscriber-owned pool charge releases; unchanged completed-image verdict'),
    'downstream/runtime_factory.py': ('52cabb29403ece9a693d6111677b3722862f7112cf2bdbb283ce2f0070602038', 'owned ORT RunOptions registration; unchanged model/provider/scoring/configuration'),
    'downstream/worker_protocol.py': ('8ce70ff2a0904ca7328b0dba9701419d3aa649ea2b9ad1dbe3e5bb98b354d07c', 'protocol2 generation/request identity and cancellation terminals'),
}
# Seven files differ; nine classifier/format modules plus http_input are exact.
# Count is verified from the frozen receipt, never inferred from this comment.


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_json(path, maximum=1024 * 1024):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > maximum:
        raise ValueError('bounded-regular-manifest-required')
    raw = path.read_bytes()
    if len(raw) > maximum:
        raise ValueError('manifest-size-changed')
    return raw, json.loads(raw)


def construct_public(receipt, public, private):
    if (receipt.get('passed') is not True or receipt.get('actual_models') is not True or
            receipt.get('cache_enabled') is not False or receipt.get('all_240_fixture_hashes_verified') is not True):
        raise ValueError('passed-actual-uncached-quality-receipt-required')
    observed, original, sources = receipt.get('rows', []), public.get('rows', []), private.get('rows', [])
    if any(len(rows) != 240 for rows in (observed, original, sources)):
        raise ValueError('complete-240-membership-required')
    by_id = {row['id']: row for row in observed}
    if len(by_id) != 240 or set(by_id) != {row['id'] for row in original} or len({row['sha256'] for row in original}) != 240:
        raise ValueError('duplicate-or-different-input-membership')
    rows, changed = [], []
    for index, (old, source) in enumerate(zip(original, sources)):
        actual = by_id[old['id']]
        if (type(old.get('index')) is not int or old['index'] != index or
                type(source.get('index')) is not int or source['index'] != index):
            raise ValueError('frozen-index-order-required')
        for field in ('id', 'sha256', 'mime', 'expected'):
            if old[field] != actual[field] or old[field] != source[field]:
                raise ValueError('identity-label-or-source-mismatch')
        action, coverage = actual.get('action'), actual.get('input_coverage', {})
        replacement = actual.get('replacement_sha256')
        if action not in {'allow', 'blur'} or actual.get('model_evidence_complete') is not True:
            raise ValueError('complete-action-evidence-required')
        if action == 'allow' and (coverage.get('allowEvidenceComplete') is not True or replacement is not None):
            raise ValueError('complete-unchanged-allow-required')
        if action == 'blur' and (coverage.get('blockEvidenceSufficient') is not True or
                actual.get('replacement_decodes') is not True or not isinstance(replacement, str) or
                re.fullmatch('[a-f0-9]{64}', replacement) is None or replacement == old['sha256']):
            raise ValueError('positive-block-and-distinct-decoded-replacement-required')
        row = dict(old, action=action, replacement_sha256=replacement)
        if (old['action'], old.get('replacement_sha256')) != (action, replacement):
            changed.append({'index': index, 'id': old['id'], 'old_action': old['action'], 'new_action': action,
                            'replacement_hash_changed': old.get('replacement_sha256') != replacement})
        rows.append(row)
    return rows, changed


def decision_sources(source, receipt):
    result = {}
    for relative, qualified in receipt['source_sha256'].items():
        if Path(relative).is_absolute() or '..' in Path(relative).parts:
            raise ValueError('invalid-quality-source-path')
        current = sha((source / 'tools/filter-quality' / relative).read_bytes())
        approved, meaning = APPROVED_DELTAS.get(relative, (qualified, 'byte-identical qualified V5 source'))
        if current not in {qualified, approved}:
            raise ValueError('unreviewed-decision-or-runtime-source-change')
        result[relative] = {'qualified_sha256': qualified, 'current_sha256': current,
                            'matches_qualified': current == qualified,
                            'scope': 'byte-identical qualified V5 source' if current == qualified else meaning}
    if len(result) != 17:
        raise ValueError('complete-qualified-source-table-required')
    return result


def expectation_contract(directory: Path, source: Path):
    directory = directory.absolute()
    if (directory.parent != LAB / 'expected-manifests' or directory.is_symlink() or
            re.fullmatch('[a-z0-9-]{1,60}', directory.name) is None):
        raise ValueError('versioned-lab-expectations-required')
    if (sha((source / 'tools/filter-quality/runtime-contract.json').read_bytes()) != CONTRACT_SHA or
            sha(Path('/srv/pureline-poc/releases/20261127-wireguard-header-bounded-v6/production.toml').read_bytes()) != CONFIG_SHA):
        raise ValueError('qualified-configuration-and-upstream-required')
    proof_raw, proof = read_json(directory / 'preparation-receipt.json')
    public_raw, public = read_json(directory / 'fixtures-public.json')
    placeholder_raw, placeholder = read_json(directory / 'failure-placeholders.json')
    quality_raw, quality = read_json(Path(proof['receipt_path']))
    private_raw, private = read_json(LAB / 'fixtures-private.json')
    if (sha(quality_raw) != QUALITY_SHA or proof.get('receipt_sha256') != QUALITY_SHA or
            sha(private_raw) != PRIVATE_SHA or proof.get('private_manifest_sha256') != PRIVATE_SHA or
            public.get('actual_quality_receipt_sha256') != QUALITY_SHA or
            public.get('qualified_source') != QUALITY_SOURCE or
            proof.get('fixture_manifest_sha256') != sha(public_raw) or
            proof.get('placeholder_manifest_sha256') != sha(placeholder_raw) or
            placeholder.get('fixture_manifest_sha256') != sha(public_raw) or
            placeholder.get('rewrite_sha256') != REWRITE_SHA or proof.get('passed') is not True):
        raise ValueError('versioned-expectation-provenance-mismatch')
    rows, _ = construct_public(quality, public, private)
    if rows != public['rows'] or decision_sources(source, quality) != proof.get('decision_sources'):
        raise ValueError('qualified-expectations-or-source-binding-mismatch')
    if (len(placeholder.get('rows', [])) != 240 or
            [row.get('index') for row in placeholder['rows']] != list(range(240)) or
            any(re.fullmatch('[a-f0-9]{64}', row.get('sha256', '')) is None for row in placeholder['rows'])):
        raise ValueError('complete-placeholder-index-mapping-required')
    return {'directory': str(directory), 'public_path': str(directory / 'fixtures-public.json'),
            'placeholder_path': str(directory / 'failure-placeholders.json'),
            'public_sha256': sha(public_raw), 'placeholder_sha256': sha(placeholder_raw),
            'preparation_receipt_sha256': sha(proof_raw), 'private_manifest_sha256': PRIVATE_SHA,
            'qualified_receipt_sha256': QUALITY_SHA, 'qualified_source': QUALITY_SOURCE}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    source = args.source_root.resolve()
    if source.as_posix() not in {'/mnt/development/projects/pureline-integration-20261128',
                                '/mnt/development/projects/pureline-acceptance-final-20261128'}:
        raise ValueError('owned-source-required')
    if re.fullmatch('[a-z0-9-]{1,60}', args.label) is None:
        raise ValueError('bounded-version-label-required')
    quality_raw, quality = read_json(args.receipt)
    public_raw, public = read_json(LAB / 'fixtures-public.json')
    private_raw, private = read_json(LAB / 'fixtures-private.json')
    if sha(quality_raw) != QUALITY_SHA or sha(private_raw) != PRIVATE_SHA:
        raise ValueError('frozen-actual-evidence-required')
    if sha((source / 'tools/filter-quality/runtime-contract.json').read_bytes()) != CONTRACT_SHA:
        raise ValueError('pinned-upstream-runtime-contract-required')
    if sha(Path('/srv/pureline-poc/releases/20261127-wireguard-header-bounded-v6/production.toml').read_bytes()) != CONFIG_SHA:
        raise ValueError('qualified-configuration-required')
    rows, changed = construct_public(quality, public, private)
    source_proof = decision_sources(source, quality)
    destination = LAB / 'expected-manifests' / args.label
    if destination.exists():
        raise ValueError('fresh-expectation-generation-required')
    # Import only the pinned raster-rewrite module. No inference/runtime factory,
    # ONNX session or model is imported or invoked by this preparation.
    rewrite = Path('/srv/pureline-poc/source/CrossPlatformImageFilter/src/local_image_filter/image/rewrite.py')
    if sha(rewrite.read_bytes()) != REWRITE_SHA:
        raise ValueError('pinned-placeholder-generator-required')
    spec = importlib.util.spec_from_file_location('pureline_placeholder_preflight', rewrite)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    from PIL import Image, __version__ as pillow_version
    def checked(content, text):
        body, mime = module.create_failure_placeholder(content, text=text)
        if mime != 'image/png' or body == content:
            raise ValueError('safe-placeholder-contract')
        with Image.open(io.BytesIO(body)) as decoded:
            decoded.load()
            if decoded.format != 'PNG' or decoded.width <= 0 or decoded.height <= 0:
                raise ValueError('invalid-safe-placeholder')
        return sha(body)
    fixed = {text: checked(b'', text) for text in ['Image temporarily unavailable', 'Image decoding unavailable',
        'Image not inspected', 'Image analysis unavailable', 'Image unavailable', 'Image analysis failed']}
    data_root = Path(private['root']).resolve()
    placeholders, total = [], 0
    for row in private['rows']:
        path = (data_root / row['path']).resolve()
        if not path.is_relative_to(data_root) or not path.is_file() or path.stat().st_size > 4 * 1024**2:
            raise ValueError('bounded-public-fixture-required')
        body = path.read_bytes(); total += len(body)
        if sha(body) != row['sha256'] or total > 11_300_000:
            raise ValueError('frozen-public-bytes-or-total-bound')
        placeholders.append({'index': row['index'], 'sha256': checked(body, 'Image unavailable')})
    value = {'schema': 1, 'baseline_source': args.label, 'qualified_source': QUALITY_SOURCE,
             'actual_quality_receipt_sha256': QUALITY_SHA, 'prior_public_manifest_sha256': sha(public_raw),
             'scope': 'V5 actual delivery outputs; immutable ground-truth labels retained. Not a new quality denominator.', 'rows': rows}
    destination.mkdir(parents=True, exist_ok=False)
    def save(name, value):
        raw = (json.dumps(value, indent=2, allow_nan=False) + '\n').encode()
        (destination / name).write_bytes(raw)
        return sha(raw)
    public_sha = save('fixtures-public.json', value)
    placeholder_sha = save('failure-placeholders.json', {'schema': 1, 'fixture_manifest_sha256': public_sha,
        'scope': 'Pinned dimension-only opaque PNG replacements, no source image pixels',
        'rewrite_sha256': REWRITE_SHA, 'pillow_version': pillow_version, 'fixed': fixed, 'rows': placeholders})
    proof = {'schema': 1, 'passed': True, 'label': args.label, 'receipt_path': str(args.receipt.resolve()),
        'receipt_sha256': QUALITY_SHA, 'source_commit': subprocess.check_output(['runuser', '-u', 'ubuntu', '--',
            'git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip(),
        'fixture_manifest_sha256': public_sha, 'placeholder_manifest_sha256': placeholder_sha,
        'private_manifest_sha256': PRIVATE_SHA, 'prior_public_manifest_sha256': sha(public_raw),
        'decision_sources': source_proof, 'originals_verified': 240, 'original_bytes_read': total,
        'labels_changed': 0, 'model_sessions': 0, 'model_calls': 0, 'changed_outputs': changed,
        'active_manifests_modified': False, 'generator_sha256': sha(Path(__file__).read_bytes())}
    if sha((LAB / 'fixtures-public.json').read_bytes()) != sha(public_raw) or sha((LAB / 'fixtures-private.json').read_bytes()) != PRIVATE_SHA:
        raise ValueError('active-manifest-changed-during-preparation')
    save('preparation-receipt.json', proof)
    print(json.dumps(expectation_contract(destination, source)))


if __name__ == '__main__':
    main()
