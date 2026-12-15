#!/usr/bin/env python3
"""Read-only source identity audit for the single native geometry candidate."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

BASE = 'b6745a09ec76e149be67f9d5a6a0a2156aca25d9'
VENDOR = '5291eedb9b46fa978e36ccec4f5504b017afe809'
CORE = 'iosapp/ImageFilterIntegration/Core/'
ALLOWED = {
    CORE + 'DirectImageSafetyAnalyzer.swift', CORE + 'PurelineInspectionEvidence.swift',
    CORE + 'PurelineNativeInferenceDriver.swift', CORE + 'PurelinePersonCropPreprocessor.swift',
    CORE + 'PurelinePersonRegionPlanner.swift', 'iosapp/project.yml',
}
UNCHANGED = [CORE + name for name in [
    'PurelineFilterConfiguration.swift', 'PurelineNativeAssets.swift',
    'PurelineMobileCLIPService.swift', 'PurelineSupplementalPersonService.swift', 'PurelineYOLOXCore.swift',
]]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def audit(root):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args])
    def original(name):
        return git('show', BASE + ':' + name)
    changed = set(git('diff', '--name-only', BASE, '--').decode().splitlines())
    changed.update(git('ls-files', '--others', '--exclude-standard').decode().splitlines())
    runtime_changes = sorted(name for name in changed if name.startswith('iosapp/')
                             and not name.startswith('iosapp/RuntimeTests/'))
    errors = []
    if set(runtime_changes) != ALLOWED:
        errors.append('unexpected-runtime-delta')
    preserved = []
    for name in UNCHANGED:
        before, after = original(name), (root / name).read_bytes()
        if before != after:
            errors.append('immutable-runtime-changed:' + name)
        preserved.append({'path': name, 'bytes': len(after), 'sha256': sha(after), 'byteIdenticalToBase': before == after})
    vendor = git('ls-tree', BASE, '--', 'Vendor/AI-Image-Classifier').decode().split()[2]
    current_vendor = git('ls-files', '--stage', '--', 'Vendor/AI-Image-Classifier').decode().split()[1]
    if vendor != VENDOR or current_vendor != VENDOR:
        errors.append('vendor-gitlink-changed')
    driver_name = CORE + 'PurelineNativeInferenceDriver.swift'
    def code_without_documentation(data):
        return '\n'.join(line for line in data.decode().splitlines()
                         if not line.lstrip().startswith('//'))
    driver_unchanged = code_without_documentation(original(driver_name)) == code_without_documentation((root / driver_name).read_bytes())
    if not driver_unchanged:
        errors.append('driver-code-changed')
    analyzer_name = CORE + 'DirectImageSafetyAnalyzer.swift'
    old_analyzer, new_analyzer = original(analyzer_name), (root / analyzer_name).read_bytes()
    # Preserve the concrete final policy/evidence evaluation code, not merely a
    # literal configuration identity. The candidate changes region generation.
    delimiter = b'    private func decision('
    if old_analyzer.count(delimiter) != 1 or new_analyzer.count(delimiter) != 1:
        errors.append('policy-function-boundary-not-found')
        policy_unchanged = False
    else:
        old_tail, new_tail = old_analyzer.split(delimiter, 1)[1], new_analyzer.split(delimiter, 1)[1]
        policy_unchanged = old_tail == new_tail
        if not policy_unchanged:
            errors.append('decision-policy-code-changed')
    return {'schema': 1, 'passed': not errors, 'baseCommit': BASE, 'sourceHead': git('rev-parse', 'HEAD').decode().strip(),
            'runtimeChanges': runtime_changes, 'immutableRuntime': preserved, 'vendorGitlink': current_vendor,
            'driverExecutableCodeUnchanged': driver_unchanged, 'decisionPolicyCodeUnchanged': policy_unchanged,
            'configurationNormalizedSHA256': '846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f',
            'assetSourceManifestSHA256': '5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db',
            'bankSHA256': '98d2860be89003c83360874db4c507c02edcdcddc6d78b5b8f7701951e1b8d38',
            'assetBytesVerification': 'Still required in the actual compiled bundle; this audit pins unchanged loader/manifest source only',
            'actualModelCalls': 0, 'errors': errors}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'passed': result['passed'], 'runtimeChanges': len(result['runtimeChanges']),
                      'immutableRuntimeFiles': len(result['immutableRuntime']), 'errors': result['errors']}))
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    main()
