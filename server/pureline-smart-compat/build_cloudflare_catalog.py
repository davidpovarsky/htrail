"""Build the reviewed Cloudflare "Do Not Inspect" snapshot used by the TLS policy.

Run as root on the filter server, where the read-only Resource Library token is:
    python build_cloudflare_catalog.py > cloudflare-do-not-inspect.json

Only applications reviewed below are exported. Social networks, messengers, photo
storage, shops and general CDNs are left out on purpose: exempting them would let
uninspected images through, and that is the owner's decision, not the catalog's.
Applications Cloudflare adds later are reported on stderr and never added alone.
"""
import datetime
import json
import pathlib
import re
import sys
import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from tls_compatibility import SHARED_DOMAINS, host_name

CONFIG = pathlib.Path("/etc/pureline-cloudflare-catalog")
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
THIRD_PARTY = SHARED_DOMAINS | {
    "adobedtm.com", "cookielaw.org", "ctfassets.net", "demdex.net", "digicert.com",
    "googletagmanager.com", "jsdelivr.net", "unpkg.com",
}
APPLE_MEDIA = re.compile(r"music|podcast|book|itunes|media|video|tv|image|artwork|apps")


def usable(app_id, value):
    host = host_name(value)
    parts = host.split(".")
    if not host or any(".".join(parts[i:]) in THIRD_PARTY for i in range(len(parts))):
        return ""
    if app_id == 657 and (not host.endswith((".apple.com", ".icloud.com")) or APPLE_MEDIA.search(host)):
        return ""
    return host


def collapse(hosts):
    """Drop names already covered by a parent domain of the same application."""
    return sorted(h for h in hosts if not any(h.endswith("." + other) for other in hosts))


def main():
    account = (CONFIG / "account-id").read_text().strip()
    token = (CONFIG / "cloudflare-resource-library.token").read_text().strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/resource-library/applications"
    rows, cursor = {}, None
    with httpx.Client(timeout=20, trust_env=False, headers={"Authorization": "Bearer " + token}) as client:
        for _ in range(40):
            params = {"filter": "source:cloudflare", "limit": 250, "fields": "id,name,hostnames", "order_by": "id:asc"}
            if cursor:
                params["cursor"] = cursor
            response = client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            rows.update((r["id"], r) for r in data["result"])
            cursor = (data.get("result_info") or {}).get("cursor")
            if not cursor:
                break
        else:
            raise RuntimeError("catalog pagination did not finish")
    marked = {i: r for i, r in rows.items() if r["name"].endswith(MARK)}
    missing = REVIEWED - set(marked)
    if missing:
        raise RuntimeError(f"reviewed applications no longer marked: {sorted(missing)}")
    apps = []
    for app_id in sorted(REVIEWED):
        domains = collapse({h for v in marked[app_id].get("hostnames") or [] if (h := usable(app_id, v))})
        if domains:
            apps.append({"id": app_id, "name": marked[app_id]["name"].removesuffix(MARK).strip(), "domains": domains})
    print(json.dumps({"schema": 1, "source": "Cloudflare Resource Library, applications marked Do Not Inspect",
                      "generated": datetime.date.today().isoformat(), "apps": apps}, indent=1))
    print(f"marked={len(marked)} exported={len(apps)} not_reviewed={len(set(marked) - REVIEWED)}", file=sys.stderr)


if __name__ == "__main__":
    main()
