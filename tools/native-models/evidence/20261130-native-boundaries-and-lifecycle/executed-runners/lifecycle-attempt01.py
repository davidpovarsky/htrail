import pathlib,subprocess,json,hashlib,tarfile,shutil,datetime,os,signal
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def free():return shutil.disk_usage("/System/Volumes/Data").free
root=pathlib.Path("/Users/m1/builds/pureline-wireguard-app-20261127")
phase=pathlib.Path("/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-lifecycle-20261130-5b9fd56")
phase.mkdir(exist_ok=False)
receipt={"schema":1,"source_commit":"5b9fd56f5d7ff2e558a10bf4774b8d5b873a461b","started_at":now(),"passed":False,"complete":False,"free_before":free(),"estimated_incremental_bytes":805306368,"os_margin_bytes":2147483648,"model_calls":0,"public_requests":0,"scope":"Focused app lifecycle simulation using real iOS compiler; no physical Network Extension claim","custom_build_reason":"Reuse compatible owned Validation DerivedData and existing Go bridge; mac-storage managed wrapper chooses a fresh cache and would duplicate retained compiled dependencies"}
def save(): (phase/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
def run(name,cmd,cwd,seconds):
 with (phase/(name+".log")).open("x") as log:
  child=subprocess.Popen(cmd,cwd=cwd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  receipt[name]={"command":cmd,"pid":child.pid,"started_at":now()};save()
  try:code=child.wait(timeout=seconds)
  except subprocess.TimeoutExpired:
   os.killpg(child.pid,signal.SIGTERM)
   try:child.wait(timeout=8)
   except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait(timeout=8)
   code=child.returncode;receipt[name]["timeout"]=True
  receipt[name].update({"returncode":code,"ended_at":now()});save()
 return code
try:
 assert free()>receipt["estimated_incremental_bytes"]+receipt["os_margin_bytes"],"actual storage shortfall"
 processes=subprocess.check_output(["ps","-axo","pid=,command="],text=True).splitlines()
 assert not any("/pureline-wireguard-20261127/Validation" in s and any(x in s for x in ["xcodebuild","swift-frontend"]) for s in processes),"Validation cache already owned"
 manifest=root/"lifecycle-source-v2.json"
 assert sha(manifest)=="c07bfa493ab5be7a4c48934bafeaf15c7659effce6a0212f8881ceb5d787b4c2"
 plan=json.loads(manifest.read_text())
 for row in plan["existing_links"]:
  p=root/row["path"];assert p.is_symlink() and os.readlink(p)==row["target"],"upstream link differs"
  assert p.exists(),"missing pinned upstream source"
 changes=[]
 for row in plan["files"]:
  p=root/row["path"]
  old=sha(p) if p.is_file() else None
  if old!=row["sha256"]:changes.append({"path":row["path"],"old_sha256":old,"new_sha256":row["sha256"]})
 with tarfile.open(phase/"previous-lifecycle-source.tar.gz","x:gz") as backup:
  for row in changes:
   p=root/row["path"]
   if p.exists():backup.add(p,arcname=row["path"])
 archive=root/"lifecycle-source-v2.tar.gz";assert sha(archive)=="b8487b827a9311f701d0039fa89205f026ed7f21978c56e8842bf249accbe7ef"
 with tarfile.open(archive) as t:
  members=t.getmembers()
  assert all(m.isfile() and not pathlib.PurePosixPath(m.name).is_absolute() and ".." not in pathlib.PurePosixPath(m.name).parts for m in members)
  assert sum(m.size for m in members)<3*1024*1024;t.extractall(root)
 assert all(sha(root/row["path"])==row["sha256"] for row in plan["files"])
 receipt["changed_files"]=changes;receipt["source_manifest_sha256"]=sha(manifest);shutil.copyfile(manifest,phase/"source-manifest.json");save()
 storage=subprocess.run(["/Users/m1/.local/bin/mac-storage","plan","--workspace",str(root),"--project","pureline","--profile","iOS-Simulator-Debug-lifecycle","--dependency-file",str(root/"iosapp/project.wireguard-validation.yml"),"--dependency-file",str(root/"Packages/PurelineWireGuard/Package.swift")],capture_output=True,text=True,timeout=40)
 (phase/"storage-plan.json").write_text(storage.stdout)
 assert storage.returncode==0,storage.stderr
 assert run("generate",["/opt/homebrew/bin/xcodegen","generate","--spec","project.wireguard-validation.yml"],root/"iosapp",60)==0,"generation failed"
 cmd=["xcodebuild","-project",str(root/"iosapp/PurelineWireGuardValidation.xcodeproj"),"-scheme","PurelineWireGuardValidation","-derivedDataPath","/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Validation","-clonedSourcePackagesDirPath","/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Validation/SourcePackages","-onlyUsePackageVersionsFromResolvedFile","-disableAutomaticPackageResolution","-skipPackageUpdates","-configuration","Debug","-destination","platform=iOS Simulator,id=6A58D1EB-9CA4-4714-9151-2FE8B54214D7","-jobs",str(os.cpu_count()),"ARCHS=arm64","ONLY_ACTIVE_ARCH=YES","CODE_SIGNING_ALLOWED=NO","COMPILER_INDEX_STORE_ENABLE=NO","-collect-test-diagnostics","never","-resultBundlePath",str(phase/"Lifecycle.xcresult"),"-only-testing:PurelineWireGuardTests/PurelineVPNLifecycleTests","test"]
 rc=run("lifecycle",cmd,root/"iosapp",360)
 if (phase/"Lifecycle.xcresult").exists():
  r=subprocess.run(["xcrun","xcresulttool","get","test-results","summary","--path",str(phase/"Lifecycle.xcresult"),"--format","json"],capture_output=True,text=True,timeout=20)
  (phase/"test-summary.json").write_text(r.stdout);receipt["summary_exit"]=r.returncode
  if r.returncode==0:
   summary=json.loads(r.stdout);receipt["test_summary"]=summary
   receipt["passed"]=rc==0 and summary.get("failedTests")==0 and summary.get("passedTests",0)>=20
except Exception as e:receipt["failure"]=str(e)[:500]
finally:
 receipt.update({"complete":True,"reaped":True,"ended_at":now(),"free_after":free()});save()
print(json.dumps({k:v for k,v in receipt.items() if k not in ["test_summary","changed_files"]}))
