"""Pureline QA: bounded launch without nohup; no app or trust changes."""
import subprocess, pathlib, json, time, datetime, os, signal, re, sys
LAB=pathlib.Path.home()/"builds/pureline-wireguard-lab-20261206"
APP=pathlib.Path.home()/"builds/pureline-mac-network-diagnosis-20261206/ChatGPT.app"
EXE=APP/"Contents/MacOS/ChatGPT"
WAIT=12
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def run(args,timeout=8):
    return subprocess.run(args,capture_output=True,text=True,timeout=timeout,check=True).stdout
def local():return json.loads(run(["/usr/bin/curl","-fsS","--max-time","4","http://127.0.0.1:18520/__pureline_lab_health"]))
def counts():
    s=run(["/usr/bin/ssh","-o","BatchMode=yes","-o","ConnectTimeout=5","pureline-oracle","sudo -n /usr/local/bin/pureline-qa-diag test-transport"])
    return json.loads(s).get("counts",{})
def app_processes():
    result=[]
    for line in run(["/bin/ps","-axo","pid=,uid=,gid=,comm="]).splitlines():
        p=line.strip().split(None,3)
        if len(p)==4 and p[3]==str(EXE):
            result.append({"pid":int(p[0]),"uid":int(p[1]),"gid":int(p[2])})
    return result
def delta(a,b):return {k:v-a.get(k,0) for k,v in b.items() if v>a.get(k,0)}
def main():
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    receipt=LAB/"evidence"/("chatgpt-launch-v2-"+stamp+".json")
    log=LAB/"logs"/("chatgpt-launch-v2-"+stamp+".log")
    report={"scope":"unmodified signed official app, dedicated existing QA route, no account login or trust changes","start":utc(),"passed":False}
    proc=None
    try:
        assert not app_processes(),"existing application instance; do not disturb it"
        assert run(["/usr/bin/stat","-f","%u","/dev/console"]).strip()=="501","QA Aqua console absent"
        run(["/usr/bin/codesign","--verify","--deep","--strict",str(APP)])
        assert local()["utun_if"],"QA route not ready"
        b=local();c=counts()
        with log.open("xb") as stream:
            proc=subprocess.Popen(["/usr/bin/sudo","-n",str(LAB/"run_as_pureline_group.py"),str(EXE)],stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
            samples=[]
            for i in range(WAIT):
                time.sleep(1)
                samples.append({"second":i+1,"launcher_exit":proc.poll(),"app":app_processes()})
                if proc.poll() is not None:break
            report["samples"]=samples
            report["alive_through_window"]=len(samples)==WAIT and bool(samples[-1]["app"]) and all(x["gid"]==390 and x["uid"]==501 for x in samples[-1]["app"])
            time.sleep(3.2)
            a=local();cc=counts()
            report["mac_delta"]={k:a.get(k,0)-b.get(k,0) for k in ("utun_tcp","utun_udp","bytes_up","bytes_down","utun_errs")}
            report["oracle_delta"]=delta(c,cc)
            report["passed"]=bool(report["alive_through_window"] and report["mac_delta"]["utun_tcp"]>0 and report["oracle_delta"])
    except Exception as exc:
        report["error"]=type(exc).__name__
        if isinstance(exc,AssertionError):report["gate"]=str(exc)[:150]
    finally:
        if proc is not None and proc.poll() is None:
            # Only terminate the instance this harness created. Never touch other apps.
            for p in app_processes():
                if p["uid"]==501 and p["gid"]==390:
                    try:os.kill(p["pid"],signal.SIGTERM)
                    except ProcessLookupError:pass
            try:proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:proc.wait(timeout=2)
                except subprocess.TimeoutExpired:pass
        report["end"]=utc()
        report["cleanup_remaining_qa_apps"]=[p for p in app_processes() if p["gid"]==390]
        if log.exists():
            s=log.read_text(errors="replace")[:100000]
            report["log_bytes"]=log.stat().st_size
            report["fixed_error_categories"]={k:len(re.findall(v,s,re.I)) for k,v in {"resource_unavailable":r"resource temporarily unavailable|errno 35","console_detach":r"can't detach from console","permission":r"permission denied|not permitted","dyld":r"dyld|library not loaded","certificate":r"certificate|ssl error|tls error","launch":r"launch failed|failed to launch"}.items()}
        with receipt.open("x") as f:json.dump(report,f,indent=2)
        print(str(receipt),json.dumps(report),flush=True)
    # Passing proves launch and correlated transport only, not account functionality.
    return 0 if report["passed"] else 1
if __name__=="__main__":sys.exit(main())
