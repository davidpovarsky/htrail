"""Host-pressure guard and strict ownership checks for the isolated lab only.

This module starts no service. A supervisor may stop only a uniquely attested
transient lab unit; it cannot target production or an unrelated host process.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import re
import subprocess
import time

LAB_ROOTS = {
    "/mnt/development/projects/pureline-acceptance-lab-20261128": 18720,
    "/mnt/development/projects/pureline-throughput-lab-20261128": 18820,
}
UNIT_FIELDS = ("MainPID", "ActiveState", "SubState", "LoadState", "Result", "ExecMainStatus",
               "MemoryCurrent", "MemoryPeak", "MemoryHigh", "MemoryMax", "NRestarts",
               "CPUUsageNSec", "TasksCurrent", "ControlGroup", "FragmentPath")
TOPOLOGIES = {"legacy-system-slice": "/system.slice",
              "validation-v1": "/pureline.slice/pureline-validation.slice"}


def expected_group(unit: str, topology: str) -> str:
    if (topology not in TOPOLOGIES or
            not re.fullmatch(r"pureline-acceptance-[a-z0-9-]{1,60}\.service", unit)):
        raise ValueError("non-lab-topology-or-unit-refused")
    return TOPOLOGIES[topology] + "/" + unit


def parse_host_memory(meminfo: str, pressure: str, *, monotonic: float) -> dict:
    values = {}
    for line in meminfo.splitlines():
        fields = line.split()
        if fields and fields[0] in {"MemTotal:", "MemAvailable:", "SwapTotal:", "SwapFree:"}:
            if len(fields) != 3 or fields[2] != "kB" or not fields[1].isdigit():
                raise ValueError("invalid-host-memory-field")
            key = fields[0][:-1]
            if key in values:
                raise ValueError("duplicate-host-memory-field")
            values[key] = int(fields[1]) * 1024
    if set(values) != {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
        raise ValueError("missing-host-memory-field")
    if not (0 < values["MemTotal"] and values["MemAvailable"] <= values["MemTotal"]
            and values["SwapFree"] <= values["SwapTotal"]):
        raise ValueError("inconsistent-host-memory-field")
    psi = {}
    for line in pressure.splitlines():
        fields = line.split()
        if not fields or fields[0] not in {"some", "full"} or fields[0] in psi:
            raise ValueError("invalid-memory-pressure-line")
        row = {}
        for field in fields[1:]:
            key, value = field.split("=", 1)
            if key in row or key not in {"avg10", "avg60", "avg300", "total"}:
                raise ValueError("invalid-memory-pressure-field")
            if key == "total":
                if not value.isdigit():
                    raise ValueError("invalid-memory-pressure-total")
                row[key] = int(value)
            else:
                number = float(value)
                if not math.isfinite(number) or not 0 <= number <= 100:
                    raise ValueError("invalid-memory-pressure-average")
                row[key] = number
        if set(row) != {"avg10", "avg60", "avg300", "total"}:
            raise ValueError("missing-memory-pressure-field")
        psi[fields[0]] = row
    if set(psi) != {"some", "full"} or not math.isfinite(monotonic) or monotonic < 0:
        raise ValueError("missing-memory-pressure-line")
    return {"monotonic": monotonic, "mem_available_bytes": values["MemAvailable"],
            "mem_total_bytes": values["MemTotal"], "swap_total_bytes": values["SwapTotal"],
            "swap_used_bytes": values["SwapTotal"] - values["SwapFree"], "memory_psi": psi}


def host_snapshot(proc: Path = Path("/proc")) -> dict:
    return parse_host_memory((proc / "meminfo").read_text(),
                             (proc / "pressure/memory").read_text(), monotonic=time.monotonic())


@dataclass(frozen=True)
class GuardPolicy:
    minimum_available_bytes: int = 1536 * 1024**2
    full_avg10_percent: float = 10.0
    full_sustained_seconds: float = 10.0
    maximum_sample_gap_seconds: float = 5.0


class HostGuard:
    def __init__(self, policy: GuardPolicy = GuardPolicy()):
        self.policy = policy
        self.full_since = None
        self.previous = None
        self.reason = None

    def evaluate(self, sample: dict) -> str | None:
        """An abort is sticky; later free memory never erases failed evidence."""
        if self.reason:
            return self.reason
        now = sample["monotonic"]
        if self.previous is not None and not 0 <= now - self.previous <= self.policy.maximum_sample_gap_seconds:
            self.reason = "host-sampling-gap"
        self.previous = now
        if sample["mem_available_bytes"] < self.policy.minimum_available_bytes:
            self.reason = "host-memory-available-below-bound"
        if sample["memory_psi"]["full"]["avg10"] >= self.policy.full_avg10_percent:
            if self.full_since is None:
                self.full_since = now
            if now - self.full_since >= self.policy.full_sustained_seconds:
                self.reason = "host-memory-pressure-sustained"
        else:
            self.full_since = None
        return self.reason


def validate_phase(phase: dict, *, expected_manifest: str, expected_source: str) -> tuple[Path, str]:
    if not re.fullmatch(r"[a-f0-9]{64}", expected_manifest) or not re.fullmatch(r"[a-f0-9]{40}", expected_source):
        raise ValueError("explicit-source-and-manifest-required")
    generation = phase.get("generation", "")
    if not isinstance(generation, str) or not re.fullmatch(r"[a-z0-9-]{1,60}", generation):
        raise ValueError("invalid-phase-generation")
    path = Path(phase.get("phase", ""))
    lab = path.parent.parent
    unit = "pureline-acceptance-" + generation + ".service"
    if (str(lab) not in LAB_ROOTS or path != lab / "phases" / generation or
            path.is_symlink() or phase.get("runtime") != str(path / "runtime") or
            phase.get("unit") != unit or phase.get("base_port") != LAB_ROOTS[str(lab)] or
            phase.get("kind") != "candidate" or phase.get("http3_mode") != "tcp" or
            phase.get("runtime_manifest") != expected_manifest or phase.get("source") != expected_source):
        raise ValueError("phase-ownership-mismatch")
    return path, unit


def process_start_ticks(pid: int, proc: Path = Path("/proc")) -> int:
    if type(pid) is not int or pid <= 0:
        raise ValueError("invalid-main-pid")
    fields = (proc / str(pid) / "stat").read_text().rsplit(") ", 1)[1].split()
    return int(fields[19])  # Field22, following the potentially spaced comm field.


def unit_snapshot(unit: str, *, topology="legacy-system-slice", invoke=subprocess.run,
                  cgroup_root: Path = Path("/sys/fs/cgroup")) -> dict:
    expected = expected_group(unit, topology)
    completed = invoke(["systemctl", "show", unit, "--property=" + ",".join(UNIT_FIELDS)],
                       capture_output=True, text=True, check=True, timeout=5)
    values = dict(line.split("=", 1) for line in completed.stdout.splitlines() if "=" in line)
    group = values.get("ControlGroup", "")
    if group and group != expected:
        raise ValueError("non-lab-cgroup-refused")
    if group:
        directory = cgroup_root / group.lstrip("/")
        for name in ("memory.events", "cpu.stat", "pids.current"):
            path = directory / name
            if path.exists():
                values[name] = path.read_text().strip()
    return values


@dataclass(frozen=True)
class OwnedUnit:
    name: str
    pid: int
    start_ticks: int
    topology: str = "legacy-system-slice"

    def verify_running(self, state: dict, *, start_ticks=process_start_ticks):
        if (state.get("ActiveState") != "active" or int(state.get("MainPID", "0")) != self.pid
                or start_ticks(self.pid) != self.start_ticks
                or state.get("FragmentPath") != "/run/systemd/transient/" + self.name
                or state.get("ControlGroup") != expected_group(self.name, self.topology)):
            raise ValueError("owned-unit-running-identity-changed")
        return True

    def verify_after_stop(self, state: dict):
        if (state.get("ActiveState") not in {"inactive", "failed"} or state.get("MainPID") != "0"
                or state.get("ControlGroup", "") not in {"", expected_group(self.name, self.topology)}):
            raise ValueError("owned-unit-post-stop-state-changed")
        return True

    @classmethod
    def capture(cls, phase: dict, expected_manifest: str, expected_source: str, *,
                topology="legacy-system-slice", snapshot=None, start_ticks=process_start_ticks):
        _, unit = validate_phase(phase, expected_manifest=expected_manifest, expected_source=expected_source)
        if topology == "validation-v1" and phase.get("guard_topology") != topology:
            raise ValueError("explicit-admitted-phase-topology-required")
        snapshot = snapshot or (lambda name: unit_snapshot(name, topology=topology))
        state = snapshot(unit)
        pid = int(state.get("MainPID", "0"))
        if (state.get("ActiveState") != "active" or pid <= 0 or
                state.get("FragmentPath") != "/run/systemd/transient/" + unit or
                state.get("ControlGroup") != expected_group(unit, topology)):
            raise ValueError("active-owned-transient-unit-required")
        return cls(unit, pid, start_ticks(pid), topology)

    def stop(self, *, snapshot=None, start_ticks=process_start_ticks, invoke=subprocess.run) -> dict:
        """Refuse PID reuse/replacement. Never fall back to a process-name kill."""
        expected = expected_group(self.name, self.topology)
        snapshot = snapshot or (lambda name: unit_snapshot(name, topology=self.topology))
        before = snapshot(self.name)
        if before.get("ActiveState") == "inactive" and int(before.get("MainPID", "0")) == 0:
            return {"already_inactive": True, "before": before, "stop_requested": False}
        if (int(before.get("MainPID", "0")) != self.pid or start_ticks(self.pid) != self.start_ticks or
                before.get("FragmentPath") != "/run/systemd/transient/" + self.name or
                before.get("ControlGroup") != expected):
            raise ValueError("owned-unit-changed-refusing-stop")
        invoke(["systemctl", "stop", self.name], capture_output=True, text=True, check=True, timeout=30)
        after = snapshot(self.name)
        if after.get("ActiveState") not in {"inactive", "failed"} or int(after.get("MainPID", "0")):
            raise RuntimeError("owned-unit-stop-incomplete")
        return {"stop_requested": True, "before": before, "after": after}

