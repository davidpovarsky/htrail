"""Run in the active release as root: list | approve HOST_OR_DOMAIN | dismiss HOST | withdraw HOST."""
import argparse
from datetime import datetime, UTC
import os
from pathlib import Path
import secrets
import sys

from build_cloudflare_catalog import report, runtime_policy
from refusal_store import directory, read_rows, replace_json, write_private
from tls_compatibility import (APPROVED_PATH, FAILURES_REQUIRED, MAX_APPROVED, approval_problem,
                               host_name, read_approved, read_policy, with_approvals)

HERE = Path(__file__).resolve().parent


def manage(action, host, policy, refused, approved):
    if action != "list":
        if not host or not host.isascii() or not (host := host_name(host)):
            raise ValueError("exact ASCII DNS name required")
    active = runtime_policy(policy) if action in ("list", "approve") else policy
    if action in ("approve", "withdraw"):
        with directory(approved) as folder:
            entries = read_approved(approved, policy if action == "approve" else None)
            if action == "approve":
                problem = approval_problem(with_approvals(active, entries), host)
                if problem:
                    raise ValueError(problem)
                if host in entries:
                    raise ValueError("already approved")
                if len(entries) >= MAX_APPROVED:
                    raise ValueError("approval limit reached")
                # Never reinterpret older exact approvals as permission for a whole company.
                entries[host] = ("family-" if host.count(".") == 1 else "") + secrets.token_hex(16)
            elif entries.pop(host, None) is None:
                raise ValueError("not approved")
            replace_json(folder, approved.name, sorted(entries.items()), 0o644)
        print("approved" if action == "approve" else "withdrawn", host)
        return

    with directory(refused) as folder:
        rows, dirty = read_rows(folder, refused.name, datetime.now(UTC).date(), host_name, FAILURES_REQUIRED)
        if action == "dismiss":
            if rows.pop(host, None) is None:
                raise ValueError("not listed")
            dirty = True
        if dirty:
            write_private(folder, refused.name, rows)
    if action == "dismiss":
        print("dismissed", host)
        return
    entries = read_approved(approved, None)
    conflicts = {h: approval_problem(policy, h) for h in entries if approval_problem(policy, h)}
    policy = active if conflicts else with_approvals(active, entries)
    print("Host  First  Last  Refusals  Devices  Kind  Status")
    for name in sorted(rows.keys() | entries.keys()):
        row = rows.get(name)
        values = [row[key] for key in ("first", "last", "count", "devices", "kind")] if row else ["-"] * 5
        available = "pending" if len(entries) < MAX_APPROVED else "approval limit reached"
        status = "approved" if name in entries else approval_problem(policy, name) or available
        if name in entries and entries[name].startswith("family-"):
            status = "approved family"
        if conflicts and name in entries:
            status = "inactive - " + conflicts.get(name, "conflicting approval elsewhere")
        print(name, *values, status, sep="  ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    for action in ("approve", "dismiss", "withdraw"):
        commands.add_parser(action).add_argument("host")
    if any(not arg.isprintable() for arg in sys.argv[1:]):
        parser.error("invalid command or address")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("run as root")
    refused = Path(os.environ.get("PURELINE_REFUSED_ADDRESSES_PATH") or
                   HERE.parent.parent / "tls-state" / "refused.json")
    policy = read_policy(HERE / "tls-compatibility.json", root_owned=True,
                         catalog=HERE / "cloudflare-do-not-inspect.json", apps=HERE / "unfiltered-apps.json")
    if args.action == "list":
        report()
    manage(args.action, getattr(args, "host", None), policy, refused, APPROVED_PATH)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, RecursionError) as error:
        raise SystemExit(ascii(str(error))[1:-1]) from None
