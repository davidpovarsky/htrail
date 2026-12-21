import pathlib,subprocess,json,datetime
out=pathlib.Path('/srv/pureline-poc/quality-20261128/lab-health-controls-20261129-01')
start=datetime.datetime.now(datetime.timezone.utc).isoformat()
p=subprocess.run(['/srv/pureline-poc/.venv/bin/python','/mnt/development/projects/pureline-integration-20261128/tools/wireguard-lab/check_lab_transport_health.py'],capture_output=True,text=True,timeout=15)
(out/'controls.stdout').write_text(p.stdout);(out/'controls.stderr').write_text(p.stderr)
cgroup=pathlib.Path('/sys/fs/cgroup')/pathlib.Path('/proc/self/cgroup').read_text().strip().split('::',1)[1].lstrip('/')
resource={name:(cgroup/name).read_text() for name in ['memory.peak','memory.events','cpu.stat']}
receipt={'source_commit':'133fc026438286a0e981b0dee1c22fcb10a23c48','started_utc':start,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':p.returncode,'resources':resource,'model_calls':0,'network_requests':0}
(out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps({'receipt':receipt,'control':json.loads(p.stdout) if p.stdout.startswith('{') else None,'error':p.stderr[-2000:]}))
raise SystemExit(p.returncode)
