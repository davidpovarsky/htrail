#!/usr/bin/env python3
"""Run one explicitly armed, frozen native coverage candidate phase.

No compile, automatic next phase, retry, policy mutation or model variant. The
execution manifest is frozen after the authorized synthetic-only build and
before the coordinator grants real inference. Test resources alone get markers.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile

ROOT = Path('/Users/m1/builds/pureline-wireguard-app-20261127')
STAGE = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-coverage-stage-972c73b-20261129')
DERIVED = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/NativeCoverage972c73b')
PACKAGES = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Full/SourcePackages')
SOURCE = '972c73b3b4013394a46e474b702c4959d863ca78'
ASSETS = '5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db'
CONFIGURATION = '846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f'
FORMATS = '1919d40d4d51912a171b6608fda3e257c883bfc5ca3efe081b7f3e251708c768'
REFERENCES = {
    'qualified-v2-reference.json': '4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11',
    'known-fourth34-reference.json': '86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76',
}
SIMULATOR = '6A58D1EB-9CA4-4714-9151-2FE8B54214D7'
BUNDLE = 'com.davidpovarsky.pureline.ImageFilterRuntimeHost'
RESOURCE = 'NativeCoverageCandidate20261129'
SELECTORS = {
    'coverage-known-315': ('testSingleLiveCoverageCandidateOnKnown315', 315, 1200),
    'coverage-formats': ('testLiveCoverageCandidateFormatsAfterKnownRegression', 14, 300),
}
SETS = {'original240': (240, 118, 122), 'challenge41': (41, 22, 19), 'fourth34': (34, 18, 16)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path, maximum=2 * 1024 * 1024):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > maximum:
        raise RuntimeError('invalid-bounded-json:' + path.name)
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n')


def now():
    return datetime.now(timezone.utc).isoformat()


def require_hash(value):
    if not isinstance(value, str) or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise RuntimeError('invalid-sha256')


def execution_plan(path, expected_hash):
    require_hash(expected_hash)
    data = path.read_bytes()
    if len(data) > 64 * 1024 or digest(data) != expected_hash:
        raise RuntimeError('execution-manifest-identity')
    result = json.loads(data)
    if (result.get('schema') != 1 or result.get('sourceCommit') != SOURCE
            or result.get('assetSourceManifestSHA256') != ASSETS
            or result.get('configurationSHA256') != CONFIGURATION
            or result.get('runnerSHA256') != digest(Path(__file__).read_bytes())
            or result.get('singleCandidate') is not True
            or result.get('knownRowsAreIndependentValidation') is not False):
        raise RuntimeError('execution-manifest-contract')
    for key in ['sourceAttestationSHA256', 'compiledManifestSHA256', 'buildReceiptSHA256']:
        require_hash(result.get(key))
    return result


def verify_frozen_build(plan):
    attestation_file = STAGE / 'full-runtime-source-attestation.json'
    if digest(attestation_file.read_bytes()) != plan['sourceAttestationSHA256']:
        raise RuntimeError('source-attestation-drift')
    proof = read_json(attestation_file)
    if proof.get('passed') is not True or proof.get('sourceCommit') != SOURCE:
        raise RuntimeError('source-attestation-failed')
    if len(proof.get('runtimeFiles', [])) < 152 or len(proof.get('vendorFiles', [])) != 180:
        raise RuntimeError('source-inventory-incomplete')
    for prefix, key in [(ROOT, 'runtimeFiles'), (ROOT / 'Vendor/AI-Image-Classifier', 'vendorFiles')]:
        for row in proof[key]:
            relative = Path(row['path'])
            if relative.is_absolute() or '..' in relative.parts:
                raise RuntimeError('source-inventory-path')
            path = prefix / relative
            if path.is_symlink() or not path.is_file() or digest(path.read_bytes()) != row['sha256']:
                raise RuntimeError('source-file-drift:' + row['path'])
    build_file = STAGE / 'build-coverage-controls-receipt.json'
    if digest(build_file.read_bytes()) != plan['buildReceiptSHA256']:
        raise RuntimeError('build-receipt-drift')
    build = read_json(build_file)
    if (build.get('passed') is not True or build.get('complete') is not True
            or build.get('sourceCommit') != SOURCE or build.get('compiledManifestSHA256') != plan['compiledManifestSHA256']
            or build.get('sourceAttestationSHA256') != plan['sourceAttestationSHA256']
            or build.get('actualRealModelCalls') != 0 or build.get('remainingOwnedHostProcesses')):
        raise RuntimeError('synthetic-build-gate-failed')
    controls_file = STAGE / 'coverage-controls-summary.json'
    if digest(controls_file.read_bytes()) != build.get('controlsSummarySHA256'):
        raise RuntimeError('synthetic-controls-identity')
    controls = read_json(controls_file)
    if (controls.get('totalTestCount') != 70 or controls.get('passedTests') != 70
            or controls.get('failedTests') != 0 or controls.get('skippedTests') != 0):
        raise RuntimeError('synthetic-controls-gate-failed')
    app = DERIVED / 'Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app'
    if digest((app / 'PurelineNativeCompiledAssets.json').read_bytes()) != plan['compiledManifestSHA256']:
        raise RuntimeError('compiled-manifest-drift')
    subprocess.run(['/usr/bin/python3', str(ROOT / 'scripts/pureline_native_assets.py'),
                    'verify-bundle', '--bundle', str(app)], check=True, capture_output=True, timeout=40)
    resource = app / 'PlugIns/HTTrailRuntimeTests.xctest' / RESOURCE
    for name, expected in REFERENCES.items():
        if digest((resource / name).read_bytes()) != expected:
            raise RuntimeError('frozen-reference-drift:' + name)
    return resource


def prior_regression(data, plan):
    proof = json.loads(data)
    if (proof.get('passed') is not True or proof.get('phase') != 'coverage-known-315'
            or proof.get('declaredSourceCommit') != SOURCE
            or proof.get('sourceManifestSHA256') != ASSETS
            or proof.get('compiledManifestSHA256') != plan['compiledManifestSHA256']
            or proof.get('newIndependentAccuracySample') is not False
            or proof.get('all315RowsAreKnownRegressionInputs') is not True):
        raise RuntimeError('prior-known-regression-gate-failed')
    verify_rows(proof, [r for s in proof.get('sets', []) for r in s.get('rows', [])], 'coverage-known-315')
    return proof


def verify_rows(report, rows, phase):
    if report.get('phase') != phase or len(rows) != SELECTORS[phase][1]:
        raise RuntimeError('missing-or-wrong-phase-rows')
    if phase == 'coverage-known-315':
        actual_sets = {s['name']: s for s in report.get('sets', [])}
        if len(report.get('sets', [])) != 3 or set(actual_sets) != set(SETS):
            raise RuntimeError('known-regression-set-mismatch')
        for name, (count, allow, block) in SETS.items():
            selected = [r for r in rows if r.get('set') == name]
            if (len(selected) != count or len({r.get('id') for r in selected}) != count
                    or sum(r.get('expected') == 'allow' for r in selected) != allow
                    or sum(r.get('expected') == 'block' for r in selected) != block):
                raise RuntimeError('known-regression-row-identity:' + name)
            actual_sets[name]['rows'] = selected
        if report.get('passed') is True:
            for row in rows:
                if row.get('actual') == 'error' or row.get('risk') == 'incomplete-evidence':
                    raise RuntimeError('false-pass-runtime-failure')
                if row.get('previouslyCorrectDecisionRegressed') is not False:
                    raise RuntimeError('false-pass-correct-row-regression')
                if row.get('actualSupplementalCalls') != 1 or not 0 <= row.get('actualMobileCalls', -1) <= 12:
                    raise RuntimeError('false-pass-forward-contract')
            for name, (_, allow, block) in SETS.items():
                selected = actual_sets[name]['rows']
                if (sum(r.get('expected') == 'allow' and r.get('validAllow') is True for r in selected) / allow < .90
                        or sum(r.get('expected') == 'block' and r.get('validPositiveBlock') is True for r in selected) / block < .90):
                    raise RuntimeError('false-pass-class-floor')
    else:
        if len({r.get('id') for r in rows}) != 14:
            raise RuntimeError('format-row-identity')
        report['rows'] = rows
        if report.get('passed') is True and not all(r.get('passed') is True for r in rows):
            raise RuntimeError('false-pass-format-failure')


def host_processes():
    return [line.strip() for line in subprocess.check_output(['ps', '-axo', 'pid=,command='], text=True).splitlines()
            if 'ImageFilterRuntimeHost.app/ImageFilterRuntimeHost' in line]


def reap_owned(process):
    if process.poll() is not None:
        return {'exitCode': process.returncode, 'signals': []}
    try:
        group = os.getpgid(process.pid)
    except ProcessLookupError:
        return {'exitCode': process.wait(timeout=2), 'signals': []}
    if group != process.pid:
        raise RuntimeError('owned-process-group-mismatch')
    signals = ['SIGTERM']
    os.killpg(group, signal.SIGTERM)
    try:
        status = process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        signals.append('SIGKILL')
        os.killpg(group, signal.SIGKILL)
        status = process.wait(timeout=5)
    return {'exitCode': status, 'signals': signals}


def cleanup_owned_files(resource, owned, resource_name=RESOURCE):
    if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", resource_name) is None:
        raise RuntimeError("invalid-owned-resource-name")
    roots = [resource]
    query = subprocess.run(['xcrun', 'simctl', 'get_app_container', SIMULATOR, BUNDLE, 'app'], capture_output=True, text=True, timeout=15)
    if query.returncode == 0:
        container = Path(query.stdout.strip())
        expected = Path('/Users/m1/Library/Developer/CoreSimulator/Devices') / SIMULATOR / 'data/Containers/Bundle/Application'
        if not container.is_relative_to(expected) or container.name != 'ImageFilterRuntimeHost.app':
            raise RuntimeError('unknown-installed-test-container')
        roots.append(container / 'PlugIns/HTTrailRuntimeTests.xctest' / resource_name)
    removed = []
    for root in dict.fromkeys(roots):
        for name, expected in owned.items():
            path = root / name
            if path.exists():
                if path.is_symlink() or digest(path.read_bytes()) != expected:
                    raise RuntimeError('foreign-resource-refusing-cleanup:' + name)
                path.unlink()
                removed.append(str(path))
    return removed


def publish_owned_resource(resource, name, data, owned):
    """Publish a complete file without replacing an existing resource."""
    target = resource / name
    descriptor, temporary = tempfile.mkstemp(prefix='pureline-coverage-publish-', suffix='.tmp', dir=resource)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # link fails if another file already exists; an incomplete write can
        # never become an enabled request marker in the app bundle.
        os.link(temporary, target)
        owned[name] = digest(data)
    finally:
        os.unlink(temporary)


def retained_rows(log_path, phase):
    rows, summary = [], None
    if not log_path.exists():
        return rows, summary
    prefix = 'PURELINE_NATIVE_COVERAGE_FORMAT_ROW ' if phase == 'coverage-formats' else 'PURELINE_NATIVE_COVERAGE_ROW '
    for line in log_path.read_text(errors='replace').splitlines():
        if prefix in line:
            rows.append(json.loads(line.split(prefix, 1)[1]))
        if 'PURELINE_NATIVE_COVERAGE_SUMMARY ' in line:
            if summary is not None:
                raise RuntimeError('duplicate-native-summary')
            summary = json.loads(line.split('PURELINE_NATIVE_COVERAGE_SUMMARY ', 1)[1])
    return rows, summary


def run(args):
    plan = execution_plan(args.execution_manifest, args.execution_sha256)
    if not re.fullmatch(r'[a-z0-9-]{1,48}', args.run_label) or not args.approved_slot:
        raise RuntimeError('explicit-run-label-and-cpu-slot-required')
    selector, expected_rows, timeout = SELECTORS[args.phase]
    output = STAGE / (args.phase + '-' + args.run_label)
    output.mkdir(exist_ok=False)
    receipt = {'schema': 1, 'phase': args.phase, 'sourceCommit': SOURCE, 'compiledManifestSHA256': plan['compiledManifestSHA256'],
               'executionManifestSHA256': args.execution_sha256, 'runnerSHA256': digest(Path(__file__).read_bytes()),
               'approvedSlot': args.approved_slot, 'startedUTC': now(), 'passed': False, 'complete': False,
               'sourceMutationAuthorized': False, 'automaticRetry': False}
    save(output / 'receipt.json', receipt)
    process, resource, started_host = None, None, False
    owned = {}
    try:
        resource = verify_frozen_build(plan)
        if host_processes() or list((ROOT / 'iosapp/RuntimeFixtures').glob('*/request.json')):
            raise RuntimeError('fresh-host-and-no-inference-markers-required')
        if list((DERIVED / 'Build/Products').glob('**/request.json')):
            raise RuntimeError('existing-built-inference-marker')
        marker = {'schema': 1, 'enabled': True, 'phase': args.phase, 'sourceCommit': SOURCE,
                  'sourceManifestSHA256': ASSETS, 'compiledManifestSHA256': plan['compiledManifestSHA256']}
        additions = {}
        if args.phase == 'coverage-formats':
            if args.known_regression_report is None:
                raise RuntimeError('formats-require-known-regression-pass')
            data = args.known_regression_report.read_bytes()
            prior_regression(data, plan)
            additions['known-regression-pass.json'] = data
            marker['knownRegressionReportSHA256'] = digest(data)
            marker['formatManifestSHA256'] = FORMATS
        data = (json.dumps(marker, indent=2, sort_keys=True) + '\n').encode()
        additions['request.json'] = data
        save(output / 'approved-marker.json', marker)
        for name, data in additions.items():
            path = resource / name
            if path.exists() or path.is_symlink():
                raise RuntimeError('foreign-existing-test-resource:' + name)
            publish_owned_resource(resource, name, data, owned)
        command = ['xcodebuild', '-project', str(ROOT / 'iosapp/HTTrailiOS.xcodeproj'), '-scheme', 'HTTrailRuntimeTests',
            '-derivedDataPath', str(DERIVED), '-clonedSourcePackagesDirPath', str(PACKAGES),
            '-onlyUsePackageVersionsFromResolvedFile', '-disableAutomaticPackageResolution', '-skipPackageUpdates',
            '-configuration', 'Debug', '-destination', 'platform=iOS Simulator,id=' + SIMULATOR,
            '-jobs', '4', 'ARCHS=arm64', 'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=NO',
            'COMPILER_INDEX_STORE_ENABLE=NO', '-collect-test-diagnostics', 'never', '-parallel-testing-enabled', 'NO',
            '-resultBundlePath', str(output / 'Runtime.xcresult'),
            '-only-testing:HTTrailRuntimeTests/PurelineNativeCoverageCandidateReplayTests/' + selector, 'test-without-building']
        receipt['command'] = command
        save(output / 'receipt.json', receipt)
        with (output / 'runtime.log').open('x') as log:
            process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            started_host = True
            receipt['pid'] = process.pid
            save(output / 'receipt.json', receipt)
            receipt['exitCode'] = process.wait(timeout=timeout)
        rows, summary = retained_rows(output / 'runtime.log', args.phase)
        save(output / 'partial-public-rows.json', rows)
        receipt['observedRows'] = len(rows)
        if summary is None or len(rows) != expected_rows:
            raise RuntimeError('incomplete-native-receipt')
        if (summary.get('declaredSourceCommit') != SOURCE or summary.get('sourceManifestSHA256') != ASSETS
                or summary.get('compiledManifestSHA256') != plan['compiledManifestSHA256']):
            raise RuntimeError('actual-native-report-identity')
        verify_rows(summary, rows, args.phase)
        save(output / 'candidate-results.json', summary)
        receipt['resultSHA256'] = digest((output / 'candidate-results.json').read_bytes())
        test_result = subprocess.run(['xcrun', 'xcresulttool', 'get', 'test-results', 'summary', '--path', str(output / 'Runtime.xcresult')],
                                     capture_output=True, text=True, check=True, timeout=30)
        tests = json.loads(test_result.stdout)
        save(output / 'test-summary.json', tests)
        verify_frozen_build(plan)
        receipt['passed'] = (receipt['exitCode'] == 0 and summary.get('passed') is True
                             and tests.get('totalTestCount') == 1 and tests.get('passedTests') == 1
                             and tests.get('failedTests') == 0 and tests.get('skippedTests') == 0)
    except BaseException as error:
        receipt['errorType'] = type(error).__name__
        receipt['errorMessage'] = str(error)[:300]
    finally:
        # This also handles failure after Popen but before wait/receipt write.
        if process is not None:
            try:
                receipt['ownedProcessCleanup'] = reap_owned(process)
            except BaseException as error:
                receipt['passed'] = False
                receipt['processCleanupError'] = type(error).__name__
        try:
            if started_host and host_processes():
                result = subprocess.run(['xcrun', 'simctl', 'terminate', SIMULATOR, BUNDLE], capture_output=True, text=True, timeout=15)
                receipt['ownedHostTerminateExit'] = result.returncode
                if result.returncode != 0:
                    receipt['passed'] = False
        except BaseException as error:
            receipt['passed'] = False
            receipt['hostCleanupError'] = type(error).__name__
        try:
            partial, _ = retained_rows(output / 'runtime.log', args.phase)
            save(output / 'partial-public-rows.json', partial)
            receipt['observedRows'] = len(partial)
        except BaseException as error:
            receipt['rowPreservationError'] = type(error).__name__
            receipt['passed'] = False
        if resource is not None and owned:
            try:
                receipt['removedOwnedResources'] = cleanup_owned_files(resource, owned)
            except BaseException as error:
                receipt['passed'] = False
                receipt['resourceCleanupError'] = type(error).__name__
        try:
            receipt['remainingOwnedHostProcesses'] = host_processes()
            if receipt['remainingOwnedHostProcesses']:
                receipt['passed'] = False
        except BaseException as error:
            receipt['hostStateError'] = type(error).__name__
            receipt['passed'] = False
        receipt.update({'complete': True, 'finishedUTC': now()})
        save(output / 'receipt.json', receipt)
    print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt['passed'] else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=SELECTORS, required=True)
    parser.add_argument('--execution-manifest', type=Path, required=True)
    parser.add_argument('--execution-sha256', required=True)
    parser.add_argument('--known-regression-report', type=Path)
    parser.add_argument('--approved-slot', required=True)
    parser.add_argument('--run-label', required=True)
    return run(parser.parse_args())


if __name__ == '__main__':
    raise SystemExit(main())
