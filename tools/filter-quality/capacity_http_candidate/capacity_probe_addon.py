"""Use the integrated parent/pool, observing only the two claimed worker slots."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import time

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
from runtime_contract import prepare_runtime
prepare_runtime()
from downstream.pureline_addon_candidate import PurelineVerifiedFilter

PLAN_PATH = Path(os.environ["PURELINE_CAPACITY_PLAN"])
PLAN_SHA = os.environ["PURELINE_CAPACITY_PLAN_SHA256"]
assert hashlib.sha256(PLAN_PATH.read_bytes()).hexdigest() == PLAN_SHA
PLAN = json.loads(PLAN_PATH.read_text())
OUTPUT = Path(PLAN["output"])


class ObservedAddon(PurelineVerifiedFilter):
    def __init__(self):
        super().__init__()
        self._monitor = None
        self._last_snapshot = None

    def worker_command(self):
        original = super().worker_command()
        assert original[-2:] == ["--qualified-prompt-bank", "original"]
        assert self._prompt_bank_selection == PLAN["qualified_prompt_bank"] == "original"
        return [sys.executable, str(PACKAGE / "capacity_http_candidate/audited_worker.py"),
                "--plan", str(PLAN_PATH), "--plan-sha256", PLAN_SHA,
                "--qualified-prompt-bank", self._prompt_bank_selection]

    def snapshot(self, stage):
        value = {"stage": stage, "at": time.time(), "monotonic": time.monotonic(), "proxy_pid": os.getpid(),
                 "active_inspections": len(self.active_inspections), "reserved_images": len(self.reserved_images)}
        if self.pool is not None:
            value.update(closed=self.pool.closed, admitted=self.pool.admitted,
                         metrics=dict(self.pool.metrics), cache_entries=len(self.pool.cache),
                         available=self.pool.available.qsize(),
                         service_limits=self.effective_service_limits(),
                         qualified_prompt_bank=self._prompt_bank_selection,
                         workers=[{"slot": worker.slot, "pid": worker.process.pid if worker.process else None,
                                   "returncode": worker.process.returncode if worker.process else None,
                                   "generation": worker.generation, "spawn_count": worker.spawn_count,
                                   "supports_cancel": worker.supports_cancel,
                                   "active_identity": worker.active_identity} for worker in self.pool.workers])
        comparable = {key: item for key, item in value.items() if key not in ("at", "monotonic")}
        if comparable != self._last_snapshot:
            temporary = OUTPUT / "proxy-state.tmp"
            temporary.write_text(json.dumps(value, indent=2) + "\n")
            temporary.replace(OUTPUT / "proxy-state.json")
            with (OUTPUT / "proxy-events.jsonl").open("a") as stream:
                stream.write(json.dumps(value) + "\n")
            self._last_snapshot = comparable

    async def running(self):
        await super().running()
        assert len(self.pool.workers) == 2 and self.pool.timeout == 18
        assert self.runtime.settings.section("runtime")["cpu_thread_spinning"] is False
        assert self._prompt_bank_selection == "original"
        self.snapshot("ready")
        async def monitor():
            while True:
                await asyncio.sleep(0.02)
                self.snapshot("serving")
        self._monitor = asyncio.create_task(monitor())

    async def done(self):
        if self._monitor is not None:
            self._monitor.cancel()
            await asyncio.gather(self._monitor, return_exceptions=True)
        await super().done()
        self.snapshot("closed")


addons = [ObservedAddon()]
