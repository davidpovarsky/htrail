'use strict';
// Owned public-fixture traffic only. No production peer, CA, URL or body logging.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const http=require('node:http'),tls=require('node:tls'),http2=require('node:http2');
const root=process.env.PURELINE_ACCEPTANCE_ROOT,run=process.env.PURELINE_SOAK_RUN;
const manifest=process.env.PURELINE_RUNTIME_MANIFEST_ID,source=process.env.PURELINE_ACCEPTANCE_SOURCE;
const duration=Number(process.env.PURELINE_SOAK_SECONDS||1800),port=18820;
if(root!=='/mnt/development/projects/pureline-throughput-lab-20261128'||!run||!/^[a-z0-9-]+$/.test(run)||!source||!/^[a-f0-9]{64}$/.test(manifest)||duration!==1800)throw new Error('Explicit isolated30-minute acceptance identity required');
const out=path.join(root,'evidence',run);if(fs.existsSync(out))throw new Error('Unique run required');fs.mkdirSync(out,{recursive:true});
const fixtures=JSON.parse(fs.readFileSync(path.join(root,'fixtures-public.json'))).rows;
const ca=fs.readFileSync(path.join(root,'mitmproxy-ca-cert.pem'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const placeholderManifestBytes=fs.readFileSync(path.join(root,'failure-placeholders.json'));
const placeholderManifest=JSON.parse(placeholderManifestBytes);
if(placeholderManifest.fixture_manifest_sha256!==sha(fs.readFileSync(path.join(root,'fixtures-public.json'))))throw new Error('Matching safe replacement manifest required');
const fixedPlaceholders=new Set(Object.values(placeholderManifest.fixed));
const dimensionPlaceholders=new Map(placeholderManifest.rows.map(row=>[row.index,row.sha256]));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let serial=0,done=false,terminalError=null;
const result={schema:1,run,source,runtime_manifest:manifest,started_at:new Date().toISOString(),duration_target_seconds:duration,
  scope:'30-minute actual encrypted loopback-UDP WireGuard stability; four reusable verified H2 connections, original public240 corpus, cold/TTL misses plus cache hits, steady requests and cancellation bursts. Shared Oracle host; not physical iPad or WAN timing.',
  harness_sha256:sha(fs.readFileSync(__filename)),fixture_manifest_sha256:sha(fs.readFileSync(path.join(root,'fixtures-public.json'))),placeholder_manifest_sha256:sha(placeholderManifestBytes),certificate_verification:true,
  scheduled:0,completed:0,correct:0,placeholders:0,unsafe_originals:0,incorrect_outputs:0,transport_errors:0,cancellations:0,skipped_at_client_bound:0,critical_errors:0,health_failures:0,max_inflight:0,cache:{},reason_counts:{},health_samples:[],batches:[],rows:[]};
const save=()=>fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(result,null,2)+'\n');
async function connect(){
 const socket=await new Promise((resolve,reject)=>{const r=http.request({host:'127.0.0.1',port,method:'CONNECT',path:'192.0.2.1:443'});r.once('connect',(res,s,h)=>{if(res.statusCode!==200){s.destroy();reject(new Error('connect_status'));return;}if(h.length)s.unshift(h);resolve(s);});r.once('error',reject);r.setTimeout(8000,()=>r.destroy(new Error('connect_timeout')));r.end();});
 const secure=tls.connect({socket,servername:'pureline.test',ca,rejectUnauthorized:true,ALPNProtocols:['h2']});
 await new Promise((r,j)=>{secure.once('secureConnect',r);secure.once('error',j);});if(!secure.authorized||secure.alpnProtocol!=='h2')throw new Error('verified_h2_required');
 const client=http2.connect('https://pureline.test',{createConnection:()=>secure});client.on('error',()=>{});await new Promise((r,j)=>{client.once('connect',r);client.once('error',j);});return client;
}
async function health(){
 const nonce=crypto.randomBytes(16).toString('hex');
 return new Promise(resolve=>{let body='';const r=http.request({host:'127.0.0.1',port,path:'http://192.0.2.2/.well-known/pureline/health?nonce='+nonce,headers:{Accept:'application/json'}},res=>{res.on('data',d=>{if(body.length<2048)body+=d;});res.on('end',()=>{let good=false;try{const d=JSON.parse(body);good=res.statusCode===200&&d.ready&&d.nonce===nonce&&d.runtime_manifest===manifest&&Math.abs(Date.now()/1000-d.timestamp)<15;}catch{}resolve(good);});});r.once('error',()=>resolve(false));r.setTimeout(5000,()=>r.destroy());r.end();});
}
function request(client,fixture,kind,cancel=false){
 const id=serial++,began=performance.now();let stream;
 result.scheduled++;
 return new Promise(resolve=>{let terminal=false,status=null,headers={},size=0,chunks=[];
  const finish=error=>{if(terminal)return;terminal=true;clearTimeout(timer);clearTimeout(cancelTimer);const hash=sha(Buffer.concat(chunks));
   const action=headers['x-local-image-filter']||null,reason=headers['x-local-image-filter-reason']||null;
   const row={id,fixture:fixture?.index??null,kind,cancel_requested:cancel,status,elapsed_ms:+(performance.now()-began).toFixed(2),bytes:size,sha256:hash,action,reason,cache:headers['x-pureline-cache']||null,error};
   // A reset cannot exempt a full original payload from the safety assertion.
   const unsafeOriginal=fixture&&hash===fixture.sha256&&(action!=='allow'||fixture.action!=='allow');
   if(unsafeOriginal){row.unsafe_original=true;result.unsafe_originals++;terminalError='unsafe_original';done=true;}
   if(cancel&&error==='intentional_cancel'){result.cancellations++;}
   else if(error){result.transport_errors++;}
   else if(fixture){
    const expected=fixture.action==='allow'?fixture.sha256:fixture.replacement_sha256;
    const correct=status===200&&hash===expected&&action===fixture.action;
    const unsafe=hash===fixture.sha256&&(action!=='allow'||fixture.action!=='allow');
    const placeholder=status===200&&['replace','error','fail'].includes(action)&&!unsafe
      &&String(headers['content-type']||'').split(';')[0].trim()==='image/png'
      &&(fixedPlaceholders.has(hash)||dimensionPlaceholders.get(fixture.index)===hash);
    row.correct=correct;row.unsafe_original=unsafe;row.placeholder=placeholder;
    if(unsafe){/* Counted above, including streams subsequently reset. */}
    else if(correct)result.correct++;
    else if(placeholder)result.placeholders++;
    else result.incorrect_outputs++;
   }else if(status!==200)result.critical_errors++;
   if(row.cache)result.cache[row.cache]=(result.cache[row.cache]||0)+1;
   if(reason)result.reason_counts[reason]=(result.reason_counts[reason]||0)+1;
   result.completed++;result.rows.push(row);resolve(row);
  };
  let timer,cancelTimer;
  try{stream=client.request({':method':'GET',':authority':'pureline.test',':path':'/pureline-acceptance-20261128/'+(fixture?'image-'+fixture.index+'.jpg?soak='+id:kind),'sec-fetch-dest':fixture?'image':kind.endsWith('.css')?'style':kind.endsWith('.js')?'script':'document',accept:fixture?'image/*':'*/*'});}catch{return finish('session_unavailable');}
  timer=setTimeout(()=>{stream.close(http2.constants.NGHTTP2_CANCEL);finish('request_deadline');},60000);
  if(cancel)cancelTimer=setTimeout(()=>{stream.close(http2.constants.NGHTTP2_CANCEL);finish('intentional_cancel');},10);
  stream.on('response',h=>{headers=h;status=h[':status'];});stream.on('data',d=>{size+=d.length;if(size>4*1024*1024+65536){stream.close(http2.constants.NGHTTP2_CANCEL);finish('body_bound');}else chunks.push(d);});
  stream.once('end',()=>finish(null));stream.once('error',()=>finish(cancel?'intentional_cancel':'stream_error'));stream.once('aborted',()=>finish(cancel?'intentional_cancel':'aborted'));stream.end();
 });
}
(async()=>{
 const start=performance.now(),clients=[],pending=new Set();let tick=0,lastHealth=0,lastBurst=0;
 const launch=p=>{pending.add(p);result.max_inflight=Math.max(result.max_inflight,pending.size);p.finally(()=>pending.delete(p));};
 try{
  if(!await health())throw new Error('initial_runtime_health');
  for(let i=0;i<4;i++)clients.push(await connect());
  while(!done&&(performance.now()-start)<duration*1000){
   const elapsed=(performance.now()-start)/1000;
   if(pending.size<16){for(let i=0;i<2;i++)launch(request(clients[(tick+i)%4],fixtures[(tick*2+i)%fixtures.length],'steady'));}else result.skipped_at_client_bound+=2;
   if(elapsed-lastBurst>=300){lastBurst=elapsed;const group=[];for(let i=0;i<25;i++){const p=request(clients[i%4],fixtures[(tick*2+i)%fixtures.length],'burst',i<5);launch(p);group.push(p);}result.batches.push({at_seconds:+elapsed.toFixed(2),requests:25,cancel_requested:5});}
   if(elapsed-lastHealth>=15){lastHealth=elapsed;const ok=await health();result.health_samples.push({at_seconds:+elapsed.toFixed(2),ready:ok});if(!ok)result.health_failures++;for(const name of ['document.html','style.css','script.js'])launch(request(clients[3],null,name));result.elapsed_seconds=+elapsed.toFixed(2);save();}
   tick++;await sleep(1500);
  }
  await Promise.allSettled([...pending]);
 }catch(e){terminalError=String(e.message).replace(/[^A-Za-z0-9 _-]/g,'').slice(0,120);}
 finally{for(const c of clients)c.close();result.finished_at=new Date().toISOString();result.elapsed_seconds=+(performance.now()-start).toFixed(3)/1000;result.error=terminalError;result.duration_met=result.elapsed_seconds>=duration;result.passed=result.duration_met&&!terminalError&&result.unsafe_originals===0&&result.incorrect_outputs===0&&result.transport_errors===0&&result.critical_errors===0&&result.health_failures===0;save();console.log(JSON.stringify({run,passed:result.passed,elapsed_seconds:result.elapsed_seconds,correct:result.correct,placeholders:result.placeholders,cancellations:result.cancellations,transport_errors:result.transport_errors,unsafe_originals:result.unsafe_originals}));if(!result.passed)process.exitCode=1;}
})().catch(()=>{console.error('soak_runner_failed');process.exitCode=1;});
