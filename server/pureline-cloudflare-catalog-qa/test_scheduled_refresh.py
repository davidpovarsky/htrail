import unittest, tempfile, pathlib, json, os, stat
from unittest.mock import patch
import scheduled_refresh as s

class TestService(unittest.TestCase):
    def run_case(self, should_fail):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t)
            cred=root/"credentials";cred.mkdir()
            (cred/"account-id").write_text("a"*32)
            (cred/"cloudflare-token").write_bytes(b"synthetic-fixture-not-a-real-token")
            (cred/"cloudflare-token").chmod(0o440)
            state=root/"state";state.mkdir()
            (root/"qa-cases.json").write_text("[]")
            seen=[]
            def refresh(account,path,snapshot):
                seen.append(path)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
                self.assertEqual(path.read_bytes(),b"synthetic-fixture-not-a-real-token")
                if should_fail:raise ValueError("synthetic failure")
                return {"count":1}
            with patch.object(s,"STATE",state), patch.object(s,"ROOT",root), patch.dict(os.environ,{"CREDENTIALS_DIRECTORY":str(cred)}), patch.object(s.catalog,"refresh",side_effect=refresh), patch.object(s.catalog,"load",return_value=({},{})), patch.object(s.qa_catalog_report,"make_report",return_value={"cases":[],"native_acceptance_passed":0}), patch.object(s.daily_gateway_audit,"run_audit",return_value={"success":True,"gateway_catalog":{"exact_id_and_name_matches":1},"inventory_sha256":"fixture"}):
                rc=s.main()
            self.assertEqual(len(seen),1)
            self.assertFalse(seen[0].exists())
            self.assertEqual(rc,1 if should_fail else 0)
            receipt=json.loads((state/"refresh-last.json").read_text())
            self.assertEqual(receipt["success"],not should_fail)
            self.assertNotIn("synthetic-fixture",json.dumps(receipt))
            self.assertEqual(stat.S_IMODE((cred/"cloudflare-token").stat().st_mode),0o440)
    def test_success_cleanup(self):self.run_case(False)
    def test_failure_cleanup(self):self.run_case(True)

if __name__=="__main__":unittest.main()
