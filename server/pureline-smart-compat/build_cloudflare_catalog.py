"""Root-only daily Cloudflare refresh. The proxy reads only the public output."""
import datetime
from dataclasses import replace
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode

from refusal_store import directory, replace_json
from tls_compatibility import (APPLE_DOMAINS, MAX_HOSTS, extension_problem, host_name,
                               read_json, read_policy)

HERE = Path(__file__).resolve().parent
CONFIG = Path("/etc/pureline-cloudflare-catalog")
RUNTIME = Path("/var/lib/pureline-catalog/hosts.json")
STATUS = "status.json"
MAX_ANSWER = 16 * 1024 * 1024
MARK = "(Do Not Inspect)"
REVIEWED = {
    # Assistants, work and meeting tools
    1862, 649, 651, 665, 667, 672, 681, 698, 710, 3111, 3114,
    # Sign-in and device security
    648, 683, 735, 1322,
    # Banks and payments
    685, 697, 702, 706, 742, 778, 779, 780, 781, 782, 783, 784, 785, 786, 787, 788,
    789, 790, 791, 792, 793, 794, 795, 796, 797, 798, 1914, 2378, 2421,
    # Travel, delivery, car and home devices
    650, 654, 655, 682, 694, 699, 756, 762, 763, 821, 1073,
    # Apple system services (filtered further below)
    657,
}
# Existing individual endpoints remain reviewed, but these apps do not get new exceptions.
NO_EXPANSION = {654, 655, 682, 694, 762, 763, 1073}


def usable(app_id, value):
    host = host_name(value)
    if (app_id not in REVIEWED or app_id in NO_EXPANSION or not host or extension_problem(host)
            or app_id == 657 and not any(host.endswith("." + d) for d in APPLE_DOMAINS)):
        return ""
    return host


def baseline(policy):
    return {(app, h) for app, domains in policy.catalog.items() for h in domains if usable(app, h)}


