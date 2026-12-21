import pathlib,json,subprocess,hashlib,tarfile,os,datetime,shutil,re,time
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def free():return shutil.disk_usage("/System/Volumes/Data").free
def atomic(p,value):p.write_text(json.dumps(value,indent=2)+"\n")
def unpack(archive,destination,expected):
 assert sha(archive)==expected,"archive identity"
 with tarfile.open(archive) as tar:
  members=tar.getmembers()
  assert all(m.isfile() and not pathlib.PurePosixPath(m.name).is_absolute() and ".." not in pathlib.PurePosixPath(m.name).parts for m in members),"unsafe archive"
  assert sum(m.size for m in members)<3*1024*1024,"source bound"
  tar.extractall(destination)
def run_owned(command,log,seconds,receipt,key,cwd):
 with log.open("x") as output:
  p=subprocess.Popen(command,cwd=cwd,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
  receipt[key]={"command":command,"pid":p.pid,"started_at":now()}
  atomic(phase/"receipt.json",receipt)
  try:rc=p.wait(timeout=seconds)
  except subprocess.TimeoutExpired:
   import signal
   os.killpg(p.pid,signal.SIGTERM)
   try:p.wait(timeout=5)
   except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
   receipt[key]["timeout"]=True;rc=p.returncode
  receipt[key].update({"returncode":rc,"ended_at":now()})
 return rc

root=pathlib.Path("/Users/m1/builds/pureline-local-response-safety-20261129-d2f58ca")
phase=root/"prefix-attempt03-20261130"
phase.mkdir(exist_ok=False)
receipt={"schema":1,"source_commit":"a8013c15ed44224844f920f1894e195d36dc02ab","started_at":now(),"model_calls":0,"public_requests":0,"complete":False,"passed":False,"free_before":free(),"estimated_incremental_bytes":536870912,"os_margin_bytes":2147483648,"custom_workflow_reason":"Retained exact-source SwiftPM lab; mac-storage build wraps Xcode project actions"}
try:
 assert free()>receipt["estimated_incremental_bytes"]+receipt["os_margin_bytes"],"measured storage shortfall"
 old=json.loads((root/"prefix-attempt02-20261130/source-inventory.json").read_text())
 drifts=[x["staged"] for x in old["production_source_files"] if sha(root/"source"/x["staged"])!=x["sha256"]]
 assert not drifts,"unowned staged source drift: "+str(drifts)
 shutil.copyfile(root/"source/Package.swift",phase/"previous-Package.swift")
 unpack(root/"prefix-stage-20261130-v2.tar.gz",root/"source","da3a55310e8c9e5805f218e1bfb9b32c3bdeba74e50e489805bbbce44a7c5afb")
 plan=json.loads((root/"source/source-inventory.json").read_text())
 assert all(sha(root/"source"/x["staged"])==x["sha256"] for x in plan["production_source_files"])
 shutil.copyfile(root/"source/source-inventory.json",phase/"source-inventory.json")
 receipt["source_inventory_sha256"]=sha(phase/"source-inventory.json")
 storage=subprocess.run(["/Users/m1/.local/bin/mac-storage","plan","--workspace",str(root),"--project","pureline","--profile","macOS-Debug-response-safety","--dependency-file",str(root/"source/Package.swift"),"--dependency-file",str(root/"source/Package.resolved")],capture_output=True,text=True,timeout=40)
 (phase/"storage-plan.json").write_text(storage.stdout);assert storage.returncode==0,storage.stderr
 cmd=["xcrun","swift","test","--package-path",str(root/"source"),"--scratch-path",str(root/"build"),"--disable-automatic-resolution","--disable-dependency-cache","--skip-update","--jobs",str(os.cpu_count()),"--filter","ResponseSafetyTests|RequiredImagePrefixTests"]
 rc=run_owned(cmd,phase/"build-test.log",180,receipt,"build_test",root)
 log=(phase/"build-test.log").read_text()
 receipt["individual_tests"]=[]
 for line in log.splitlines():
  if line.startswith("Test Case '-[") and ("' passed (" in line or "' failed (" in line):
   receipt["individual_tests"].append({"name":line.split("'-[",1)[1].split("]'",1)[0],"outcome":"passed" if "' passed (" in line else "failed"})
 receipt["distinct_tests"]=len({x["name"] for x in receipt["individual_tests"]})
 receipt["test_summaries"]=[x for x in log.splitlines() if "Executed " in x]
 receipt["error_lines"]=[x[:500] for x in log.splitlines() if "error:" in x][:12]
 receipt["passed"]=rc==0 and receipt["distinct_tests"]==37 and all(x["outcome"]=="passed" for x in receipt["individual_tests"])
except Exception as e:receipt["failure"]=str(e)[:500]
finally:
 receipt.update({"complete":True,"reaped":True,"ended_at":now(),"free_after":free()})
 atomic(phase/"receipt.json",receipt)
print(json.dumps({k:v for k,v in receipt.items() if k!="individual_tests"}))
