#!/usr/bin/env python3
"""One explicitly selected native product phase. No automatic next phase/retry.

The coordinator grants the Mac CPU slot separately. All inference markers are
owned by this invocation and removed from source/built/installed test bundles.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

ROOT = Path('/Users/m1/builds/pureline-wireguard-app-20261127')
STAGE = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-product-stage-57bcbb8-20261129')
DERIVED = Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Full')
SOURCE = '57bcbb8b834ff414bd619896bdc580a5164f9621'
SOURCE_MANIFEST = '5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db'
COMPILED = 'd630bfa6a64821ac73947765b941253f0b28156dd2064631e8e4b08fcd7e1d16'
FORMAT = '1919d40d4d51912a171b6608fda3e257c883bfc5ca3efe081b7f3e251708c768'
ATTESTATION = 'dca4ec8233980b15c550c91b862bac51855bec1c66ca32e35202539f30fc3243'
SIMULATOR = '6A58D1EB-9CA4-4714-9151-2FE8B54214D7'
BUNDLE = 'com.davidpovarsky.pureline.ImageFilterRuntimeHost'
SELECTORS = {
    'product-parity-281': ('testLiveProductParityOnFrozen41AndOriginal240', 281, 600),
    'product-formats': ('testLiveProductNativeFormatsWithExplicitUnsupportedBoundaries', 14, 240),
    'product-fresh-fourth34': ('testLiveProductFreshFourth34AfterFrozenParity', 34, 300),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n')


def verify_sources():
    data = (STAGE / 'full-runtime-source-attestation.json').read_bytes()
    if digest(data) != ATTESTATION:
        raise RuntimeError('source-attestation-changed')
    proof = json.loads(data)
    if proof.get('passed') is not True or proof.get('sourceCommit') != SOURCE:
        raise RuntimeError('source-attestation-failed')
    for prefix, key in [(ROOT, 'runtimeFiles'), (ROOT / 'Vendor/AI-Image-Classifier', 'vendorFiles')]:
        for row in proof[key]:
            path = prefix / row['path']
            if path.is_symlink() or not path.is_file() or digest(path.read_bytes()) != row['sha256']:
                raise RuntimeError('runtime-source-changed:' + row['path'])
    host = DERIVED / 'Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app'
    if digest((host / 'PurelineNativeCompiledAssets.json').read_bytes()) != COMPILED:
        raise RuntimeError('compiled-manifest-changed')
    subprocess.run(['/usr/bin/python3', str(ROOT / 'scripts/pureline_native_assets.py'),
                    'verify-bundle', '--bundle', str(host)], check=True, capture_output=True, timeout=30)


def host_processes():
    lines = subprocess.check_output(['ps', '-axo', 'pid=,command='], text=True).splitlines()
    return [line.strip() for line in lines if 'ImageFilterRuntimeHost.app/ImageFilterRuntimeHost' in line]


def reap_owned_process(process):
    """Own Popen/session only; never signal a group found by name or substring."""
    status = process.poll()
    if status is not None:
        return {'alreadyExited': True, 'exitCode': status, 'signals': []}
    try:
        group = os.getpgid(process.pid)
    except ProcessLookupError:
        return {'alreadyExited': True, 'exitCode': process.wait(timeout=2), 'signals': []}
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
    return {'alreadyExited': False, 'exitCode': status, 'signals': signals}


def marker_for(phase, parity_report):
    result = {'schema': 1, 'enabled': True, 'phase': phase, 'sourceCommit': SOURCE,
              'sourceManifestSHA256': SOURCE_MANIFEST, 'compiledManifestSHA256': COMPILED}
    if phase != 'product-parity-281':
        if parity_report is None:
            raise RuntimeError('prior-product-parity-required')
        data = parity_report.read_bytes()
        proof = json.loads(data)
        if (proof.get('passed') is not True or proof.get('phase') != 'product-parity-281'
                or proof.get('declaredSourceCommit') != SOURCE or proof.get('compiledManifestSHA256') != COMPILED
                or proof.get('sourceManifestSHA256') != SOURCE_MANIFEST):
            raise RuntimeError('prior-product-parity-identity-failed')
        result['productParityReportSHA256'] = digest(data)
    if phase == 'product-formats':
        result['formatManifestSHA256'] = FORMAT
    return result


def cleanup_marker(marker, marker_hash):
    candidates = [marker]
    products = DERIVED / 'Build/Products/Debug-iphonesimulator'
    candidates.extend(products.glob('**/NativeProductAcceptance20261128/request.json'))
    query = subprocess.run(['xcrun', 'simctl', 'get_app_container', SIMULATOR, BUNDLE, 'app'],
                           capture_output=True, text=True, timeout=15)
    if query.returncode == 0:
        container = Path(query.stdout.strip())
        expected = Path('/Users/m1/Library/Developer/CoreSimulator/Devices') / SIMULATOR / 'data/Containers/Bundle/Application'
        if not container.is_relative_to(expected) or container.name != 'ImageFilterRuntimeHost.app':
            raise RuntimeError('installed-test-host-path-unrecognized')
        candidates.extend(container.glob('**/NativeProductAcceptance20261128/request.json'))
    removed = []
    for path in dict.fromkeys(candidates):
        if path.exists():
            if path.is_symlink() or digest(path.read_bytes()) != marker_hash:
                raise RuntimeError('foreign-marker-refusing-cleanup')
            path.unlink()
            removed.append(str(path))
    return removed


def run(phase, parity_report, approved_slot, run_label):
    selector, expected_rows, timeout = SELECTORS[phase]
    import re
    if not re.fullmatch(r'[a-z0-9-]{1,48}', run_label):
        raise RuntimeError('explicit-safe-run-label-required')
    output = STAGE / (phase + '-' + run_label)
    output.mkdir(exist_ok=False)
    marker = ROOT / 'iosapp/RuntimeFixtures/NativeProductAcceptance20261128/request.json'
    request = marker_for(phase, parity_report)
    marker_data = (json.dumps(request, indent=2, sort_keys=True) + '\n').encode()
    marker_hash = digest(marker_data)
    save(output / 'approved-marker.json', request)
    receipt = {'schema': 1, 'phase': phase, 'sourceCommit': SOURCE, 'approvedSlot': approved_slot,
               'sourceAttestationSHA256': ATTESTATION, 'compiledManifestSHA256': COMPILED,
               'startedUTC': datetime.now(timezone.utc).isoformat(), 'complete': False, 'passed': False,
               'markerSHA256': marker_hash, 'diskBefore': subprocess.check_output(['df', '-k', '/System/Volumes/Data'], text=True)}
    save(output / 'receipt.json', receipt)
    process = None
    installed = False
    try:
        verify_sources()
        if host_processes() or list((ROOT / 'iosapp/RuntimeFixtures').glob('*/request.json')):
            raise RuntimeError('fresh-host-and-absent-markers-required')
        built_resource = DERIVED / 'Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app/PlugIns/HTTrailRuntimeTests.xctest/NativeProductAcceptance20261128'
        # Freeze after compilation. Never let a subsequent build rewrite CoreML
        # compiler identifiers after the marker's compiled identity was bound.
        if (not built_resource.is_dir() or (built_resource / 'request.json').exists()
                or digest((built_resource / 'qualified-v2-reference.json').read_bytes())
                    != '4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11'):
            raise RuntimeError('frozen-built-test-resources-required')
        if phase == 'product-fresh-fourth34':
            data = parity_report.read_bytes()
            (marker.parent / 'product-parity-pass.json').write_bytes(data)
            (built_resource / 'product-parity-pass.json').write_bytes(data)
        marker.write_bytes(marker_data)
        installed = True
        (built_resource / 'request.json').write_bytes(marker_data)
        command = ['xcodebuild', '-project', str(ROOT / 'iosapp/HTTrailiOS.xcodeproj'), '-scheme', 'HTTrailRuntimeTests',
            '-derivedDataPath', str(DERIVED), '-clonedSourcePackagesDirPath', str(DERIVED / 'SourcePackages'),
            '-onlyUsePackageVersionsFromResolvedFile', '-disableAutomaticPackageResolution', '-skipPackageUpdates',
            '-configuration', 'Debug', '-destination', 'platform=iOS Simulator,id=' + SIMULATOR,
            '-jobs', '4', 'ARCHS=arm64', 'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=NO',
            'COMPILER_INDEX_STORE_ENABLE=NO', '-collect-test-diagnostics', 'never',
            '-resultBundlePath', str(output / 'Runtime.xcresult'),
            '-only-testing:HTTrailRuntimeTests/PurelineNativeProductReplayTests/' + selector, 'test-without-building']
        receipt['command'] = command
        save(output / 'receipt.json', receipt)
        with (output / 'runtime.log').open('x') as log:
            process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            receipt['pid'] = process.pid
            save(output / 'receipt.json', receipt)
            try:
                receipt['exitCode'] = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                receipt['timeout'] = True
                os.killpg(process.pid, signal.SIGTERM)
                try: receipt['exitCode'] = process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    receipt['exitCode'] = process.wait(timeout=5)
        lines = (output / 'runtime.log').read_text(errors='replace').splitlines()
        summary, rows = None, []
        row_prefix = 'PURELINE_NATIVE_PRODUCT_FORMAT_ROW ' if phase == 'product-formats' else 'PURELINE_NATIVE_PRODUCT_ROW '
        for line in lines:
            if row_prefix in line:
                rows.append(json.loads(line.split(row_prefix, 1)[1]))
            if 'PURELINE_NATIVE_PRODUCT_SUMMARY ' in line:
                if summary is not None: raise RuntimeError('duplicate-final-product-summary')
                summary = json.loads(line.split('PURELINE_NATIVE_PRODUCT_SUMMARY ', 1)[1])
        save(output / 'partial-public-rows.json', rows)
        receipt['rowsObserved'] = len(rows)
        if summary is None or len(rows) != expected_rows:
            raise RuntimeError('incomplete-product-receipt')
        if phase != 'product-formats':
            for group in summary['sets']:
                group['rows'] = [row for row in rows if row['set'] == group['name']]
        else:
            # Format summary retains rows too; require exact agreement.
            if summary['rows'] != rows: raise RuntimeError('format-receipt-row-mismatch')
        save(output / 'product-results.json', summary)
        q = subprocess.run(['xcrun', 'xcresulttool', 'get', 'test-results', 'summary', '--path', str(output / 'Runtime.xcresult')],
                           capture_output=True, text=True, timeout=30, check=True)
        test = json.loads(q.stdout)
        save(output / 'test-summary.json', test)
        receipt['passed'] = (receipt.get('exitCode') == 0 and not receipt.get('timeout')
            and summary.get('passed') is True and test.get('totalTestCount') == 1
            and test.get('passedTests') == 1 and test.get('failedTests') == 0 and test.get('skippedTests') == 0)
        receipt['productResultsSHA256'] = digest((output / 'product-results.json').read_bytes())
    except BaseException as error:
        receipt['passed'] = False
        receipt['errorClass'] = type(error).__name__
        receipt['errorMessage'] = str(error)[:240]
    finally:
        if process is not None and process.poll() is None:
            # Handles an exception after Popen but before/inside wait as well as
            # the timeout path. Emergency cleanup cannot turn a failed run green.
            receipt['passed'] = False
            try: receipt['ownedProcessCleanup'] = reap_owned_process(process)
            except BaseException as error:
                receipt['processCleanupError'] = type(error).__name__ + ':' + str(error)[:180]
        # Only this test host may have been started by this explicitly owned run.
        if process is not None and host_processes():
            q = subprocess.run(['xcrun', 'simctl', 'terminate', SIMULATOR, BUNDLE], capture_output=True, text=True, timeout=15)
            receipt['ownedHostTerminateExit'] = q.returncode
            if q.returncode != 0: receipt['passed'] = False
        if installed:
            try: receipt['markersRemoved'] = cleanup_marker(marker, marker_hash)
            except BaseException as error:
                receipt['passed'] = False; receipt['cleanupError'] = type(error).__name__ + ':' + str(error)[:180]
        receipt['remainingOwnedHostProcesses'] = host_processes()
        if receipt['remainingOwnedHostProcesses']: receipt['passed'] = False
        receipt['complete'] = True
        receipt['finishedUTC'] = datetime.now(timezone.utc).isoformat()
        receipt['diskAfter'] = subprocess.check_output(['df', '-k', '/System/Volumes/Data'], text=True)
        save(output / 'receipt.json', receipt)
    print(json.dumps({key: value for key, value in receipt.items() if key != 'command'}, sort_keys=True))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=SELECTORS, required=True)
    parser.add_argument('--prior-product-parity', type=Path)
    parser.add_argument('--approved-slot', required=True)
    parser.add_argument('--run-label', required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.phase, args.prior_product_parity, args.approved_slot, args.run_label))