def checked_rows(data):
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("invalid catalog")
    rows = data["hosts"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_HOSTS:
        raise ValueError("invalid catalog size")
    result = set()
    for app, host in rows:
        if type(app) is not int or not host or usable(app, host) != host or (app, host) in result:
            raise ValueError("invalid catalog entry")
        result.add((app, host))
    return result


def runtime_changes(policy, rows):
    shipped = baseline(policy)
    # Keep curated rules and app references intact when a catalog endpoint disappears.
    removed = {h for _, h in shipped - rows if h in policy.catalog_only} - {h for _, h in rows}
    additions = {}
    for app, host in rows - shipped:
        if host in policy.stream_hosts or policy.match(host)[1] is not None:
            continue
        owners = {policy.owners["*." + d] for d in policy.catalog[app] if "*." + d in policy.owners}
        if app == 821:
            owners.discard("uber-eats")
        if len(owners) > 1:
            continue
        owner = {657: "apple", 683: "okta", 735: "duo", 742: "stripe"}.get(app, next(iter(owners), None))
        if host in additions and additions[host] != owner:
            raise ValueError("ambiguous catalog entry")
        additions[host] = owner
    return additions, removed


def runtime_policy(policy, path=RUNTIME):
    try:
        additions, removed = runtime_changes(policy, checked_rows(read_json(path, root_owned=True)))
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        return policy
    return replace(policy, additions=additions, suffixes={**policy.suffixes, **dict.fromkeys(removed, "inspect")})


def fetch():
    account = (CONFIG / "account-id").read_text().strip()
    token = (CONFIG / "cloudflare-resource-library.token").read_text().strip()
    if not re.fullmatch("[a-fA-F0-9]{32}", account) or not token:
        raise ValueError("missing configuration")
    # A fixed HTTPS origin with no redirects keeps credentials off third-party connections.
    conn = HTTPSConnection("api.cloudflare.com", timeout=20)
    try:
        remaining = MAX_ANSWER
        params = {"filter": "source:cloudflare", "limit": 250, "fields": "id,name,hostnames", "order_by": "id:asc"}
        for _ in range(40):
            path = f"/client/v4/accounts/{account}/resource-library/applications?" + urlencode(params)
            conn.request("GET", path, headers={"Authorization": "Bearer " + token})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("catalog unavailable")
            raw = response.read(remaining + 1)
            remaining -= len(raw)
            if remaining < 0:
                raise ValueError("oversized answer")
            data = json.loads(raw)
            if data.get("success") is not True or not isinstance(data.get("result"), list):
                raise ValueError("invalid response")
            yield from data["result"]
            cursor = (data.get("result_info") or {}).get("cursor")
            if not cursor:
                return
            if not isinstance(cursor, str) or len(cursor) > 2048:
                raise ValueError("invalid cursor")
            params["cursor"] = cursor
        raise ValueError("incomplete catalog")
    finally:
        conn.close()


def candidate(policy, source, unknown):
    seen, hosts = set(), set()
    for row in source:
        app, name = row["id"], row["name"]
        if type(app) is not int or not 0 < app < 2**63 or app in seen or not isinstance(name, str):
            raise ValueError("invalid application")
        seen.add(app)
        if not name.endswith(MARK):
            if app in REVIEWED:
                raise ValueError("application no longer marked")
            continue
        if app not in REVIEWED:
            if len(unknown) >= 512:
                raise ValueError("oversized app list")
            label = name.removesuffix(MARK).strip()[:96]
            unknown.append([app, re.sub(r"[^ -~]", "?", label)])
            continue
        values = row["hostnames"]
        if not isinstance(values, list) or not values:
            raise ValueError("invalid hostnames")
        for value in values:
            if not host_name(value):
                raise ValueError("invalid hostname")
            host = usable(app, value)
            # The published snapshot already collapsed children of reviewed suffixes.
            if host and not any(host.endswith("." + d) for d in policy.catalog[app]):
                hosts.add((app, host))
    if not REVIEWED <= seen or not 1 <= len(hosts) <= MAX_HOSTS:
        raise ValueError("incomplete answer")
    return hosts


def refresh(policy, path=RUNTIME):
    status = {"date": datetime.date.today().isoformat(), "result": "invalid or unavailable answer", "unreviewed": []}
    try:
        current = checked_rows(read_json(path, root_owned=True))
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        current = baseline(policy)
    try:
        hosts = candidate(policy, fetch(), status["unreviewed"])
        if {app for app, _ in current} - {app for app, _ in hosts}:
            raise ValueError("missing reviewed application")
        before, after = ({h for _, h in rows} for rows in (current, hosts))
        if len(before - after) * 3 > len(before):
            status["result"] = "more than one third removed"
        elif len(after - before) > 100:
            status["result"] = "more than 100 new hosts"
        else:
            runtime_changes(policy, hosts)
            with directory(path) as folder:
                replace_json(folder, path.name, {"schema": 1, "hosts": sorted(hosts)}, 0o644)
            status["result"] = "ok"
    except Exception:
        # Never expose API responses, exception strings or request headers.
        pass
    with directory(path) as folder:
        replace_json(folder, STATUS, status)
    return status["result"] == "ok"


def report(path=RUNTIME):
    try:
        status = read_json(path.with_name(STATUS), root_owned=True)
        print("Cloudflare", ascii(status["date"]), ascii(status["result"]))
        for app, name in status["unreviewed"]:
            print("unreviewed", ascii(app), ascii(name))
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        print("Cloudflare refresh status unavailable")


if __name__ == "__main__":
    if os.geteuid() != 0:
        raise SystemExit("run as root")
    policy = read_policy(HERE / "tls-compatibility.json", root_owned=True,
                         catalog=HERE / "cloudflare-do-not-inspect.json", apps=HERE / "unfiltered-apps.json")
    try:
        success = refresh(policy)
    except Exception:
        success = False
    if not success:
        raise SystemExit("catalog refresh failed")
