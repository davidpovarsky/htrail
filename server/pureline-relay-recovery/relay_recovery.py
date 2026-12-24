"""Pureline direct-RPC supervision, compatible with Modal input-plane routing.

The European input plane does not support Function.spawn. Retain the
existing direct remote invocation; do not disable its region constraint.
An expired result is never accepted. The local process watchdog bounds
a wedged RPC; systemd controls restart rate. Remote cancellation is not
claimed: the existing cloud input expiry and execution timeout still apply.
"""
import math
import os
import threading
import time

class RemoteDeadlineExceeded(TimeoutError):
    pass

def direct_with_deadline(remote, args, deadline, *, clock=time.monotonic):
    if not math.isfinite(deadline) or deadline <= clock():
        raise RemoteDeadlineExceeded("expired before submission")
    result = remote(*args)
    if clock() >= deadline:
        raise RemoteDeadlineExceeded("late remote result")
    return result

def watchdog_status(batcher, boot_started, *, clock=time.monotonic,
                    startup_limit=128.0, rpc_limit=36.0):
    now = clock()
    if batcher is None:
        return "startup_stalled" if now - boot_started >= startup_limit else None
    if not batcher.thread.is_alive():
        return "batch_worker_stopped"
    started = batcher.last_start
    if getattr(batcher, "warming", False):
        # A scaled-to-zero GPU needs up to a minute to load. Killing the relay
        # at the RPC limit here turned one slow start into a page of failures.
        return "warm_stalled" if started and now - started >= startup_limit else None
    if started and now - started >= rpc_limit:
        return "rpc_stalled"
    return None

class HardDeadlineWatchdog:
    def __init__(self, status, *, emit, interval=.25, exit_process=os._exit):
        self.status = status
        self.emit = emit
        self.interval = interval
        self.exit_process = exit_process
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, name="relay-deadline-watchdog", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(timeout=max(.5, self.interval * 2))

    def run(self):
        while not self.stop_event.wait(self.interval):
            phase = self.status()
            if phase is None:
                continue
            try:
                self.emit("relay_watchdog_exit", phase=phase)
            finally:
                self.exit_process(75)
            return
