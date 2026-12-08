"""Administrative read-only catalog and QA refresh. No network enforcement."""
import datetime,json,os,pathlib,sys,tempfile
import catalog,qa_catalog_report,daily_gateway_audit
STATE=pathlib.Path("/var/lib/pureline-cloudflare-catalog")
ROOT=pathlib.Path(__file__).resolve().parent
def atomic_json(path,obj):
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
        p=pathlib.Path(f.name)
        try:
            json.dump(obj,f,ensure_ascii=True,sort_keys=True)
            f.write("\n");f.flush();os.fsync(f.fileno())
            os.replace(p,path)
        finally:
            if p.exists():p.unlink()
def main():
    started=datetime.datetime.now(datetime.timezone.utc).isoformat()
    receipt={"started_at":started,"success":False,"catalog_refreshed":False,"qa_report_refreshed":False,"gateway_audit_refreshed":False,"gateway_audit_success":False}
    try:
        credentials=pathlib.Path(os.environ["CREDENTIALS_DIRECTORY"])
        account=(credentials/"account-id").read_text().strip()
        snapshot=STATE/"cloudflare-applications.json"
        token_tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode="wb",prefix=".cf-token-",delete=False) as tf:
                token_tmp=pathlib.Path(tf.name)
                os.chmod(token_tmp,0o600)
                tf.write((credentials/"cloudflare-token").read_bytes())
            result=catalog.refresh(account,token_tmp,snapshot)
        finally:
            if token_tmp is not None and token_tmp.exists():
                token_tmp.unlink()
        receipt.update({"catalog_refreshed":True,"inventory":result})
        obj,_=catalog.load(snapshot)
        cases=json.loads((ROOT/"qa-cases.json").read_text())
        report=qa_catalog_report.make_report(obj,cases)
        atomic_json(STATE/"qa-catalog-report.json",report)
        receipt.update({"qa_report_refreshed":True,"matched":sum(c["catalog_status"]=="matched" for c in report["cases"]),"native_acceptance_passed":report["native_acceptance_passed"]})
        audit=daily_gateway_audit.run_audit(account,credentials,obj,report)
        atomic_json(STATE/"qa-gateway-report.json",audit)
        receipt.update({"gateway_audit_refreshed":True,"gateway_audit_success":audit["success"],
                        "gateway_audit_count":audit["gateway_catalog"]["exact_id_and_name_matches"],
                        "gateway_audit_inventory_sha256":audit["inventory_sha256"],
                        "success":audit["success"]})
        if not audit["success"]:receipt["error"]="GatewayMetadataMismatch"
    except Exception as exc:
        receipt["error"]=type(exc).__name__
    receipt["finished_at"]=datetime.datetime.now(datetime.timezone.utc).isoformat()
    atomic_json(STATE/"refresh-last.json",receipt)
    print(json.dumps(receipt,ensure_ascii=True),flush=True)
    return 0 if receipt["success"] else 1
if __name__=="__main__":
    raise SystemExit(main())
