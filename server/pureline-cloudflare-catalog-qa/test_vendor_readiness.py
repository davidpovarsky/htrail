import unittest
import catalog
from vendor_readiness import product_support,gateway_status,selected_cases
def expected():return {"id":1,"name":"Example"}
def body(**extra):return {"success":True,"result":[dict(expected(),**extra)]}
class Tests(unittest.TestCase):
 def test_products(self):
  x=product_support(body(supported=["GATEWAY","ACCESS"],ignored="value"),expected())
  self.assertEqual(x,{"name":"Example","supported":["ACCESS","GATEWAY"],"gateway_product_support":True})
 def test_unknown_is_unknown(self):self.assertIsNone(product_support(body(),expected())["gateway_product_support"])
 def test_no_gateway(self):self.assertFalse(product_support(body(supported=["ACCESS"]),expected())["gateway_product_support"])
 def test_wrong_id(self):
  with self.assertRaises(ValueError):product_support({"success":True,"result":[{"id":2,"name":"Example"}]},expected())
 def test_invalid_product(self):
  with self.assertRaises(ValueError):product_support(body(supported=["OTHER"]),expected())
 def test_error(self):
  self.assertEqual(gateway_status(403)["state"],"not_authorized")
  self.assertEqual(gateway_status(503)["state"],"request_failed")
 def test_readable(self):self.assertEqual(gateway_status(200,{"success":True,"result":[{}]})["entries"],1)
 def test_invalid_gateway(self):
  with self.assertRaises(ValueError):gateway_status(200,{"success":False})
 def test_selection(self):
  inv=catalog.collect(lambda _:{"success":True,"result":[expected()],"result_info":{"count":1,"total_count":1}})
  self.assertEqual(selected_cases(inv,[{"app":"Example"}]),[expected()])
  with self.assertRaises(ValueError):selected_cases(inv,[{"app":"Unknown"}])
  with self.assertRaises(ValueError):selected_cases(inv,[{"app":"Example"},{"app":"example"}])
if __name__=="__main__":unittest.main(verbosity=2)
