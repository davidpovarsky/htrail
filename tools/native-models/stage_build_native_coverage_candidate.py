#!/usr/bin/env python3
"""Guarded, zero-inference Mac build for the frozen native coverage candidate.

This script never writes an inference marker. It selects only70 synthetic
geometry/coverage controls. Prior compiled products and evidence remain intact.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tarfile
import time

ROOT = Path('/Users/m1/builds/pureline-wireguard-app-20261127')
PRODUCT = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-product-stage-57bcbb8-20261129')
OLD = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-diagnostic-stage-58c97e-20261129')
STAGE = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-coverage-stage-972c73b-20261129')
DERIVED = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/NativeCoverage972c73b')
PRIOR_DERIVED = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/NativeObserver58c97e')
PACKAGES = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Full/SourcePackages')
SOURCE = '972c73b3b4013394a46e474b702c4959d863ca78'
PLAN = '95487f3ebefd091d39d3c8af326b2fa2f9728c6a29b7d5e249e2ecce9504afcf'
ATTESTATION = 'bb0c970ff06014c11ba1bb7cb999abf12ef8d9d8862939975f860c5d7412c8cd'
FAILURE = '86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76'
SIM = '6A58D1EB-9CA4-4714-9151-2FE8B54214D7'
BUNDLE = 'com.davidpovarsky.pureline.ImageFilterRuntimeHost'


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n')


def live_hosts():
    return [line.strip() for line in subprocess.check_output(['ps', '-axo', 'pid=,command='], text=True).splitlines()
            if 'ImageFilterRuntimeHost.app/ImageFilterRuntimeHost' in line]


def reap(process):
    if process.poll() is not None:
        return {'exitCode': process.returncode, 'signals': []}
    group = os.getpgid(process.pid)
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


def main():
    receipt_file = STAGE / 'build-coverage-controls-receipt.json'
    if receipt_file.exists():
        raise RuntimeError('single-attempt-build-receipt-already-exists')
    receipt = {'schema': 1, 'sourceCommit': SOURCE, 'scope': 'source staging, one build and70 synthetic controls only',
               'modelInferenceAuthorized': False, 'passed': False, 'complete': False, 'startedUTC': now(),
               'diskBefore': shutil.disk_usage(ROOT).free, 'derivedDataPath': str(DERIVED), 'phases': []}
    save(receipt_file, receipt)

    def run(name, command, cwd, timeout):
        row = {'name': name, 'command': command, 'startedUTC': now()}
        receipt['phases'].append(row)
        save(receipt_file, receipt)
        process = None
        start = time.monotonic()
        log_path = STAGE / (name + '.log')
        try:
            with log_path.open('x') as log:
                process = subprocess.Popen(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                row['pid'] = process.pid
                save(receipt_file, receipt)
                row['exitCode'] = process.wait(timeout=timeout)
            if row['exitCode'] != 0:
                raise RuntimeError(name + '-failed')
        finally:
            if process is not None and process.poll() is None:
                row['ownedProcessCleanup'] = reap(process)
            row.update({'finishedUTC': now(), 'elapsedSeconds': round(time.monotonic() - start, 3)})
            if log_path.exists():
                row['logSHA256'] = sha(log_path)
            save(receipt_file, receipt)

    controls_started = False
    try:
        prior_app = PRIOR_DERIVED / 'Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app'
        if sha(prior_app / 'PurelineNativeCompiledAssets.json') != 'd581c4f372f4cc37791799c6c938cdeecb85869e54693ea6bff2bc0d8ad6bde2':
            raise RuntimeError('prior-compiled-observer-product-missing-or-changed')
        inventory = []
        for path in sorted(prior_app.rglob('*')):
            if path.is_symlink():
                inventory.append({'path': str(path.relative_to(prior_app)), 'symlink': os.readlink(path)})
            elif path.is_file():
                inventory.append({'path': str(path.relative_to(prior_app)), 'bytes': path.stat().st_size, 'sha256': sha(path)})
        save(STAGE / 'retained-prior-binary-inventory.json', {'retainedInPlace': str(prior_app), 'files': inventory})
        receipt['priorBinaryInventorySHA256'] = sha(STAGE / 'retained-prior-binary-inventory.json')
        if sha(STAGE / 'source-plan.json') != PLAN or sha(OLD / 'full-runtime-source-attestation-json-guard-v2.json') != ATTESTATION:
            raise RuntimeError('source-plan-or-prior-attestation-drift')
        plan = json.loads((STAGE / 'source-plan.json').read_bytes())
        previous = json.loads((OLD / 'full-runtime-source-attestation-json-guard-v2.json').read_bytes())
        if live_hosts() or list((ROOT / 'iosapp/RuntimeFixtures').glob('*/request.json')):
            raise RuntimeError('active-host-or-inference-marker')
        for prefix, key in [(ROOT, 'runtimeFiles'), (ROOT / 'Vendor/AI-Image-Classifier', 'vendorFiles')]:
            for row in previous[key]:
                path = prefix / row['path']
                if path.is_symlink() or sha(path) != row['sha256']:
                    raise RuntimeError('prior-source-drift:' + row['path'])
        if DERIVED.exists() or not PACKAGES.is_dir():
            raise RuntimeError('fresh-derived-path-and-existing-pinned-packages-required')
        archive = STAGE / plan['archive']['name']
        if sha(archive) != plan['archive']['sha256'] or plan['sourceCommit'] != SOURCE:
            raise RuntimeError('payload-identity')
        payload = {}
        with tarfile.open(archive, 'r:gz') as tar:
            members = [m for m in tar.getmembers() if m.isfile()]
            if {m.name for m in members} != {x['path'] for x in plan['files']} or any(m.issym() or m.islnk() for m in tar.getmembers()):
                raise RuntimeError('payload-members')
            for row in plan['files']:
                data = tar.extractfile(row['path']).read()
                if hashlib.sha256(data).hexdigest() != row['sha256'] or len(data) != row['bytes']:
                    raise RuntimeError('payload-bytes')
                target = ROOT / row['path']
                if not target.is_relative_to(ROOT / 'iosapp') or target.is_symlink():
                    raise RuntimeError('payload-target')
                if row['baseSHA256'] is None:
                    if target.exists():
                        raise RuntimeError('new-target-exists')
                elif sha(target) != row['baseSHA256']:
                    raise RuntimeError('base-target-drift')
                payload[row['path']] = data
        with tarfile.open(STAGE / 'previous-source-and-project.tar.gz', 'x:gz') as backup_tar:
            for row in plan['files']:
                if row['baseSHA256']:
                    backup_tar.add(ROOT / row['path'], arcname=row['path'], recursive=False)
            backup_tar.add(ROOT / 'iosapp/HTTrailiOS.xcodeproj', arcname='iosapp/HTTrailiOS.xcodeproj')
        for relative, data in payload.items():
            target = ROOT / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        fixture = ROOT / 'iosapp/RuntimeFixtures/NativeCoverageCandidate20261129'
        fixture.mkdir(exist_ok=False)
        references = [
            (ROOT / 'iosapp/RuntimeFixtures/NativeProductAcceptance20261128/qualified-v2-reference.json',
             'qualified-v2-reference.json', '4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11'),
            (PRODUCT / 'product-fresh-fourth34-frozen-binary-v2/product-results.json',
             'known-fourth34-reference.json', FAILURE),
        ]
        for reference, filename, expected in references:
            if sha(reference) != expected:
                raise RuntimeError('prior-reference-report-drift:' + filename)
            shutil.copy2(reference, fixture / filename)
        runtime_rows = {row['path']: row for row in previous['runtimeFiles']}
        for row in plan['files']:
            runtime_rows[row['path']] = {'path': row['path'], 'sha256': row['sha256'], 'bytes': row['bytes']}
        proof = {'schema': 1, 'sourceCommit': SOURCE, 'productBehaviorBase': plan['behaviorBase'],
                 'sourceAuditSHA256': plan['sourceAuditSHA256'], 'sourcePlanSHA256': PLAN,
                 'runtimeFiles': list(sorted(runtime_rows.values(), key=lambda x: x['path'])),
                 'vendorFiles': previous['vendorFiles'], 'passed': True,
                 'generatedInfoException': previous.get('generatedInfoException'), 'createdUTC': now()}
        save(STAGE / 'full-runtime-source-attestation.json', proof)
        receipt['sourceAttestationSHA256'] = sha(STAGE / 'full-runtime-source-attestation.json')
        receipt['runtimeFiles'] = len(proof['runtimeFiles'])
        receipt['vendorFiles'] = len(proof['vendorFiles'])
        receipt['sourceStaged'] = True
        save(receipt_file, receipt)
        run('generate', ['/opt/homebrew/bin/xcodegen', 'generate'], ROOT / 'iosapp', 45)
        common = ['xcodebuild', '-project', str(ROOT / 'iosapp/HTTrailiOS.xcodeproj'), '-scheme', 'HTTrailRuntimeTests',
                  '-derivedDataPath', str(DERIVED), '-clonedSourcePackagesDirPath', str(PACKAGES),
                  '-onlyUsePackageVersionsFromResolvedFile', '-disableAutomaticPackageResolution', '-skipPackageUpdates',
                  '-configuration', 'Debug', '-destination', 'platform=iOS Simulator,id=' + SIM,
                  '-jobs', '4', 'ARCHS=arm64', 'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=NO',
                  'COMPILER_INDEX_STORE_ENABLE=NO', '-collect-test-diagnostics', 'never']
        run('build-for-testing', common + ['-resultBundlePath', str(STAGE / 'Build.xcresult'), 'build-for-testing'], ROOT, 600)
        app = DERIVED / 'Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app'
        run('verify-built-host', ['/usr/bin/python3', str(ROOT / 'scripts/pureline_native_assets.py'), 'verify-bundle', '--bundle', str(app)], ROOT, 40)
        compiled = app / 'PurelineNativeCompiledAssets.json'
        shutil.copy2(compiled, STAGE / 'built-host-native-manifest.json')
        receipt['compiledManifestSHA256'] = sha(compiled)
        built_fixture = app / 'PlugIns/HTTrailRuntimeTests.xctest/NativeCoverageCandidate20261129'
        for _, filename, expected in references:
            if sha(built_fixture / filename) != expected or (built_fixture / 'request.json').exists():
                raise RuntimeError('built-candidate-reference-identity')
        controls_started = True
        run('zero-model-coverage-controls', common + ['-resultBundlePath', str(STAGE / 'CoverageControls.xcresult'),
            '-parallel-testing-enabled', 'NO',
            '-only-testing:HTTrailRuntimeTests/PurelineNativeCoverageTests',
            '-only-testing:HTTrailRuntimeTests/PurelinePersonCropPreprocessorTests',
            '-only-testing:HTTrailRuntimeTests/PurelinePersonRegionPlannerTests',
            'test-without-building'], ROOT, 240)
        result = subprocess.run(['xcrun', 'xcresulttool', 'get', 'test-results', 'summary', '--path', str(STAGE / 'CoverageControls.xcresult')],
                                capture_output=True, text=True, timeout=30, check=True)
        summary = json.loads(result.stdout)
        save(STAGE / 'coverage-controls-summary.json', summary)
        if summary.get('totalTestCount') != 70 or summary.get('passedTests') != 70 or summary.get('failedTests') != 0 or summary.get('skippedTests') != 0:
            raise RuntimeError('exact70-synthetic-controls-required')
        if sha(compiled) != receipt['compiledManifestSHA256']:
            raise RuntimeError('post-test-compiled-manifest-drift')
        for prefix, key in [(ROOT, 'runtimeFiles'), (ROOT / 'Vendor/AI-Image-Classifier', 'vendorFiles')]:
            for row in proof[key]:
                if sha(prefix / row['path']) != row['sha256']:
                    raise RuntimeError('post-build-source-drift:' + row['path'])
        receipt['controlsSummarySHA256'] = sha(STAGE / 'coverage-controls-summary.json')
        if list((ROOT / 'iosapp/RuntimeFixtures').glob('*/request.json')):
            raise RuntimeError('unexpected-inference-marker-after-controls')
        receipt['actualRealModelCalls'] = 0
        receipt['zeroModelEvidence'] = 'Only three synthetic suites selected; live acceptance test not selected; all inference closures injected; no request marker'
        receipt['passed'] = True
    except BaseException as error:
        receipt['errorClass'] = type(error).__name__
        receipt['errorMessage'] = str(error)[:300]
    finally:
        if controls_started and live_hosts():
            result = subprocess.run(['xcrun', 'simctl', 'terminate', SIM, BUNDLE], capture_output=True, text=True, timeout=15)
            receipt['ownedHostTerminateExit'] = result.returncode
            if result.returncode != 0:
                receipt['passed'] = False
        receipt['remainingOwnedHostProcesses'] = live_hosts()
        if receipt['remainingOwnedHostProcesses']:
            receipt['passed'] = False
        receipt.update({'complete': True, 'finishedUTC': now(), 'diskAfter': shutil.disk_usage(ROOT).free})
        save(receipt_file, receipt)
    print(json.dumps(receipt))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
