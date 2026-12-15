"""Versioned V6 delivery-byte oracle, preserving its recorded quality failure.

No image/model invocation or relabeling. Existing decoded placeholder evidence is
reused only through exact predecessor hashes and the same private input mapping.
The V5 generator and every earlier manifest remain unchanged.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess

from prepare_load_expectations import (LAB, PRIVATE_SHA, CONFIG_SHA, CONTRACT_SHA,
                                      REWRITE_SHA, sha, read_json)
from final_acceptance_contract import COPY_ROOTS

QUALITY_SHA = '2702ad9f46dc936ae680c5e971d14ff74bf00474cba507a00f8164881fb18762'
QUALITY_RUNTIME = 'a2d0d16f9a82eff72371ee1b21b54423951b72c1dde2d9f86eddd0f1a51a57d8'
QUALITY_SOURCE = 'dc873aa111712a32984b74e23879ce0c0184389be2934d0d94262f732836e981'
QUALITY_PLAN = '4f1ff2f371496f25977e5a984f8c2e275e9f15a59f4aa3269b777823a8d06b05'
QUALITY_RUNTIME_FILE_SHA = '92e48b98923ee711a73625f25f8ac218d5f2ef00545fdc90e2e498425cf86af4'
QUALITY_STAGE = Path('/mnt/development/projects/pureline-geometry-quality-v6-20261129')
QUALITY_REPORT = Path('/srv/pureline-poc/quality-20261128/body-v6-replay-20261129-01/result/holdout240/report.json')
QUALITY_APPROVED_PLAN = QUALITY_REPORT.parents[2] / 'approved-plan.json'
PREDECESSOR = LAB / 'expected-manifests/qualified-v5-ownership-dfaef1b-01'
PREDECESSOR_HASHES = {
    'fixtures-public.json': '5b5c8d828db43eda0e256e06a5d314044d0e5e6269211c715de71d5d7b6406ce',
    'failure-placeholders.json': 'd8c4a52894cc28173feeaf386c35179bbb31770d4b6638453437d505f12cde7e',
    'preparation-receipt.json': '4ca99d3b092855012e0906802d19df8d41a8b2e465f21b54d20771622033e792',
}
V5_RECEIPT_SHA = '04b7fed24c6409da7cb4e4675b4f904fb1c2e6b9e4be34923b8f1a1ec5712646'
ALLOWED_SOURCES = {Path('/mnt/development/projects/pureline-integration-20261128'),
    Path('/mnt/development/projects/pureline-acceptance-final-20261128'),
    Path('/mnt/development/projects/pureline-service-budget-acceptance-20261129')}

# Every classifier/geometry/format file must remain exact to the actual V6
# runtime. These six separately reviewed deltas change scheduling/HTTP lifetime
# only; the three new modules are also pinned, never implicitly whitelisted.
APPROVED_RUNTIME_DELTAS = {
    'downstream/pureline_addon_candidate.py': ('8a79037c19f01a3e6672af87b66b4cabdf940e765f82d47aa298b831153b61c0', 'ea21fb7 immutable service clocks, inspected-output delivery and charge ownership'),
    'downstream/pureline_addon_v2.py': ('5256594f679c1baa9cd8e4e3aebf53c539bec59f20e92fa4371d219ee6b81163', 'root embedded lifetime and explicit image-destination/MIME/error-body gate; ordinary 2xx raster inference and rewriting retained'),
    'downstream/http_input.py': ('c69e602a997093756b1b31b108e0802ea601d62322e84d1db0faf88a730b65f5', 'root bounded request destination/Accept hints add required inspection for misleading origin MIME; no decoder/model/policy changes'),
    'downstream/process_pool.py': ('0a625bac08b087b123cf1feda14f7e9c8f327410d866aa05c5b1f8d2c6aad905', 'ea21fb7 immutable service clocks and owned cancellation, plus ad2fdf1 publish first subscriber before eager dispatch and do not resurrect completed drain; no decision/model/rewrite changes'),
    'downstream/http_body_bounds.py': ('44489ecfc84e0317a462e9d31e64af6479909c6bc240057df92a793cc58eaf4d', 'actual HTTP body deadline/completion boundary; no classifier or rewrite changes'),
    'downstream/fair_admission.py': ('d5ee09c0e474961504c8151ffec47d0a288560e32b565daffa58c9e3b9f336e0', 'absolute bounded header-admission deadline checks'),
}
ADDITIONAL_RUNTIME_FILES = {
    'downstream/service_budget.py': ('ce8be9d48e2455242d19fb7d00599bec5272ebfcbbb3e188c2eca79bc24e058f', 'immutable scalar image-service envelope'),
    'downstream/embedded_http.py': ('6d8060fd21d25180ef0faf8b63c03caf4b9efa8b7453a286199a57f25341db76', 'root reviewed native/synthetic embedded-response routing'),
    'downstream/embedded_images.py': ('e4caf2ea6125eb307f70557ca00165615a2ecf0596dbcff339890f81476372e5', 'root bounded transient embedded-image store and document rewriting'),
}


def pinned_json(path, expected):
    raw, value = read_json(path)
    if sha(raw) != expected:
        raise ValueError('frozen-v6-or-predecessor-evidence-mismatch')
    return value


def valid_sha(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value) is not None


def construct_public(receipt, public, private):
    """Validate delivery evidence without rewriting the quality acceptance flag."""
    if (type(receipt.get('schema')) is not int or receipt['schema'] != 1 or receipt.get('suite') != 'holdout240'
            or receipt.get('runtime_identity') != QUALITY_RUNTIME
            or receipt.get('source_manifest_identity') != QUALITY_SOURCE
            or receipt.get('plan_sha256') != QUALITY_PLAN
            or receipt.get('original_fp32_bank_weights_and_thresholds') is not True
            or 'infrastructure_error' not in receipt or receipt['infrastructure_error'] is not None
            or receipt.get('observation_failures') != [] or type(receipt.get('passed')) is not bool
            or not isinstance(receipt.get('new_regressions'), list)
            or any(not isinstance(value, str) for value in receipt['new_regressions'])
            or receipt.get('model_load_attempts') != {'person': 1, 'mobileclip': 1, 'nudenet': 1, 'yunet': 1}
            or receipt.get('zero_warmups') != {'person': 1, 'mobileclip': 1, 'nudenet': 1}):
        raise ValueError('complete-observed-v6-replay-required')
    observed, previous, sources = receipt.get('rows', []), public.get('rows', []), private.get('rows', [])
    if (any(len(rows) != 240 for rows in (observed, previous, sources))
            or len({row['id'] for row in observed}) != 240
            or len({row['sha256'] for row in observed}) != 240):
        raise ValueError('complete-unique-240-membership-required')
    rows, changed, forwards = [], [], {name: 0 for name in ('person', 'mobileclip', 'nudenet', 'yunet')}
    for index, (actual, old, source) in enumerate(zip(observed, previous, sources)):
        if (type(old.get('index')) is not int or old['index'] != index
                or type(source.get('index')) is not int or source['index'] != index):
            raise ValueError('frozen-index-order-required')
        if any(actual.get(name) != old.get(name) or actual.get(name) != source.get(name)
               for name in ('id', 'expected', 'sha256', 'mime')):
            raise ValueError('identity-label-or-private-source-mismatch')
        if (not valid_sha(actual['sha256']) or actual.get('cache_hit') is not False
                or type(actual.get('frames')) is not int or actual['frames'] != 1):
            raise ValueError('uncached-single-frame-evidence-required')
        calls = actual.get('calls', {})
        if set(calls) != set(forwards) or any(type(value) is not int or value < 0 for value in calls.values()):
            raise ValueError('exact-forward-accounting-required')
        for name in forwards:
            forwards[name] += calls[name]
        action, replacement = actual.get('action'), actual.get('replacement_sha256')
        coverage, decision = actual.get('input_coverage', {}), actual.get('decision', {})
        if (action not in {'allow', 'blur'} or actual.get('model_evidence_complete') is not True
                or decision.get('modelEvidenceComplete') is not True or decision.get('action') != action
                or actual.get('protected_output_valid') is not True):
            raise ValueError('complete-policy-and-protected-output-evidence-required')
        if action == 'allow' and (coverage.get('allowEvidenceComplete') is not True or replacement is not None):
            raise ValueError('complete-unchanged-allow-required')
        if action == 'blur' and (coverage.get('blockEvidenceSufficient') is not True
                or not valid_sha(replacement) or replacement == actual['sha256']):
            raise ValueError('positive-proof-and-distinct-replacement-required')
        rows.append(dict(old, action=action, replacement_sha256=replacement))
        if (action, replacement) != (old['action'], old.get('replacement_sha256')):
            changed.append({'index': index, 'id': actual['id'], 'old_action': old['action'],
                            'new_action': action, 'replacement_hash_changed': replacement != old.get('replacement_sha256')})
    for name, count in receipt['zero_warmups'].items():
        forwards[name] += count
    if (receipt.get('actual_forward_attempts') != forwards
            or any(type(value) is not int for value in receipt['actual_forward_attempts'].values())):
        raise ValueError('observed-forward-totals-do-not-match-all-rows')
    return rows, changed


def decision_sources(source, manifest):
    if manifest.get('identity') != QUALITY_RUNTIME:
        raise ValueError('qualified-v6-runtime-required')
    qualified = {name: value for name, value in manifest['files'].items()
                 if name in COPY_ROOTS or name.startswith('downstream/')}
    current_root, current = source / 'tools/filter-quality', {}
    for name in COPY_ROOTS:
        path = current_root / name
        for entry in path.rglob('*') if path.is_dir() else [path]:
            relative = entry.relative_to(current_root)
            if '__pycache__' in relative.parts or entry.suffix == '.pyc': continue
            if entry.is_symlink() or not entry.exists(): raise ValueError('regular-runtime-source-required')
            if entry.is_file(): current[relative.as_posix()] = sha(entry.read_bytes())
    if set(current) != set(qualified) | set(ADDITIONAL_RUNTIME_FILES):
        raise ValueError('unreviewed-added-or-missing-runtime-source')
    proof = {}
    for name, actual in current.items():
        original = qualified.get(name)
        approved, scope = (APPROVED_RUNTIME_DELTAS.get(name, (original, 'byte-identical actual V6 runtime'))
                           if original is not None else ADDITIONAL_RUNTIME_FILES[name])
        if actual not in {original, approved}:
            raise ValueError('unreviewed-v6-decision-or-transport-source-change')
        proof[name] = {'qualified_sha256': original, 'current_sha256': actual,
                       'matches_qualified': actual == original,
                       'scope': 'byte-identical actual V6 runtime' if actual == original else scope}
    return proof


def quality_scope(receipt):
    return {'quality_acceptance_passed': receipt['passed'],
            'quality_new_regressions': list(receipt['new_regressions']),
            'scope': 'Complete recorded delivery bytes only; this does not pass quality, latency, format or browser gates.'}


def evidence(source):
    previous = {name: pinned_json(PREDECESSOR / name, digest) for name, digest in PREDECESSOR_HASHES.items()}
    old, placeholders, proof = (previous['fixtures-public.json'], previous['failure-placeholders.json'],
                                previous['preparation-receipt.json'])
    if (old.get('actual_quality_receipt_sha256') != V5_RECEIPT_SHA or proof.get('passed') is not True
            or proof.get('private_manifest_sha256') != PRIVATE_SHA
            or proof.get('fixture_manifest_sha256') != PREDECESSOR_HASHES['fixtures-public.json']
            or proof.get('placeholder_manifest_sha256') != PREDECESSOR_HASHES['failure-placeholders.json']
            or placeholders.get('fixture_manifest_sha256') != PREDECESSOR_HASHES['fixtures-public.json']
            or placeholders.get('rewrite_sha256') != REWRITE_SHA):
        raise ValueError('decoded-predecessor-placeholder-proof-required')
    private = pinned_json(LAB / 'fixtures-private.json', PRIVATE_SHA)
    report = pinned_json(QUALITY_REPORT, QUALITY_SHA)
    manifest = pinned_json(QUALITY_STAGE / 'runtime-manifest.json', QUALITY_RUNTIME_FILE_SHA)
    plan = pinned_json(QUALITY_APPROVED_PLAN, QUALITY_PLAN)
    if (plan.get('prepared_for_review_only') is not False or plan.get('runtime_identity') != QUALITY_RUNTIME
            or plan.get('source_manifest_identity') != QUALITY_SOURCE):
        raise ValueError('approved-v6-stage-identity-required')
    if (sha((source / 'tools/filter-quality/runtime-contract.json').read_bytes()) != CONTRACT_SHA
            or sha(Path('/srv/pureline-poc/releases/20261127-wireguard-header-bounded-v6/production.toml').read_bytes()) != CONFIG_SHA):
        raise ValueError('qualified-configuration-and-upstream-required')
    rows, changed = construct_public(report, old, private)
    return report, rows, changed, placeholders, decision_sources(source, manifest)


def expectation_contract(directory: Path, source: Path):
    directory = directory.absolute()
    if (directory.parent != LAB / 'expected-manifests' or directory.is_symlink()
            or re.fullmatch('[a-z0-9-]{1,60}', directory.name) is None):
        raise ValueError('versioned-v6-lab-expectations-required')
    report, rows, changed, old_placeholders, source_proof = evidence(source)
    proof_raw, proof = read_json(directory / 'preparation-receipt.json')
    public_raw, public = read_json(directory / 'fixtures-public.json')
    placeholder_raw, placeholders = read_json(directory / 'failure-placeholders.json')
    expected_placeholders = dict(old_placeholders, fixture_manifest_sha256=sha(public_raw),
        predecessor_placeholder_sha256=PREDECESSOR_HASHES['failure-placeholders.json'])
    scope = quality_scope(report)
    if (proof.get('delivery_oracle_complete') is not True or public.get('delivery_oracle_complete') is not True
            or type(proof.get('schema')) is not int or proof['schema'] != 1
            or type(public.get('schema')) is not int or public['schema'] != 1
            or proof.get('label') != directory.name or public.get('baseline_source') != directory.name
            or public.get('actual_quality_receipt_sha256') != QUALITY_SHA
            or public.get('qualified_source') != QUALITY_SOURCE or public.get('qualified_runtime') != QUALITY_RUNTIME
            or public.get('prior_public_manifest_sha256') != PREDECESSOR_HASHES['fixtures-public.json']
            or any(proof.get(name) != value or public.get(name) != value for name, value in scope.items())
            or proof.get('fixture_manifest_sha256') != sha(public_raw)
            or proof.get('placeholder_manifest_sha256') != sha(placeholder_raw)
            or proof.get('private_manifest_sha256') != PRIVATE_SHA
            or proof.get('predecessor_hashes') != PREDECESSOR_HASHES
            or proof.get('receipt_sha256') != QUALITY_SHA
            or proof.get('receipt_path') != str(QUALITY_REPORT)
            or proof.get('qualified_runtime') != QUALITY_RUNTIME or proof.get('qualified_source') != QUALITY_SOURCE
            or proof.get('qualified_runtime_file_sha256') != QUALITY_RUNTIME_FILE_SHA
            or proof.get('qualified_plan_sha256') != QUALITY_PLAN
            or not isinstance(proof.get('source_commit'), str)
            or re.fullmatch('[a-f0-9]{40}', proof['source_commit']) is None
            or proof.get('generator_sha256') != sha(Path(__file__).read_bytes())
            or any(type(proof.get(name)) is not int or proof[name] != 0 for name in
                   ('labels_changed', 'model_sessions', 'model_calls', 'original_bytes_read'))
            or type(proof.get('predecessor_verified_placeholders_reused')) is not int
            or proof['predecessor_verified_placeholders_reused'] != 240
            or proof.get('active_manifests_modified') is not False
            or proof.get('decision_sources') != source_proof or proof.get('changed_outputs') != changed
            or public.get('rows') != rows or placeholders != expected_placeholders):
        raise ValueError('v6-delivery-oracle-provenance-mismatch')
    return {'directory': str(directory), 'public_path': str(directory / 'fixtures-public.json'),
        'placeholder_path': str(directory / 'failure-placeholders.json'),
        'public_sha256': sha(public_raw), 'placeholder_sha256': sha(placeholder_raw),
        'preparation_receipt_sha256': sha(proof_raw), 'private_manifest_sha256': PRIVATE_SHA,
        'qualified_receipt_sha256': QUALITY_SHA, 'qualified_source': QUALITY_SOURCE,
        'qualified_runtime': QUALITY_RUNTIME, **scope}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    source = args.source_root.resolve()
    if source not in ALLOWED_SOURCES or re.fullmatch('[a-z0-9-]{1,60}', args.label) is None:
        raise ValueError('owned-source-and-bounded-version-label-required')
    destination = LAB / 'expected-manifests' / args.label
    if destination.exists(): raise ValueError('fresh-v6-expectation-generation-required')
    report, rows, changed, old_placeholders, source_proof = evidence(source)
    scope = quality_scope(report)
    public = {'schema': 1, 'baseline_source': args.label, 'qualified_source': QUALITY_SOURCE,
        'qualified_runtime': QUALITY_RUNTIME, 'actual_quality_receipt_sha256': QUALITY_SHA,
        'prior_public_manifest_sha256': PREDECESSOR_HASHES['fixtures-public.json'],
        'delivery_oracle_complete': True, **scope, 'rows': rows}
    destination.mkdir(parents=True, exist_ok=False)
    def save(name, value):
        raw = (json.dumps(value, indent=2, allow_nan=False) + '\n').encode()
        (destination / name).write_bytes(raw)
        return sha(raw)
    public_sha = save('fixtures-public.json', public)
    placeholder_sha = save('failure-placeholders.json', dict(old_placeholders,
        fixture_manifest_sha256=public_sha,
        predecessor_placeholder_sha256=PREDECESSOR_HASHES['failure-placeholders.json']))
    proof = {'schema': 1, 'delivery_oracle_complete': True, 'label': args.label, **scope,
        'prepared_utc': datetime.now(timezone.utc).isoformat(), 'receipt_path': str(QUALITY_REPORT),
        'receipt_sha256': QUALITY_SHA, 'qualified_runtime': QUALITY_RUNTIME, 'qualified_source': QUALITY_SOURCE,
        'qualified_runtime_file_sha256': QUALITY_RUNTIME_FILE_SHA, 'qualified_plan_sha256': QUALITY_PLAN,
        'source_commit': subprocess.check_output(['runuser', '-u', 'ubuntu', '--', 'git', '-C', str(source),
                                                  'rev-parse', 'HEAD'], text=True).strip(),
        'fixture_manifest_sha256': public_sha, 'placeholder_manifest_sha256': placeholder_sha,
        'private_manifest_sha256': PRIVATE_SHA, 'predecessor_hashes': PREDECESSOR_HASHES,
        'decision_sources': source_proof, 'changed_outputs': changed, 'labels_changed': 0,
        'model_sessions': 0, 'model_calls': 0, 'original_bytes_read': 0,
        'predecessor_verified_placeholders_reused': 240, 'active_manifests_modified': False,
        'generator_sha256': sha(Path(__file__).read_bytes())}
    save('preparation-receipt.json', proof)
    print(json.dumps(expectation_contract(destination, source)))


if __name__ == '__main__':
    main()
