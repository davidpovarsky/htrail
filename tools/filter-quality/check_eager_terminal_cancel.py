"""Actual child terminal response racing the last subscriber's cancellation."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from check_cancellation import fixture, trace, until
from downstream.service_budget import ServicePolicy


async def main():
    rows = []
    loop = asyncio.get_running_loop()
    previous = loop.get_task_factory()
    report = {'schema': 1, 'started_utc': datetime.now(timezone.utc).isoformat(), 'passed': False,
              'model_calls': 0, 'model_sessions': 0, 'sockets': 0, 'rows': rows}
    try:
        for name, factory in [('default', None), ('eager', asyncio.eager_task_factory)]:
            loop.set_task_factory(factory)
            async with fixture(workers=1, queued=0, timeout=18) as (root, pool):
                targets, signals = [], []
                original = pool._exchange_finished
                def completed_before_cancel(exchange):
                    original(exchange)
                    assert exchange.done() and not exchange.cancelled()
                    if targets: targets[0].cancel()
                pool._exchange_finished = completed_before_cancel
                task = asyncio.create_task(pool.inspect(b'run:0.01', 'image/png',
                    budget=ServicePolicy().start(), on_release=signals.append))
                targets.append(task)
                results = await asyncio.gather(task, return_exceptions=True)
                assert isinstance(results[0], asyncio.CancelledError)
                await until(lambda: signals and signals[0].done())
                row = {'factory': name, 'calls': sum(e['kind'] == 'call' for e in trace(root)),
                       'terminal_proof_received': pool.metrics['cancel_terminal_acks'],
                       'drains': len(pool._draining), 'drain_leases': len(pool._drain_leases),
                       'admitted': pool.admitted, 'retained_bytes': pool.metrics['retained_request_bytes'],
                       'cache_entries': len(pool.cache), 'release_settled': signals[0].done(),
                       'passed': not pool._draining and not pool._drain_leases and pool.admitted == 0}
                rows.append(row)
                assert row['passed'] and row['calls'] == 1 and not pool.cache
                assert row['terminal_proof_received'] == 1 and row['retained_bytes'] == 0
                pool._exchange_finished = original
                pid = pool.workers[0].process.pid
                result = await pool.inspect(b'next-after-terminal-race', 'image/png', budget=ServicePolicy().start())
                assert result['response']['fixturePid'] == pid and pool.workers[0].spawn_count == 1
                row['same_worker_reused'] = True
        report['passed'] = True
    except BaseException as error:
        report['failure_class'] = type(error).__name__
        raise
    finally:
        loop.set_task_factory(previous)
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(),
            source_sha256={name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
                for name in ['check_eager_terminal_cancel.py', 'downstream/process_pool.py',
                             'downstream/service_budget.py', 'tests/cancellable_pipeline_worker.py']})
        out = Path(os.environ['PURELINE_EVIDENCE_DIR']); out.mkdir(parents=True, exist_ok=True)
        with (out / 'eager-terminal-cancel-controls.json').open('x') as stream:
            json.dump(report, stream, indent=2); stream.write('\n')
        print(json.dumps(report))


if __name__ == '__main__': asyncio.run(main())
