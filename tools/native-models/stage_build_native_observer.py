#!/usr/bin/env python3
"""Guarded, zero-inference Mac staging/build for the frozen diagnostic source.

This script never writes a diagnostic request marker and selects only the seven
recorder controls. Existing installed binary and prior evidence are preserved.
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
OLD = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-product-stage-57bcbb8-20261129')
STAGE = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-diagnostic-stage-58c97e-20261129')
DERIVED = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/NativeObserver58c97e')
PACKAGES = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Full/SourcePackages')
SOURCE = '58c97e19251dfe92a4fd07f1ad880f409c615a9a'
PLAN = '1c7335d923325761be71e52329c17fdadb1c300c8cacf008266e2d209212d747'
ATTESTATION = 'dca4ec8233980b15c550c91b862bac51855bec1c66ca32e35202539f30fc3243'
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
    receipt_file = STAGE / 'build-recorder-controls-receipt.json'
    if receipt_file.exists():
        raise RuntimeError('single-attempt-build-receipt-already-exists')
    receipt = {'schema': 1, 'sourceCommit': SOURCE, 'scope': 'source staging, build and seven recorder controls only',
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
        backup = json.loads((STAGE / 'frozen-binary-backup-receipt.json').read_bytes())
        if not backup['passed'] or backup['compiledManifestSHA256'] != 'd630bfa6a64821ac73947765b941253f0b28156dd2064631e8e4b08fcd7e1d16':
            raise RuntimeError('historical-binary-backup-required')
        receipt['historicalBinaryBackupSHA256'] = sha(STAGE / 'frozen-binary-backup-receipt.json')
        if sha(STAGE / 'source-plan.json') != PLAN or sha(OLD / 'full-runtime-source-attestation.json') != ATTESTATION:
            raise RuntimeError('source-plan-or-prior-attestation-drift')
        plan = json.loads((STAGE / 'source-plan.json').read_bytes())
        previous = json.loads((OLD / 'full-runtime-source-attestation.json').read_bytes())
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
            (ROOT / relative).write_bytes(data)
        fixture = ROOT / 'iosapp/RuntimeFixtures/NativeProductDiagnostic20261129'
        fixture.mkdir(exist_ok=False)
        reference = OLD / 'product-fresh-fourth34-frozen-binary-v2/product-results.json'
        if sha(reference) != FAILURE:
            raise RuntimeError('prior-failure-report-drift')
        shutil.copy2(reference, fixture / 'fresh34-original-failure.json')
        runtime_rows = {row['path']: row for row in previous['runtimeFiles']}
        for row in plan['files']:
            runtime_rows[row['path']] = {'path': row['path'], 'sha256': row['sha256'], 'bytes': row['bytes']}
        proof = {'schema': 1, 'sourceCommit': SOURCE, 'productBehaviorBase': plan['productBehaviorBase'],
                 'sourceNeutralitySHA256': plan['sourceNeutralitySHA256'], 'sourcePlanSHA256': PLAN,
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
        built_fixture = app / 'PlugIns/HTTrailRuntimeTests.xctest/NativeProductDiagnostic20261129'
        if sha(built_fixture / 'fresh34-original-failure.json') != FAILURE or (built_fixture / 'request.json').exists():
            raise RuntimeError('built-observer-fixture-identity')
        controls_started = True
        run('zero-model-recorder-controls', common + ['-resultBundlePath', str(STAGE / 'RecorderControls.xcresult'),
            '-only-testing:HTTrailRuntimeTests/PurelineNativeDiagnosticRecorderTests', 'test-without-building'], ROOT, 180)
        result = subprocess.run(['xcrun', 'xcresulttool', 'get', 'test-results', 'summary', '--path', str(STAGE / 'RecorderControls.xcresult')],
                                capture_output=True, text=True, timeout=30, check=True)
        summary = json.loads(result.stdout)
        save(STAGE / 'recorder-controls-summary.json', summary)
        if summary.get('totalTestCount') != 7 or summary.get('passedTests') != 7 or summary.get('failedTests') != 0 or summary.get('skippedTests') != 0:
            raise RuntimeError('exact-seven-recorder-controls-required')
        if sha(compiled) != receipt['compiledManifestSHA256']:
            raise RuntimeError('post-test-compiled-manifest-drift')
        for prefix, key in [(ROOT, 'runtimeFiles'), (ROOT / 'Vendor/AI-Image-Classifier', 'vendorFiles')]:
            for row in proof[key]:
                if sha(prefix / row['path']) != row['sha256']:
                    raise RuntimeError('post-build-source-drift:' + row['path'])
        receipt['recorderControlsSummarySHA256'] = sha(STAGE / 'recorder-controls-summary.json')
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
