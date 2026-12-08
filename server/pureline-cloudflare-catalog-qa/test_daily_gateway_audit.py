import unittest,tempfile,pathlib,os,copy,json
from unittest.mock import patch
import catalog,qa_catalog_report,daily_gateway_audit as d
import scheduled_refresh as s

def inv():
    return catalog.collect(lambda _:{"success":True,"result":[{"id":1,"name":"Example"},{"id":2,"name":"Other"}],"result_info":{"count":2,"total_count":2}})
def body():
    return {"success":True,"result":[{"id":100,"name":"Category"},{"id":1,"name":"Example","application_type_id":100},{"id":2,"name":"Other","application_type_id":100}]}
def cases():
    return [{"app":"Example","status":"native_launch_only","evidence_ref":"fixture"},{"app":"Unknown","status":"not_tested","evidence_ref":None}]
class AuditTests(unittest.TestCase):
    def test_metadata_not_acceptance(self):
        snapshot=inv()
        r=d.make_audit(snapshot,qa_catalog_report.make_report(snapshot,cases()),body())
        self.assertTrue(r["success"])
        self.assertEqual(r["native_acceptance_passed"],0)
        self.assertFalse(r["data_plane_verified"])
        self.assertEqual(r["cases"][0]["qa_status"],"native_launch_only")
        self.assertTrue(r["cases"][0]["gateway_identity_match"])
        self.assertIsNone(r["cases"][1]["gateway_identity_match"])
    def test_drift(self):
        snapshot=inv();b=body();b["result"].pop()
        r=d.make_audit(snapshot,qa_catalog_report.make_report(snapshot,cases()),b)
        self.assertFalse(r["success"])
        self.assertEqual(r["gateway_catalog"]["missing_application_count"],1)
    def test_unresolved_category(self):
        snapshot=inv();b=body();b["result"].pop(0)
        self.assertFalse(d.make_audit(snapshot,qa_catalog_report.make_report(snapshot,cases()),b)["success"])
    def test_snapshot_mismatch(self):
        snapshot=inv();r=qa_catalog_report.make_report(snapshot,cases())
        r["catalog"]["sha256"]="0"*64
        with self.assertRaises(ValueError):d.make_audit(snapshot,r,body())
    def test_auth_error_body(self):
        snapshot=inv()
        with self.assertRaises(ValueError):d.make_audit(snapshot,qa_catalog_report.make_report(snapshot,cases()),{"success":False})
    def test_credential_mode(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/"token";p.write_text("synthetic-fixture-token-1234")
            p.chmod(0o440)
            self.assertEqual(d.read_loaded_token(p),"synthetic-fixture-token-1234")
            p.chmod(0o644)
            with self.assertRaises(ValueError):d.read_loaded_token(p)
    def test_credential_symlink(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/"token";p.write_text("synthetic-fixture-token-1234");p.chmod(0o600)
            q=pathlib.Path(t)/"link";q.symlink_to(p)
            with self.assertRaises(ValueError):d.read_loaded_token(q)
    def run_wrapper(self, mode):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t);cred=root/"credentials";cred.mkdir();state=root/"state";state.mkdir()
            (cred/"account-id").write_text("a"*32)
            (cred/"cloudflare-token").write_bytes(b"synthetic-fixture-token")
            (cred/"cloudflare-token").chmod(0o440)
            (root/"qa-cases.json").write_text(json.dumps(cases()))
            snapshot=inv()
            old=state/"qa-gateway-report.json";old.write_text("previous")
            captured=[]
            def refresh(account,token,path):
                captured.append(token)
                self.assertEqual(token.stat().st_mode&0o777,0o600)
                return catalog.publish(path,snapshot)
            def audit(account,credentials,obj,report):
                if mode=="error":raise RuntimeError("synthetic secret must not appear")
                b=body()
                if mode=="drift":b["result"].pop()
                return d.make_audit(obj,report,b)
            with patch.object(s,"STATE",state),patch.object(s,"ROOT",root),patch.dict(os.environ,{"CREDENTIALS_DIRECTORY":str(cred)}),patch.object(s.catalog,"refresh",side_effect=refresh),patch.object(s.daily_gateway_audit,"run_audit",side_effect=audit):
                rc=s.main()
            self.assertEqual(len(captured),1);self.assertFalse(captured[0].exists())
            r=json.loads((state/"refresh-last.json").read_text())
            self.assertTrue(r["catalog_refreshed"]);self.assertTrue(r["qa_report_refreshed"])
            self.assertTrue((state/"qa-catalog-report.json").exists())
            self.assertEqual(r["success"],mode=="ok");self.assertEqual(rc,0 if mode=="ok" else 1)
            if mode=="error":
                self.assertEqual(old.read_text(),"previous");self.assertFalse(r["gateway_audit_refreshed"])
                self.assertNotIn("synthetic secret",json.dumps(r))
            else:
                self.assertTrue(r["gateway_audit_refreshed"])
                self.assertEqual(json.loads(old.read_text())["success"],mode=="ok")
    def test_success(self):self.run_wrapper("ok")
    def test_failed_gateway_preserves_previous(self):self.run_wrapper("error")
    def test_catalog_drift_explicit(self):self.run_wrapper("drift")
if __name__=="__main__":unittest.main(verbosity=2)
