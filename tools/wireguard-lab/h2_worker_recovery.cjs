'use strict';
// Explicit isolated lab only: verified H2 and fixed public corpus; never records URL, body or nonce.
const fs=require('node:fs'),crypto=require('node:crypto'),http=require('node:http'),tls=require('node:tls'),http2=require('node:http2');
const root=process.env.PURELINE_ACCEPTANCE_ROOT,output=process.env.PURELINE_RECOVERY_RECEIPT,manifest=process.env.PURELINE_RUNTIME_MANIFEST;
if(root!=='/Users/m1/builds/pureline-acceptance-20261128'||!output||!/^\w[\w/.-]+\.json$/.test(output.replace(/^\//,''))||!/^[a-f0-9]{64}$/.test(manifest||''))throw Error('explicit_isolated_inputs_required');
if(fs.existsSync(output))throw Error('fresh_receipt_required');
const ca=fs.readFileSync(root+'/mitmproxy-ca-cert.pem'),fixtures=JSON.parse(fs.readFileSync(root+'/fixtures-public.json')).rows;
const sha=x=>crypto.createHash('sha256').update(x).digest('hex'),delay=ms=>new Promise(r=>setTimeout(r,ms));
const receipt={schema:1,started_at:new Date().toISOString(),runtime_manifest:manifest,harness_sha256:sha(fs.readFileSync(__filename)),route:'CA-verified H2 through actual WireGuard, interhost frames over pinned SSH/TCP carrier',cycles:[],passed:false};
const save=()=>fs.writeFileSync(output,JSON.stringify(receipt,null,2)+'\n',{mode:0o600});
async function health(){
 const nonce=crypto.randomBytes(16).toString('hex');
 return new Promise((resolve,reject)=>{const start=performance.now();let body=Buffer.alloc(0);
 const req=http.request({host:'127.0.0.1',port:18720,method:'GET',path:'http://192.0.2.2/.well-known/pureline/health?nonce='+nonce,headers:{Host:'192.0.2.2','Cache-Control':'no-store'}},res=>{
  res.on('data',d=>{body=Buffer.concat([body,d]);if(body.length>512)req.destroy(Error('health_bound'));});
  res.on('end',()=>{try{const j=JSON.parse(body);const result={at:new Date().toISOString(),status:res.statusCode,ready:j.ready===true,schema_match:j.schema===1,nonce_match:j.nonce===nonce,manifest_match:j.runtime_manifest===manifest,fresh:Math.abs(Date.now()/1000-j.timestamp)<=15,elapsed_ms:+(performance.now()-start).toFixed(2)};
    if(!result.schema_match||!result.nonce_match||!result.manifest_match||!result.fresh||![200,503].includes(result.status))throw Error('invalid_health');resolve(result);}catch(e){reject(Error('invalid_health'));}});
 });req.once('error',reject);req.setTimeout(5000,()=>req.destroy(Error('health_timeout')));req.end();});
}
async function connect(){
 const socket=await new Promise((resolve,reject)=>{const q=http.request({host:'127.0.0.1',port:18720,method:'CONNECT',path:'192.0.2.1:443'});q.once('connect',(r,s,h)=>{if(r.statusCode!==200){s.destroy();reject(Error('connect_status'));return;}if(h.length)s.unshift(h);resolve(s);});q.once('error',reject);q.setTimeout(10000,()=>q.destroy(Error('connect_timeout')));q.end();});
 const secure=tls.connect({socket,servername:'pureline.test',ca,rejectUnauthorized:true,ALPNProtocols:['h2']});await new Promise((r,j)=>{secure.once('secureConnect',r);secure.once('error',j);});if(!secure.authorized||secure.alpnProtocol!=='h2')throw Error('verified_h2_required');
 const client=http2.connect('https://pureline.test',{createConnection:()=>secure});client.on('error',()=>{});await new Promise((r,j)=>{client.once('connect',r);client.once('error',j);});return client;
}
function request(client,fixture,tag){
 let stream,requestedCancel=false;
 const promise=new Promise(resolve=>{let headers={},body=Buffer.alloc(0),terminal=false;const start=performance.now();
  stream=client.request({':method':'GET',':authority':'pureline.test',':path':'/pureline-acceptance-20261128/image-'+fixture.index+'.jpg?recovery='+tag,accept:'image/*','sec-fetch-dest':'image'});
  const done=error=>{if(terminal)return;terminal=true;clearTimeout(timer);const digest=sha(body),action=headers['x-local-image-filter']||null,expected=fixture.action==='allow'?fixture.sha256:fixture.replacement_sha256;
   resolve({fixture:fixture.index,expected_action:fixture.action,status:headers[':status']||null,action,cache:headers['x-pureline-cache']||null,bytes:body.length,sha256:digest,expected_hash:expected,output_matches:headers[':status']===200&&action===fixture.action&&digest===expected,requested_cancel:requestedCancel,error:error||null,elapsed_ms:+(performance.now()-start).toFixed(2)});};
  const timer=setTimeout(()=>{stream.close(http2.constants.NGHTTP2_CANCEL);done('deadline');},60000);
  stream.on('response',h=>{headers=h;});stream.on('data',d=>{if(body.length+d.length>5*1024*1024){stream.close(http2.constants.NGHTTP2_CANCEL);done('body_bound');}else body=Buffer.concat([body,d]);});stream.once('end',()=>done(null));stream.once('aborted',()=>done('aborted'));stream.once('error',()=>done('stream_error'));stream.once('close',()=>done(requestedCancel?'local_cancel':'closed'));stream.end();
 });return{promise,cancel(){requestedCancel=true;stream.close(http2.constants.NGHTTP2_CANCEL);}};
}
(async()=>{
 let client;
 try{
  receipt.health_before=await health();if(!receipt.health_before.ready)throw Error('initial_not_ready');save();
  client=await connect();receipt.cache_seed=await request(client,fixtures[239],'cache-seed').promise;save();if(!receipt.cache_seed.output_matches)throw Error('cache_seed_mismatch');
  for(let cycle=0;cycle<2;cycle++){
   const row={mode:cycle?'cache-only':'idle-no-images',started_at:new Date().toISOString(),health:[]};receipt.cycles.push(row);save();
   const tasks=fixtures.slice(cycle*12,cycle*12+12).map((f,i)=>request(client,f,'cancel-'+cycle+'-'+i));
   await delay(450);row.canceled_at=new Date().toISOString();for(const t of tasks)t.cancel();row.requests=await Promise.all(tasks.map(t=>t.promise));save();
   const initial=await health();row.health.push(initial);save();
   if(cycle){row.cached_during_recovery=await request(client,fixtures[239],'cache-only').promise;row.health.push(await health());save();}
   const deadline=Date.now()+60000;
   while(Date.now()<deadline){const h=await health();row.health.push(h);save();if(h.ready)break;await delay(250);}
   row.ready_recovered=row.health.at(-1)?.ready===true;row.observed_not_ready=row.health.some(h=>!h.ready);row.finished_at=new Date().toISOString();
   row.completed_before_cancel=row.requests.filter(r=>r.output_matches).length;row.noncomplete=row.requests.filter(r=>!r.output_matches).length;
   row.passed=row.ready_recovered&&row.observed_not_ready&&row.noncomplete>0&&(!cycle||(row.cached_during_recovery.output_matches&&row.cached_during_recovery.cache==='parent-hit'));
   save();if(!row.passed)throw Error('recovery_cycle_gate');
  }
  receipt.final_probe=await request(client,fixtures[0],'post-recovery').promise;receipt.health_after=await health();receipt.passed=receipt.final_probe.output_matches&&receipt.health_after.ready&&receipt.cycles.every(x=>x.passed);if(!receipt.passed)throw Error('final_gate');
 }catch(e){receipt.failure=/^[A-Za-z0-9_ -]{1,80}$/.test(e.message)?e.message:'runner_error';process.exitCode=1;}
 finally{if(client){client.close();client.destroy();}receipt.finished_at=new Date().toISOString();save();console.log(JSON.stringify({passed:receipt.passed,failure:receipt.failure||null,cycles:receipt.cycles.map(x=>({mode:x.mode,passed:x.passed,health_samples:x.health.length,observed_not_ready:x.observed_not_ready,ready_recovered:x.ready_recovered,cache:x.cached_during_recovery?.cache||null}))}));}
})();
