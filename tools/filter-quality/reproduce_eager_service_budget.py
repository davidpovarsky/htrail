"""Preserved no-model default/eager task-factory causality control."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from check_cancellation import fixture, trace
from downstream.service_budget import ServicePolicy
from downstream.process_pool import InspectionTimeout


async def main():
    loop = asyncio.get_running_loop()
    previous = loop.get_task_factory()
    rows = []
    try:
        for name, factory in [('default', None), ('eager', asyncio.eager_task_factory)]:
            loop.set_task_factory(factory)
            async with fixture(workers=1, queued=1, timeout=18) as (root, pool):
                budget = ServicePolicy().start()
                started = time.monotonic()
                row = {'factory': name, 'workers_ready': all(w.ready_info for w in pool.workers) is True,
                       'dispatch_remaining_before': budget.dispatch_by - started,
                       'finish_remaining_before': budget.finish_by - started}
                try:
                    result = await pool.inspect(b'run:0.01', 'image/png', budget=budget)
                    row.update(action=result['decision']['action'], failure=None)
                except InspectionTimeout as error:
                    row.update(action=None, failure=type(error).__name__, phase=error.phase)
                row.update(elapsed_ms=(time.monotonic() - started) * 1000,
                           synthetic_worker_calls=sum(e['kind'] == 'call' for e in trace(root)),
                           cache_entries=len(pool.cache), metrics=dict(pool.metrics))
                rows.append(row)
    finally:
        loop.set_task_factory(previous)
        report = {'schema': 1, 'utc': datetime.now(timezone.utc).isoformat(),
                  'source_sha256': {name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
                       for name in ['reproduce_eager_service_budget.py', 'downstream/process_pool.py',
                                    'downstream/service_budget.py', 'tests/cancellable_pipeline_worker.py']},
                  'python': sys.version, 'model_sessions': 0, 'model_calls': 0, 'sockets': 0,
                  'rows': rows, 'worker_cleanup_assertions_completed': len(rows) == 2,
                  'interpretation': 'Reproduction, not an acceptance pass: warmed-worker dispatch must work under both factories.'}
        output = Path(os.environ['PURELINE_EVIDENCE_DIR'])
        output.mkdir(parents=True, exist_ok=True)
        with (output / 'default-vs-eager-reproduction.json').open('x') as stream:
            json.dump(report, stream, indent=2); stream.write('\n')
        print(json.dumps(report))


if __name__ == '__main__': asyncio.run(main())
