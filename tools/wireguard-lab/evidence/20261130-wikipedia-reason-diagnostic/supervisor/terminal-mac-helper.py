import pathlib,json,subprocess,os,signal,time,datetime,hashlib
root=pathlib.Path('/Users/m1/builds/pureline-acceptance-20261128')
record=json.loads((root/'logs/transport-current.json').read_text())
assert record['phase']=='wkfull29-05-wikipedia'
def ps(pid,field):
 return subprocess.run(['/bin/ps','-p',str(pid),'-o',field+'='],capture_output=True,text=True).stdout.strip()
rows=[]
for label,pid in record['processes'].items():
 assert label in ['relay','proxy'] and type(pid) is int and pid>0
 expected=str(root/('pureline-wg-proxy' if label=='proxy' else 'datagram_relay.py'))
 command=ps(pid,'command');start=ps(pid,'lstart')
 row={'label':label,'pid':pid,'phase':record['phase'],'already_absent':not bool(command),'signal_sent':False}
 if command and start:
  assert expected in command and os.getpgid(pid)==pid
  assert ('--listen 127.0.0.1:18720' in command) if label=='proxy' else ('--tcp-port 18723 --udp-port 18721' in command)
  assert ps(pid,'lstart')==start and ps(pid,'command')==command
  row['identity_sha256']=hashlib.sha256((start+chr(10)+command).encode()).hexdigest()
  os.kill(pid,signal.SIGTERM);row['signal_sent']=True
  until=time.monotonic()+8
  while time.monotonic()<until:
   current_start=ps(pid,'lstart')
   if not current_start:break
   assert current_start==start,'PID identity changed after owned signal'
   state=ps(pid,'stat')
   if not state:break
   if not state.startswith('Z'):
    current_command=ps(pid,'command')
    if not current_command:break
    assert expected in current_command,'nonterminal command identity changed'
   time.sleep(.1)
  else:raise RuntimeError('owned helper remains after stop bound')
 row['owned_pid_absent']=not bool(ps(pid,'pid'));assert row['owned_pid_absent']
 rows.append(row)
wk=pathlib.Path('/Users/m1/builds/pureline-network-protocols-20261128/webkit-lab')
p=wk/'process-start-browse-wkfull29050.json'
b=json.loads(p.read_text())
assert b['command'][0]==str(wk/'PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab')
assert b['command'][b['command'].index('--tests')+1]=='wikipedia'
assert b['command'][b['command'].index('--manifest')+1]=='9d9a99abb83bed0cc100573cda95a946da0b5c851f9ff8f37bb2cad8c14f8e16'
assert not ps(b['pid'],'pid')
result={'schema':1,'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'phase':record['phase'],'rows':rows,'browser':{'pid':b['pid'],'owned_pid_absent':True,'start_receipt_sha256':hashlib.sha256(p.read_bytes()).hexdigest()},'all_owned_absent':True,'preexisting_oracle_carrier_modified':False}
(root/'logs/transport-stop-wikipedia-20261130.json').write_text(json.dumps(result,indent=2)+chr(10))
print(json.dumps(result))
