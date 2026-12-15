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

root=pathlib.Path("/Users/m1/builds/pureline-native-representation-support-20261129")
phase=root/"attempt03-20261130"
phase.mkdir(exist_ok=False)
receipt={"schema":1,"source_commit":"5b672216cb3d4cdac6c2f50a4773b62db1cc0774","started_at":now(),"model_calls":0,"public_requests":0,"complete":False,"passed":False,"free_before":free(),"estimated_incremental_bytes":536870912,"os_margin_bytes":2147483648,"custom_workflow_reason":"Retained SwiftPM no-model executable requires its existing keyed scratch; mac-storage build wraps Xcode project actions"}
try:
 assert free()>receipt["estimated_incremental_bytes"]+receipt["os_margin_bytes"],"measured storage shortfall"
 old=json.loads((root/"attempt02"/"execution-plan.json").read_text())
 assert all(sha(root/"source"/x["staged"])==x["sha256"] for x in old["source_files"]),"unowned staged source drift"
 for x in old["source_files"]:
  target=phase/"previous-source"/x["staged"];target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/"source"/x["staged"],target)
 binary=root/"build/out/Products/Release/PurelineRepresentationControls"
 if binary.exists():shutil.copyfile(binary,phase/"previous-binary")
 plan=json.loads((root/"source-20261130-v1.json").read_text())
 receipt["source_plan_sha256"]=sha(root/"source-20261130-v1.json")
 unpack(root/"source-20261130-v1.tar.gz",root/"source","99be0f84502e7a5341c84518525cc1b182261151be0861c404448ed7877a93ed")
 assert all(sha(root/"source"/x["staged"])==x["sha256"] for x in plan["files"])
 assert sha(root/"fixtures/manifest.json")=="69ab8c49816d664ee4d44982a3e6403f2d0cbeffbe36a4bbd1206e4865cf3494"
 storage=subprocess.run(["/Users/m1/.local/bin/mac-storage","plan","--workspace",str(root),"--project","pureline","--profile","macOS-Release-representation","--dependency-file",str(root/"source/Package.swift"),"--dependency-file",str(root/"SwiftDraw/Package.swift")],capture_output=True,text=True,timeout=40)
 (phase/"storage-plan.json").write_text(storage.stdout);assert storage.returncode==0,storage.stderr
 atomic(phase/"execution-plan.json",{"source":plan,"fixture_manifest_sha256":"69ab8c49816d664ee4d44982a3e6403f2d0cbeffbe36a4bbd1206e4865cf3494","models":0,"expected_controls":62,"frozen_Cairo_controls_unchanged":True,"build_seconds":180,"control_seconds":90})
 cmd=["xcrun","swift","build","--package-path",str(root/"source"),"--scratch-path",str(root/"build"),"--jobs",str(os.cpu_count()),"-c","release","--disable-automatic-resolution","--disable-dependency-cache","--skip-update"]
 if run_owned(cmd,phase/"build.log",180,receipt,"build",root)==0:
  receipt["binary_sha256"]=sha(binary)
  cmd=[str(binary),str(root/"fixtures"),"69ab8c49816d664ee4d44982a3e6403f2d0cbeffbe36a4bbd1206e4865cf3494",str(phase/"controls.json")]
  if run_owned(cmd,phase/"controls.log",90,receipt,"controls",root)==0:
   report=json.loads((phase/"controls.json").read_text())
   receipt["control_count"]=len(report["tests"]);receipt["control_failures"]=[x for x in report["tests"] if not x["passed"]]
   receipt["passed"]=report["passed"];receipt["controls_sha256"]=sha(phase/"controls.json")
   receipt["known_svg_rasterized"]=sum(x["rasterized"] for x in report["knownSVGInventory"])
except Exception as e:receipt["failure"]=str(e)[:500]
finally:
 receipt.update({"complete":True,"reaped":True,"ended_at":now(),"free_after":free()})
 atomic(phase/"receipt.json",receipt)
print(json.dumps(receipt))
