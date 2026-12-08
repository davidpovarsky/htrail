"""Pureline administrative vendor preflight. No policy or traffic mutations."""
import datetime, json, os, pathlib, re, stat, tempfile
import catalog
from gateway_reconciliation import reconcile, account_preflight

ROOT = pathlib.Path("/opt/pureline-cloudflare-catalog")
CONF = pathlib.Path("/etc/pureline-cloudflare-catalog")
STATE = pathlib.Path("/var/lib/private/pureline-cloudflare-catalog")
EVIDENCE = CONF / "vendor-readiness"
PRODUCTS = {"GATEWAY", "ACCESS", "CASB"}

def private_text(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or stat.S_IMODE(st.st_mode) != 0o600 or not 0 < st.st_size <= 4096:
        raise ValueError("credential file permissions")
    return path.read_text(encoding="utf-8-sig").strip()

def product_support(body, expected):
    if not isinstance(body, dict) or body.get("success") is not True:
        raise ValueError("provider response invalid")
    result = body.get("result")
    if not isinstance(result, list) or len(result) != 1:
        raise ValueError("application response ambiguous")
    row = result[0]
    if not isinstance(row, dict) or row.get("id") != expected["id"] or row.get("name") != expected["name"]:
        raise ValueError("application identity mismatch")
    supported = row.get("supported")
    if supported is not None:
        if not isinstance(supported, list) or any(not isinstance(x,str) or x not in PRODUCTS for x in supported):
            raise ValueError("invalid product support")
        supported = sorted(set(supported))
    return {"name": expected["name"], "supported": supported,
            "gateway_product_support": None if supported is None else "GATEWAY" in supported}

def gateway_status(http_status, body=None):
    if http_status in (401,403):
        return {"http": http_status, "state":"not_authorized", "management_readable": False}
    if http_status != 200:
        return {"http": http_status, "state":"request_failed", "management_readable":False}
    if not isinstance(body,dict) or body.get("success") is not True or not isinstance(body.get("result"),list):
        raise ValueError("invalid Gateway API result")
    return {"http":200,"state":"readable","management_readable":True,"entries":len(body["result"])}

def selected_cases(snapshot, cases):
    catalog.validate(snapshot)
    if not isinstance(cases,list) or len(cases)>20:raise ValueError("invalid case selection")
    result=[];seen=set()
    for case in cases:
        name=case.get("app")
        if not isinstance(name,str) or catalog.key(name) in seen:raise ValueError("invalid case")
        seen.add(catalog.key(name))
        rows=catalog.find_name(snapshot,name)["matches"]
        if len(rows)!=1:
            raise ValueError("application selection not unique")
        result.append(rows[0])
    return result

def atomic_report(path, report):
    if path.is_symlink() or not path.parent.is_dir() or path.parent.stat().st_uid!=0 or stat.S_IMODE(path.parent.stat().st_mode)!=0o700:
        raise ValueError("unsafe evidence directory")
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
        p=pathlib.Path(f.name)
        try:
            json.dump(report,f,indent=2,ensure_ascii=True)
            f.write("\n");f.flush();os.fsync(f.fileno())
            os.replace(p,path)
        finally:
            if p.exists():p.unlink()

def probe():
    import httpx
    from cloudflare import Cloudflare, APIStatusError
    account=private_text(CONF/"account-id")
    token=private_text(CONF/"cloudflare-resource-library.token")
    if not re.fullmatch(r"[a-f0-9]{32}",account) or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",token):
        raise ValueError("invalid credential format")
    snapshot, status=catalog.load(STATE/"cloudflare-applications.json")
    rows=selected_cases(snapshot,json.loads((ROOT/"qa-cases.json").read_text()))
    report={"schema":1,"timestamp":datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "inventory_count":status["count"],"inventory_fresh":status["fresh"],
            "scope":"official provider capability and management readiness only",
            "apps":[],"native_acceptance_verified":False,"traffic_enforcement_modified":False}
    with httpx.Client(verify=True,follow_redirects=False,trust_env=False,timeout=6.0) as http:
        with Cloudflare(api_token=token,base_url="https://api.cloudflare.com/client/v4",http_client=http,max_retries=0,timeout=6.0) as c:
            for row in rows:
                raw=c.zero_trust.resource_library.applications.with_raw_response.list(account_id=account,fields="id,name,supported",filter="id:"+str(row["id"]),limit=2)
                result=product_support(raw.http_response.json(),row)
                result["http"]=raw.http_response.status_code
                report["apps"].append(result)
    # The separate optional credential is never used for the catalogue import.
    separate=CONF/"gateway-read.token"
    use_separate=separate.is_file() and separate.stat().st_size>0
    gateway_token=private_text(separate) if use_separate else token
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",gateway_token):
        raise ValueError("invalid Gateway credential format")
    with httpx.Client(verify=True,follow_redirects=False,trust_env=False,timeout=6.0) as http:
        with Cloudflare(api_token=gateway_token,base_url="https://api.cloudflare.com/client/v4",http_client=http,max_retries=0,timeout=6.0) as c:
            try:
                raw=c.zero_trust.gateway.app_types.with_raw_response.list(account_id=account)
                body=raw.http_response.json()
                report["gateway_api"]=gateway_status(raw.http_response.status_code,body)
                if report["gateway_api"]["management_readable"]:
                    report["catalog_reconciliation"]=reconcile(snapshot,body,rows)
            except APIStatusError as exc:
                report["gateway_api"]=gateway_status(exc.status_code)
    report["gateway_api"]["credential_scope"]="separate_read_token" if use_separate else "catalog_token"
    with httpx.Client(verify=True,follow_redirects=False,trust_env=False,timeout=6.0,headers={"Authorization":"Bearer "+gateway_token}) as http:
        report["account_preflight"]=account_preflight(http,account)
    atomic_report(EVIDENCE/"provider-readiness.json",report)
    return report

if __name__=="__main__":
    try:
        print(json.dumps(probe(),ensure_ascii=True))
    except Exception as exc:
        print(json.dumps({"success":False,"error":type(exc).__name__,"previous_receipt_not_replaced":True}))
        raise SystemExit(1)
