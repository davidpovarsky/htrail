from pathlib import Path
import time,json,datetime,sys
out=Path(sys.argv[1]);pid=int(sys.argv[2]);start=sys.argv[3]
began=datetime.datetime.now(datetime.timezone.utc).isoformat();n=0
with (out/'samples.jsonl').open('x') as stream:
 for _ in range(600):
  try:
   current=Path('/proc/'+str(pid)+'/stat').read_text().split(') ',1)[1].split()[19]
   if current!=start:break
  except FileNotFoundError:break
  row={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'monotonic':time.monotonic(),'supervisor_pid':pid,'proc_stat_cpu':Path('/proc/stat').read_text().splitlines()[0]}
  for kind in ('cpu','memory','io'):
   row[kind+'_psi']=Path('/proc/pressure/'+kind).read_text()
  stream.write(json.dumps(row)+'\n');stream.flush();n+=1;time.sleep(2)
(out/'receipt.json').write_text(json.dumps({'schema':1,'started_utc':began,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'samples':n,'supervisor_pid':pid,'supervisor_start_ticks':start,'scope':'Read-only host aggregate CPU/PSI; starts after counts10/25, no retrospective measurements, no runtime mutation.'},indent=2)+'\n')
