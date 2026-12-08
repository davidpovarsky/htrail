import unittest,tempfile,pathlib,copy,datetime as dt,json
import catalog as c

def page(rows,total,cursor=None):
    return {"success":True,"result":rows,"result_info":{"count":len(rows),"total_count":total,"cursor":cursor}}

class Tests(unittest.TestCase):
    def setUp(self):
        self.a={"id":1,"name":"Example"}
        self.b={"id":2,"name":"Example Two"}
    def complete(self):
        return c.collect(lambda cursor:page([self.a],2,"next") if cursor is None else page([self.b],2))
    def test_pages(self):
        o=self.complete();self.assertEqual(o["count"],2);self.assertEqual(o["pages"],2);self.assertTrue(c.validate(o)["fresh"])
    def test_metadata_projection(self):
        a=dict(self.a,ignored_field="ignore")
        o=c.collect(lambda _:page([a],1));self.assertEqual(o["applications"],[self.a])
    def test_duplicate(self):
        with self.assertRaises(ValueError):c.collect(lambda cursor:page([self.a],2,"next") if cursor is None else page([self.a],2))
    def test_incomplete(self):
        with self.assertRaises(ValueError):c.collect(lambda _:page([self.a],2))
    def test_changed_total(self):
        with self.assertRaises(ValueError):c.collect(lambda cursor:page([self.a],2,"next") if cursor is None else page([self.b],3))
    def test_repeated_cursor(self):
        with self.assertRaises(ValueError):c.collect(lambda cursor:page([self.a],3,"next") if cursor is None else page([self.b],3,"next"))
    def test_error_response(self):
        with self.assertRaises(ValueError):c.collect(lambda _:{"success":False})
    def test_invalid_id(self):
        with self.assertRaises(ValueError):c.collect(lambda _:page([{"id":True,"name":"Example"}],1))
    def test_invalid_name(self):
        with self.assertRaises(ValueError):c.collect(lambda _:page([{"id":1,"name":"bad\nname"}],1))
    def test_lookup(self):
        o=self.complete();self.assertEqual(c.find_name(o,"example")["matches"],[self.a]);self.assertEqual(c.find_name(o,"exam")["matches"],[])
    def test_tampered(self):
        o=self.complete();o["applications"][0]["name"]="Different"
        with self.assertRaises(ValueError):c.validate(o)
    def test_extra_field(self):
        o=self.complete();o["applications"][0]["untrusted"]="extra"
        with self.assertRaises(ValueError):c.validate(o)
    def test_freshness(self):
        o=self.complete();self.assertFalse(c.validate(o,at=c.now()+dt.timedelta(days=8))["fresh"])
        with self.assertRaises(ValueError):c.validate(o,at=c.now()-dt.timedelta(hours=1))
    def test_atomic_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"catalog.json";o=self.complete();c.publish(p,o);before=p.read_bytes();self.assertEqual(c.load(p)[0],o)
            bad=copy.deepcopy(o);bad["count"]=3
            with self.assertRaises(ValueError):c.publish(p,bad)
            self.assertEqual(before,p.read_bytes())
    def test_no_policy_output(self):
        o=self.complete();self.assertEqual(set(o["applications"][0]),{"id","name"})

if __name__=="__main__":unittest.main(verbosity=2)
