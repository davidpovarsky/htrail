import unittest
import catalog
from qa_catalog_report import make_report

def snapshot():
    return catalog.collect(lambda _:{"success":True,"result":[{"id":1,"name":"Example"},{"id":2,"name":"Ambiguous"},{"id":3,"name":"Ambiguous"}],"result_info":{"count":3,"total_count":3}})

class Tests(unittest.TestCase):
    def test_untested_stays_untested(self):
        r=make_report(snapshot(),[{"app":"Example","status":"not_tested","evidence_ref":None}])
        self.assertEqual(r["cases"][0]["catalog_status"],"matched")
        self.assertEqual(r["native_acceptance_passed"],0)
    def test_launch_not_acceptance(self):
        r=make_report(snapshot(),[{"app":"Example","status":"native_launch_only","evidence_ref":"fixture"}])
        self.assertEqual(r["native_acceptance_passed"],0)
    def test_unknown_and_ambiguous(self):
        r=make_report(snapshot(),[{"app":"Unknown","status":"not_tested","evidence_ref":None},{"app":"Ambiguous","status":"not_tested","evidence_ref":None}])
        self.assertEqual([x["catalog_status"] for x in r["cases"]],["not_found","ambiguous"])
    def test_invalid_state(self):
        with self.assertRaises(ValueError):make_report(snapshot(),[{"app":"Example","status":"allowed","evidence_ref":"fixture"}])
    def test_evidence_required(self):
        with self.assertRaises(ValueError):make_report(snapshot(),[{"app":"Example","status":"native_acceptance_passed","evidence_ref":None}])
    def test_duplicate(self):
        row={"app":"Example","status":"not_tested","evidence_ref":None}
        with self.assertRaises(ValueError):make_report(snapshot(),[row,row])
    def test_extra_field(self):
        with self.assertRaises(ValueError):make_report(snapshot(),[{"app":"Example","status":"not_tested","evidence_ref":None,"other":"not supported"}])
    def test_actual_pass_only(self):
        r=make_report(snapshot(),[{"app":"Example","status":"native_acceptance_passed","evidence_ref":"fixture"}])
        self.assertEqual(r["native_acceptance_passed"],1)
if __name__=="__main__":unittest.main(verbosity=2)
