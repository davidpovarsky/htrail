"""Run existing no-model ownership/cancellation/budget controls under both factories."""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys

MODULES = {'budget': 'check_service_budget', 'cancellation': 'check_cancellation',
           'ownership': 'check_header_pool_ownership'}


async def execute(args, report):
    module = importlib.import_module(MODULES[args.suite])
    loop = asyncio.get_running_loop()
    prior = loop.get_task_factory()
    selected = asyncio.eager_task_factory if args.factory == 'eager' else None
    loop.set_task_factory(selected)
    try:
        assert loop.get_task_factory() is selected
        await asyncio.wait_for(module.main(), timeout=25)
        report['passed'] = True
    finally:
        report['completed_cases'] = len(module.rows)
        report['rows'] = list(module.rows)
        loop.set_task_factory(prior)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--factory', choices=['default', 'eager'], required=True)
    parser.add_argument('--suite', choices=MODULES, required=True)
    args = parser.parse_args()
    report = {'schema': 1, 'started_utc': datetime.now(timezone.utc).isoformat(),
              'factory': args.factory, 'suite': args.suite, 'passed': False,
              'python': sys.version, 'model_sessions': 0, 'model_calls': 0, 'sockets': 0}
    try:
        asyncio.run(execute(args, report))
    except BaseException as error:
        report['failure_class'] = type(error).__name__
        raise
    finally:
        here = Path(__file__).parent
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(),
            source_sha256={name: hashlib.sha256((here / name).read_bytes()).hexdigest()
                for name in ['check_task_factory_regressions.py', MODULES[args.suite] + '.py',
                             'downstream/process_pool.py', 'downstream/service_budget.py',
                             'downstream/fair_admission.py', 'downstream/pureline_addon_candidate.py',
                             'tests/cancellable_pipeline_worker.py']})
        out = Path(os.environ['PURELINE_EVIDENCE_DIR']); out.mkdir(parents=True, exist_ok=True)
        with (out / 'factory-regression-receipt.json').open('x') as stream:
            json.dump(report, stream, indent=2); stream.write('\n')
        print(json.dumps(report))


if __name__ == '__main__': main()
