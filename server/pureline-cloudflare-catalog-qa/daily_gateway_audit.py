"""Daily read-only vendor metadata audit for operator-selected Pureline QA cases.
Not a traffic classifier, an allowlist, or a TLS policy source.
"""
import datetime, pathlib, re, stat
import catalog
import gateway_reconciliation

def make_audit(snapshot, base_report, gateway_body):
    status=catalog.validate(snapshot)
    if base_report["catalog"]["sha256"]!=status["sha256"]:
        raise ValueError("QA snapshot identity mismatch")
    selected=[]
    for case in base_report["cases"]:
        matches=case["catalog_matches"]
        if case["catalog_status"]=="matched":
            if len(matches)!=1:raise ValueError("invalid selected case")
            selected.append(matches[0])
    mapping=gateway_reconciliation.reconcile(snapshot,gateway_body,selected)
    by_name={x["name"]:x["catalog_id_matches"] for x in mapping["selected"]}
    cases=[]
    for case in base_report["cases"]:
        match=case["catalog_matches"]
        verified=by_name.get(match[0]["name"]) if case["catalog_status"]=="matched" else None
        cases.append({"app":case["app"],"catalog_status":case["catalog_status"],
                      "gateway_identity_match":verified,
                      "qa_status":case["qa_status"],"evidence_ref":case["evidence_ref"]})
    ok=bool(mapping["identity_complete"] and mapping["inventory_fresh"] and
            mapping["unresolved_category_reference_count"]==0)
    return {"schema":1,"checked_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "success":ok,"inventory_sha256":status["sha256"],"inventory_count":status["count"],
            "gateway_catalog":mapping,"cases":cases,
            "native_acceptance_passed":base_report["native_acceptance_passed"],
            "data_plane_verified":False,"traffic_enforcement_modified":False,
            "scope":"official metadata reconciliation and operator-declared QA only"}

def read_loaded_token(path):
    p=pathlib.Path(path)
    s=p.lstat()
    # systemd LoadCredential exposes a private read-only file, often 0440.
    # This file lives in the service's credential directory, not the source store.
    if not stat.S_ISREG(s.st_mode) or s.st_mode&0o007 or s.st_mode&0o022 or not 0<s.st_size<=4096:
        raise ValueError("invalid loaded credential")
    value=p.read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",value):
        raise ValueError("invalid loaded credential format")
    return value

def run_audit(account, credentials, snapshot, base_report):
    if not re.fullmatch(r"[a-f0-9]{32}",account):
        raise ValueError("invalid account id")
    token=read_loaded_token(pathlib.Path(credentials)/"gateway-token")
    import httpx
    from cloudflare import Cloudflare
    with httpx.Client(verify=True,follow_redirects=False,trust_env=False,timeout=8.0) as http:
        with Cloudflare(api_token=token,base_url="https://api.cloudflare.com/client/v4",
                        http_client=http,max_retries=1,timeout=8.0) as client:
            raw=client.zero_trust.gateway.app_types.with_raw_response.list(account_id=account)
            if raw.http_response.status_code!=200:
                raise ValueError("Gateway response failed")
            return make_audit(snapshot,base_report,raw.http_response.json())
