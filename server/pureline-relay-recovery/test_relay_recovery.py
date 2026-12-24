import subprocess,sys,time,types,unittest
from pathlib import Path
from relay_recovery import direct_with_deadline,RemoteDeadlineExceeded,HardDeadlineWatchdog,watchdog_status

class Tests(unittest.TestCase):
 def test_success_once(self):
  c=[1.];calls=[]
  def remote(x):calls.append(x);c[0]+=1;return "ok"
  self.assertEqual(direct_with_deadline(remote,("fixture",),22,clock=lambda:c[0]),"ok")
  self.assertEqual(calls,["fixture"])
 def test_expired_not_sent(self):
  calls=[]
  with self.assertRaises(RemoteDeadlineExceeded):direct_with_deadline(calls.append,("fixture",),22,clock=lambda:22)
  self.assertFalse(calls)
 def test_late_result_never_accepted(self):
  c=[1.];calls=[]
  def remote():calls.append(1);c[0]=23;return "late"
  with self.assertRaises(RemoteDeadlineExceeded):direct_with_deadline(remote,(),22,clock=lambda:c[0])
  self.assertEqual(calls,[1])
 def test_remote_error_not_retried(self):
  calls=[]
  def remote():calls.append(1);raise OSError("fixture")
  with self.assertRaises(OSError):direct_with_deadline(remote,(),22,clock=lambda:1)
  self.assertEqual(calls,[1])
 def test_watchdog_startup(self):
  self.assertIsNone(watchdog_status(None,10,clock=lambda:137))
  self.assertEqual(watchdog_status(None,10,clock=lambda:138),"startup_stalled")
 def test_watchdog_worker(self):
  live=types.SimpleNamespace(is_alive=lambda:True)
  dead=types.SimpleNamespace(is_alive=lambda:False)
  self.assertIsNone(watchdog_status(types.SimpleNamespace(thread=live,last_start=0),1,clock=lambda:999))
  self.assertIsNone(watchdog_status(types.SimpleNamespace(thread=live,last_start=10),1,clock=lambda:45))
  self.assertEqual(watchdog_status(types.SimpleNamespace(thread=live,last_start=10),1,clock=lambda:46),"rpc_stalled")
  self.assertEqual(watchdog_status(types.SimpleNamespace(thread=dead,last_start=0),1,clock=lambda:1),"batch_worker_stopped")
 def test_healthy_watchdog(self):
  exits=[];w=HardDeadlineWatchdog(lambda:None,emit=lambda *a,**k:None,interval=.01,exit_process=exits.append)
  w.start();time.sleep(.05);w.stop();self.assertFalse(exits);self.assertFalse(w.thread.is_alive())
 def test_wedged_remote_process_exit(self):
  code="from relay_recovery import HardDeadlineWatchdog,direct_with_deadline; import time; s=time.monotonic(); w=HardDeadlineWatchdog(lambda:'rpc_stalled' if time.monotonic()-s>.1 else None,emit=lambda *a,**k:None,interval=.02); w.start(); direct_with_deadline(lambda:time.sleep(5),(),s+1)"
  p=subprocess.run([sys.executable,"-B","-c",code],cwd=Path(__file__).parent,capture_output=True,timeout=2)
  self.assertEqual(p.returncode,75)

if __name__=="__main__":unittest.main(verbosity=2)
