"""Read-only derived summary of the already completed, single native run."""
import hashlib
import json
from pathlib import Path

STAGE = Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-coverage-stage-972c73b-20261129')
OUT = STAGE / 'coverage-known-315-frozen-once'
ROOT = Path('/Users/m1/builds/pureline-wireguard-app-20261127/iosapp/RuntimeFixtures/NativeCoverageCandidate20261129')
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
r = json.loads((OUT / 'receipt.json').read_text())
assert r['complete'], 'run-not-complete'
p = OUT / 'candidate-results.json'
assert sha(p) == r['resultSHA256']
d = json.loads(p.read_text())
assert d['declaredSourceCommit'] == '972c73b3b4013394a46e474b702c4959d863ca78'
assert d['compiledManifestSHA256'] == '86bed08f301030f3b0a6973c7e9ea2273d774fa7641576c64ef8c496bd17273b'
previous = {}
for name, expected in [('qualified-v2-reference.json', '4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11'),
                       ('known-fourth34-reference.json', '86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76')]:
    path = ROOT / name
    assert sha(path) == expected
    reference = json.loads(path.read_text())
    for group in reference['sets']:
        for row in group['rows']:
            key = group['name'] + ':' + row['id']
            assert key not in previous
            previous[key] = row
assert len(previous) == 315
changes, errors, regressions = [], [], []
sets = []
for group in d['sets']:
    sets.append({key: value for key, value in group.items() if key != 'rows'})
    for row in group['rows']:
        key = group['name'] + ':' + row['id']
        old = previous[key]
        assert old['sha256'] == row['sha256']
        if row.get('actual') == 'error' or row.get('risk') == 'incomplete-evidence':
            errors.append(key)
        if row.get('previouslyCorrectDecisionRegressed'):
            regressions.append(key)
        if row.get('decisionChanged') or row.get('previouslyCorrectDecisionRegressed') or not row.get('policyCorrect'):
            changes.append({'set': group['name'], 'id': row['id'], 'expected': row['expected'],
                'oldActual': old['actual'], 'actual': row['actual'], 'oldRisk': old['risk'], 'risk': row.get('risk'),
                'previouslyCorrectDecisionRegressed': row.get('previouslyCorrectDecisionRegressed'),
                'oldHighestWomanScore': old.get('highestWomanScore'), 'highestWomanScore': row.get('highestWomanScore'),
                'oldRegionCount': old.get('personCount'), 'inspectionRegionCount': row.get('personCount'),
                'triggeredClass': row.get('triggeredClass'), 'modelsRun': row.get('modelsRun'),
                'mobileCalls': row.get('actualMobileCalls'), 'supplementalCalls': row.get('actualSupplementalCalls'),
                'coverage': row.get('coverage'), 'elapsedMs': row.get('elapsedMs')})
summary = {'schema': 1, 'actualReceiptPassed': r['passed'], 'qualityPassed': d['passed'],
           'startedUTC': r['startedUTC'], 'finishedUTC': r['finishedUTC'], 'sets': sets,
           'gateFailures': d['gateFailures'], 'mobile': d['mobile'], 'supplemental': d['supplemental'],
           'vendorModelLoads': d['vendorModelLoads'], 'regressions': regressions,
           'runtimeOrIncompleteRows': errors, 'changedOrStillIncorrectRows': changes,
           'newIndependentAccuracySample': False,
           'cleanup': {k: r.get(k) for k in ['ownedProcessCleanup','ownedHostTerminateExit','removedOwnedResources','remainingOwnedHostProcesses','resourceCleanupError','processCleanupError','hostStateError']},
           'resultSHA256': sha(p), 'receiptSHA256': sha(OUT / 'receipt.json'),
           'sourceManifestSHA256': d['sourceManifestSHA256'], 'compiledManifestSHA256': d['compiledManifestSHA256']}
(OUT / 'derived-summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
print(json.dumps(summary))
