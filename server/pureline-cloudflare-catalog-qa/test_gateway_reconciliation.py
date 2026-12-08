import unittest
import catalog
from gateway_reconciliation import reconcile,summarize_endpoint,account_preflight

def inventory():
    return catalog.collect(lambda _:{"success":True,"result":[{"id":1,"name":"Example"},{"id":2,"name":"Other"}],"result_info":{"count":2,"total_count":2}})
def gateway(rows=None):
    return {"success":True,"result":rows if rows is not None else [{"id":100,"name":"Category"},{"id":1,"name":"Example","application_type_id":100,"private_field":"discard"},{"id":2,"name":"Other","application_type_id":100}]}
class Tests(unittest.TestCase):
    def test_complete(self):
        r=reconcile(inventory(),gateway(),[{"id":1,"name":"Example"}])
        self.assertEqual((r["application_rows"],r["category_rows"],r["exact_id_and_name_matches"]),(2,1,2))
        self.assertTrue(r["identity_complete"])
        self.assertTrue(r["selected"][0]["catalog_id_matches"])
        self.assertNotIn("private_field",str(r))
        self.assertNotIn("application_type_id",str(r))
    def test_missing(self):
        r=reconcile(inventory(),gateway([{"id":100,"name":"Category"},{"id":1,"name":"Example","application_type_id":100}]),[])
        self.assertFalse(r["identity_complete"])
        self.assertEqual(r["missing_application_count"],1)
    def test_renamed(self):
        r=reconcile(inventory(),gateway([{"id":1,"name":"New","application_type_id":100},{"id":2,"name":"Other","application_type_id":100}]),[])
        self.assertFalse(r["identity_complete"])
        self.assertEqual(r["name_mismatch_count"],1)
        self.assertEqual(r["unresolved_category_reference_count"],1)
    def test_extra(self):
        rows=gateway()["result"]+[{"id":3,"name":"Additional","application_type_id":100}]
        self.assertEqual(reconcile(inventory(),gateway(rows),[])["additional_application_count"],1)
    def test_duplicate_app(self):
        rows=gateway()["result"];rows.append(dict(rows[1]))
        with self.assertRaises(ValueError):reconcile(inventory(),gateway(rows),[])
    def test_duplicate_type(self):
        rows=gateway()["result"];rows.append(dict(rows[0]))
        with self.assertRaises(ValueError):reconcile(inventory(),gateway(rows),[])
    def test_type_ref(self):
        rows=gateway()["result"];rows[1]["application_type_id"]=True
        with self.assertRaises(ValueError):reconcile(inventory(),gateway(rows),[])
    def test_failed_response(self):
        with self.assertRaises(ValueError):reconcile(inventory(),{"success":False},[])
    def test_no_device(self):
        d=summarize_endpoint("registered_devices",200,{"success":True,"result":[]})
        self.assertEqual(d["total_count"],0)
    def test_page_not_total(self):
        d=summarize_endpoint("registered_devices",200,{"success":True,"result":[{"private":"discard"}],"result_info":{"cursor":"hidden"}})
        self.assertTrue(d["has_more"]);self.assertNotIn("total_count",d);self.assertNotIn("hidden",str(d))
    def test_rules_count_only(self):
        d=summarize_endpoint("rules",200,{"success":True,"result":[{"enabled":True,"traffic":"private"},{"enabled":False}]})
        self.assertEqual(d["enabled_count_in_response"],1)
        self.assertNotIn("traffic",str(d))
    def test_denied_not_zero(self):
        d=summarize_endpoint("locations",403,{"success":False})
        self.assertFalse(d["success"]);self.assertNotIn("total_count",d)
    def test_bad_collection(self):
        with self.assertRaises(ValueError):summarize_endpoint("locations",200,{"success":True,"result":{}})
    def test_bad_account(self):
        with self.assertRaises(ValueError):account_preflight(None,"not-account")
if __name__=="__main__":unittest.main(verbosity=2)
