#!/usr/bin/env python3
"""One explicitly granted, identity-bound diagnostic; never a quality replay.

The fixed six public fixtures already failed the independent gate. This runner
does not retry, rebuild, alter models, select variants, or change expected labels.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess

ROOT = Path('/Users/m1/builds/pureline-wireguard-app-20261127')
STAGE = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-diagnostic-stage-58c97e-20261129')
DERIVED = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/NativeObserver58c97e')
PACKAGES = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Full/SourcePackages')
SOURCE = '06467372b3afe943d46c1a92754d0e4a8f27f0dc'
BEHAVIOR = '57bcbb8b834ff414bd619896bdc580a5164f9621'
SOURCE_ASSETS = '5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db'
FAILURE = '86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76'
CORPUS = '927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c'
IDS = ['fourth-01', 'fourth-29', 'fourth-30', 'fourth-32', 'fourth-33', 'fourth-40']
SIM = '6A58D1EB-9CA4-4714-9151-2FE8B54214D7'
BUNDLE = 'com.davidpovarsky.pureline.ImageFilterRuntimeHost'
RESOURCE = 'NativeProductDiagnostic20261129'
SELECTOR = 'HTTrailRuntimeTests/PurelineNativeSixDiagnosticTests/testObserveFixedSixWithoutChangingProductDecisions'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    return digest(path.read_bytes())


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n')


def strict_json(path, expected):
    if path.is_symlink():
        raise RuntimeError('symlink-evidence-refused')
    data = path.read_bytes()
    if digest(data) != expected:
        raise RuntimeError('evidence-identity:' + path.name)
    return json.loads(data)


def hosts():
    return [line.strip() for line in subprocess.check_output(['ps', '-axo', 'pid=,command='], text=True).splitlines()
            if 'ImageFilterRuntimeHost.app/ImageFilterRuntimeHost' in line]


def reap(process):
    status = process.poll()
    if status is not None:
        return {'exitCode': status, 'signals': []}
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


def validate_plan(plan):
    required = {'schema': 1, 'phase': 'native-six-observer', 'sourceCommit': SOURCE,
                'productBehaviorBase': BEHAVIOR, 'sourceManifestSHA256': SOURCE_ASSETS,
                'retainedFailureReportSHA256': FAILURE, 'corpusSHA256': CORPUS,
                'fixtureIDs': IDS, 'selector': SELECTOR, 'modelPolicyOrLabelChange': False,
                'newIndependentAccuracySample': False, 'timeoutSeconds': 600,
                'maximumFixtureForwards': 6, 'expectedSupplementalForwards': 1,
                'maximumMobileForwards': 72, 'maximumMobileWarmups': 1,
                'maximumNudeForwardsIncludingWarmup': 79, 'automaticRetry': False,
                'buildForTestingDuringRun': False, 'sevenRecorderControlsRequired': True}
    if any(plan.get(key) != value for key, value in required.items()):
        raise RuntimeError('fixed-diagnostic-plan-contract')
    for key in ['sourceAttestationSHA256', 'compiledManifestSHA256', 'buildReceiptSHA256',
                'recorderControlsSummarySHA256', 'historicalBinaryBackupSHA256', 'runnerSHA256']:
        value = plan.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
            raise RuntimeError('plan-hash:' + key)


def verify(plan):
    validate_plan(plan)
    if sha(Path(__file__)) != plan['runnerSHA256']:
        raise RuntimeError('runner-identity')
    proof = strict_json(STAGE / 'full-runtime-source-attestation-json-guard-v2.json', plan['sourceAttestationSHA256'])
    if proof.get('passed') is not True or proof.get('sourceCommit') != SOURCE or proof.get('productBehaviorBase') != BEHAVIOR:
        raise RuntimeError('runtime-attestation-contract')
    for prefix, key in [(ROOT, 'runtimeFiles'), (ROOT / 'Vendor/AI-Image-Classifier', 'vendorFiles')]:
        for row in proof[key]:
            path = prefix / row['path']
            if not path.is_relative_to(prefix) or path.is_symlink() or not path.is_file() or sha(path) != row['sha256']:
                raise RuntimeError('runtime-source-drift:' + row['path'])
    build = strict_json(STAGE / 'json-guard-v2-build-recorder-controls-receipt.json', plan['buildReceiptSHA256'])
    if (not build.get('passed') or not build.get('complete') or build.get('modelInferenceAuthorized') is not False
            or build.get('sourceCommit') != SOURCE or build.get('compiledManifestSHA256') != plan['compiledManifestSHA256']
            or build.get('sourceAttestationSHA256') != plan['sourceAttestationSHA256']):
        raise RuntimeError('actual-build-controls-required')
    tests = strict_json(STAGE / 'recorder-controls-summary-json-guard-v2.json', plan['recorderControlsSummarySHA256'])
    if (tests.get('totalTestCount') != 7 or tests.get('passedTests') != 7
            or tests.get('failedTests') != 0 or tests.get('skippedTests') != 0):
        raise RuntimeError('exact-seven-controls-required')
    historical = strict_json(STAGE / 'frozen-binary-backup-receipt.json', plan['historicalBinaryBackupSHA256'])
    if not historical.get('passed') or historical.get('compiledManifestSHA256') != 'd630bfa6a64821ac73947765b941253f0b28156dd2064631e8e4b08fcd7e1d16':
        raise RuntimeError('historical-backup-required')
    app = DERIVED / 'Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app'
    if sha(app / 'PurelineNativeCompiledAssets.json') != plan['compiledManifestSHA256']:
        raise RuntimeError('compiled-manifest-drift')
    subprocess.run(['/usr/bin/python3', str(ROOT / 'scripts/pureline_native_assets.py'), 'verify-bundle', '--bundle', str(app)],
                   capture_output=True, check=True, timeout=45)
    roots = [ROOT / 'iosapp/RuntimeFixtures', app / 'PlugIns/HTTrailRuntimeTests.xctest']
    for base in roots:
        if list(base.glob('*/request.json')):
            raise RuntimeError('pre-existing-inference-marker')
        strict_json(base / RESOURCE / 'fresh34-original-failure.json', FAILURE)
        corpus = strict_json(base / 'NativeFourth3420261128/manifest.json', CORPUS)
        chosen = [row for row in corpus['rows'] if row['id'] in IDS]
        if len(chosen) != 6 or len({row['id'] for row in chosen}) != 6:
            raise RuntimeError('fixed-six-fixtures-required')
        for row in chosen:
            path = base / 'NativeFourth3420261128' / row['path']
            if not path.is_relative_to(base / 'NativeFourth3420261128') or path.is_symlink() or sha(path) != row['sha256']:
                raise RuntimeError('public-fixture-identity')
    if hosts():
        raise RuntimeError('fresh-absent-test-host-required')
    return app


def cleanup_markers(marker_paths, owned_sha):
    paths = list(marker_paths)
    query = subprocess.run(['xcrun', 'simctl', 'get_app_container', SIM, BUNDLE, 'app'], capture_output=True, text=True, timeout=15)
    if query.returncode == 0:
        path = Path(query.stdout.strip())
        base = Path('/Users/m1/Library/Developer/CoreSimulator/Devices') / SIM / 'data/Containers/Bundle/Application'
        if not path.is_relative_to(base) or path.name != 'ImageFilterRuntimeHost.app':
            raise RuntimeError('installed-host-path-unrecognized')
        paths.append(path / 'PlugIns/HTTrailRuntimeTests.xctest' / RESOURCE / 'request.json')
    removed = []
    for path in dict.fromkeys(paths):
        if path.exists():
            if path.is_symlink() or sha(path) != owned_sha:
                raise RuntimeError('foreign-marker-refusing-cleanup')
            path.unlink()
            removed.append(str(path))
    return removed


def parse_log(path):
    rows, summaries = [], []
    if path.exists():
        for line in path.read_text(errors='replace').splitlines():
            if 'PURELINE_NATIVE_DIAGNOSTIC_ROW ' in line:
                rows.append(json.loads(line.split('PURELINE_NATIVE_DIAGNOSTIC_ROW ', 1)[1]))
            if 'PURELINE_NATIVE_DIAGNOSTIC_SUMMARY ' in line:
                summaries.append(json.loads(line.split('PURELINE_NATIVE_DIAGNOSTIC_SUMMARY ', 1)[1]))
    return rows, summaries


def run(plan_path, plan_sha, approved_slot):
    if not approved_slot or len(approved_slot) > 120 or '\n' in approved_slot:
        raise RuntimeError('explicit-coordinator-slot-required')
    plan = strict_json(plan_path, plan_sha)
    validate_plan(plan)
    output = STAGE / 'six-id-observer-once'
    output.mkdir(exist_ok=False)
    receipt_path = output / 'receipt.json'
    receipt = {'schema': 1, 'phase': 'native-six-observer', 'approvedSlot': approved_slot,
               'planSHA256': plan_sha, 'sourceCommit': SOURCE, 'productBehaviorBase': BEHAVIOR,
               'compiledManifestSHA256': plan['compiledManifestSHA256'], 'sourceAttestationSHA256': plan['sourceAttestationSHA256'],
               'startedUTC': now(), 'complete': False, 'passed': False, 'newIndependentAccuracySample': False,
               'fresh34QualityGateStillFailed': True}
    save(receipt_path, receipt)
    request = {'schema': 1, 'enabled': True, 'phase': 'native-six-observer', 'sourceCommit': SOURCE,
               'productBehaviorBase': BEHAVIOR, 'sourceManifestSHA256': SOURCE_ASSETS,
               'compiledManifestSHA256': plan['compiledManifestSHA256'],
               'retainedFailureReportSHA256': FAILURE, 'fixtureIDs': IDS}
    encoded = (json.dumps(request, indent=2, sort_keys=True) + '\n').encode()
    marker_sha = digest(encoded)
    process = None
    owned_markers = []
    try:
        app = verify(plan)
        save(output / 'approved-marker.json', request)
        for marker in [ROOT / 'iosapp/RuntimeFixtures' / RESOURCE / 'request.json',
                       app / 'PlugIns/HTTrailRuntimeTests.xctest' / RESOURCE / 'request.json']:
            # A failed second write still leaves the first in owned cleanup.
            with marker.open('xb') as handle:
                owned_markers.append(marker)
                handle.write(encoded)
        command = ['xcodebuild', '-project', str(ROOT / 'iosapp/HTTrailiOS.xcodeproj'), '-scheme', 'HTTrailRuntimeTests',
                   '-derivedDataPath', str(DERIVED), '-clonedSourcePackagesDirPath', str(PACKAGES),
                   '-onlyUsePackageVersionsFromResolvedFile', '-disableAutomaticPackageResolution', '-skipPackageUpdates',
                   '-configuration', 'Debug', '-destination', 'platform=iOS Simulator,id=' + SIM, '-jobs', '4',
                   'ARCHS=arm64', 'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=NO', 'COMPILER_INDEX_STORE_ENABLE=NO',
                   '-collect-test-diagnostics', 'never', '-resultBundlePath', str(output / 'Runtime.xcresult'),
                   '-only-testing:' + SELECTOR, 'test-without-building']
        receipt.update({'command': command, 'markerSHA256': marker_sha})
        save(receipt_path, receipt)
        with (output / 'runtime.log').open('x') as log:
            process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            receipt['pid'] = process.pid
            save(receipt_path, receipt)
            receipt['exitCode'] = process.wait(timeout=600)
        rows, summaries = parse_log(output / 'runtime.log')
        save(output / 'partial-public-rows.json', rows)
        if len(summaries) != 1 or [row['id'] for row in rows] != IDS:
            raise RuntimeError('six-rows-one-summary-required')
        summary = summaries[0]
        summary['rows'] = rows
        save(output / 'diagnostic-results.json', summary)
        tests = subprocess.run(['xcrun', 'xcresulttool', 'get', 'test-results', 'summary', '--path', str(output / 'Runtime.xcresult')],
                               capture_output=True, text=True, timeout=30, check=True)
        tests = json.loads(tests.stdout)
        save(output / 'test-summary.json', tests)
        receipt['passed'] = (receipt['exitCode'] == 0 and summary.get('passed') is True
            and summary.get('sourceCommit') == SOURCE and summary.get('productBehaviorBase') == BEHAVIOR
            and summary.get('compiledManifestSHA256') == plan['compiledManifestSHA256']
            and summary.get('newIndependentAccuracySample') is False and summary.get('fresh34QualityGateStillFailed') is True
            and all(row.get('matchesRetainedOutcome') is True and not row.get('observationErrors') for row in rows)
            and tests.get('totalTestCount') == 1 and tests.get('passedTests') == 1
            and tests.get('failedTests') == 0 and tests.get('skippedTests') == 0)
        receipt['diagnosticResultsSHA256'] = sha(output / 'diagnostic-results.json')
    except BaseException as error:
        receipt.update({'passed': False, 'errorClass': type(error).__name__, 'errorMessage': str(error)[:240]})
    finally:
        if process is not None and process.poll() is None:
            receipt['passed'] = False
            try:
                receipt['ownedProcessCleanup'] = reap(process)
            except BaseException as error:
                receipt['processCleanupError'] = type(error).__name__ + ':' + str(error)[:160]
        if process is not None and hosts():
            try:
                result = subprocess.run(['xcrun', 'simctl', 'terminate', SIM, BUNDLE], capture_output=True, text=True, timeout=15)
                receipt['ownedHostTerminateExit'] = result.returncode
                if result.returncode:
                    receipt['passed'] = False
            except BaseException as error:
                receipt['passed'] = False
                receipt['hostCleanupError'] = type(error).__name__ + ':' + str(error)[:160]
        if owned_markers:
            try:
                receipt['markersRemoved'] = cleanup_markers(owned_markers, marker_sha)
            except BaseException as error:
                receipt['passed'] = False
                receipt['markerCleanupError'] = type(error).__name__ + ':' + str(error)[:160]
        try:
            rows, summaries = parse_log(output / 'runtime.log')
            save(output / 'partial-public-rows.json', rows)
            receipt['rowsObserved'] = len(rows)
        except BaseException as error:
            receipt['passed'] = False
            receipt['partialReceiptError'] = type(error).__name__ + ':' + str(error)[:160]
        receipt['remainingOwnedHostProcesses'] = hosts()
        if receipt['remainingOwnedHostProcesses']:
            receipt['passed'] = False
        receipt.update({'complete': True, 'finishedUTC': now()})
        save(receipt_path, receipt)
    print(json.dumps(receipt))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', required=True, type=Path)
    parser.add_argument('--plan-sha256', required=True)
    parser.add_argument('--approved-slot', required=True)
    arguments = parser.parse_args()
    raise SystemExit(run(arguments.plan, arguments.plan_sha256, arguments.approved_slot))
