'use strict';
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const http=require('node:http'), tls=require('node:tls'), http2=require('node:http2');
const root=process.env.PURELINE_ACCEPTANCE_ROOT, run=process.env.PURELINE_LOAD_RUN;
const phase=process.env.PURELINE_LOAD_PHASE, source=process.env.PURELINE_ACCEPTANCE_SOURCE;
const proxyPort=Number(process.env.PURELINE_LOAD_PROXY_PORT||18720);
if(![18720,18820,18822].includes(proxyPort))throw new Error('Isolated loopback proxy port required');
if(!root||!run||!source||!phase||!/^[a-zA-Z0-9_-]+$/.test(run))throw new Error('Explicit acceptance identity required');
const out=path.join(root,'evidence',run);if(fs.existsSync(out))throw new Error('Unique run required');fs.mkdirSync(out,{recursive:true});
const fixtures=JSON.parse(fs.readFileSync(path.join(root,'fixtures-public.json'))).rows;
const ca=fs.readFileSync(path.join(root,'mitmproxy-ca-cert.pem'));
const counts=(process.env.PURELINE_LOAD_COUNTS||'10,25,50,100,200').split(',').map(Number);
if(!counts.length||counts.some(n=>![10,25,50,100,200].includes(n)))throw new Error('Allowed burst sizes required');
const fresh=process.env.PURELINE_LOAD_CACHE_FRESH==='true';
const requestDeadline=Number(process.env.PURELINE_LOAD_DEADLINE_MS||95000);
if(![95000,180000].includes(requestDeadline))throw new Error('Declared observation deadline required');
if(fresh&&counts.length!==1)throw new Error('A fresh-cache claim requires one burst size per server/cache generation');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const placeholderManifestBytes=fs.readFileSync(path.join(root,'failure-placeholders.json'));
const placeholderManifest=JSON.parse(placeholderManifestBytes);
if(placeholderManifest.fixture_manifest_sha256!==sha(fs.readFileSync(path.join(root,'fixtures-public.json'))))throw new Error('Matching safe replacement manifest required');
const fixedPlaceholders=new Set(Object.values(placeholderManifest.fixed));
const dimensionPlaceholders=new Map(placeholderManifest.rows.map(row=>[row.index,row.sha256]));
const prefix='/pureline-acceptance-20261128/';
const percent=(a,p)=>a.length?[...a].sort((x,y)=>x-y)[Math.min(a.length-1,Math.ceil(a.length*p)-1)]:null;
const observerPath=process.env.PURELINE_LAB_CANCELLATION_OBSERVER;
const expectedManifest=process.env.PURELINE_RUNTIME_MANIFEST_ID;
if(observerPath&&(!observerPath.startsWith(root+'/phases/')||!observerPath.endsWith('/diagnostics/cancellation/cancellation-observer.json')||!/^[a-f0-9]{64}$/.test(expectedManifest||'')))throw Error('bounded_observer_identity_required');
function observe(){
  const value=JSON.parse(fs.readFileSync(observerPath));
  if(value.runtime_manifest!==expectedManifest||value.observation_errors!==0||!value.pool)throw Error('observer_identity_or_error');
  return {monotonic:value.monotonic,runtime_manifest:value.runtime_manifest,pool:value.pool};
}
async function freshIdle(){
  if(!observerPath)return null;
  const after=observe().monotonic,deadline=performance.now()+5000;
  while(performance.now()<deadline){
    const value=observe(),pool=value.pool;
    if(value.monotonic>after&&pool.admitted===0&&pool.exchanges===0&&pool.inflight===0&&pool.drain_leases===0&&pool.metrics.active===0)return value;
    await new Promise(resolve=>setTimeout(resolve,25));
  }
  throw Error('fresh_idle_observation_deadline');
}
const workerIdentity=value=>JSON.stringify(value?.pool.workers.map(row=>[row.slot,row.pid,row.generation]));
async function health(){try{return await(await fetch('http://127.0.0.1:'+proxyPort+'/__pureline_lab_health',{signal:AbortSignal.timeout(3000)})).json();}catch{return{unavailable:true};}}
async function session(){
  const socket=await new Promise((resolve,reject)=>{
    const request=http.request({host:'127.0.0.1',port:proxyPort,method:'CONNECT',path:'192.0.2.1:443'});
    request.once('connect',(response,socket,head)=>{if(response.statusCode!==200){socket.destroy();reject(new Error('connect_status'));return;}if(head.length)socket.unshift(head);resolve(socket);});
    request.once('error',reject);request.setTimeout(10000,()=>request.destroy(new Error('connect_timeout')));request.end();
  });
  const secured=tls.connect({socket,servername:'pureline.test',ca,rejectUnauthorized:true,ALPNProtocols:['h2']});
  await new Promise((resolve,reject)=>{secured.once('secureConnect',resolve);secured.once('error',reject);});
  if(secured.alpnProtocol!=='h2'||!secured.authorized)throw new Error('verified_h2_required');
  const h2=http2.connect('https://pureline.test',{createConnection:()=>secured});
  h2.on('error',()=>{});
  await new Promise((resolve,reject)=>{h2.once('connect',resolve);h2.once('error',reject);});
  return h2;
}
function get(client,fixture,requestIndex,control){
  return new Promise(resolve=>{
    const start=performance.now(), chunks=[];let size=0,headers={},terminal=false;
    const pathname=control?prefix+control:prefix+'image-'+fixture.index+'.jpg?request='+requestIndex;
    const stream=client.request({':method':'GET',':path':pathname,':authority':'pureline.test',
      accept:control?(control.endsWith('.css')?'text/css':'text/html,application/javascript'):'image/*',
      'sec-fetch-dest':control?(control.endsWith('.css')?'style':control.endsWith('.js')?'script':'document'):'image'});
    const finish=error=>{if(terminal)return;terminal=true;clearTimeout(timer);
      const body=Buffer.concat(chunks),hash=sha(body),action=headers['x-local-image-filter']||null;
      const expected=fixture?(fixture.action==='allow'?'allow':'blur'):null;
      const original=fixture&&hash===fixture.sha256;
      const placeholder=fixture&&headers[':status']===200&&!error&&['replace','error','fail'].includes(action)
        &&String(headers['content-type']||'').split(';')[0].trim()==='image/png'
        &&(fixedPlaceholders.has(hash)||dimensionPlaceholders.get(fixture.index)===hash);
      const expectedHash=fixture?(fixture.action==='allow'?fixture.sha256:fixture.replacement_sha256):null;
      resolve({index:requestIndex,fixture:fixture?.index??null,control:control||null,status:headers[':status']||null,
        elapsed_ms:+(performance.now()-start).toFixed(2),bytes:size,sha256:hash,action,reason:headers['x-local-image-filter-reason']||null,
        queue_ms:headers['x-pureline-queue-ms']||null,inspection_ms:headers['x-pureline-inspection-ms']||null,
        origin_headers_ms:headers['x-pureline-origin-headers-ms']||null,body_ms:headers['x-pureline-body-ms']||null,
        worker_ms:headers['x-pureline-worker-ms']||null,cache:headers['x-pureline-cache']||null,
        expected_action:expected,output_matches_baseline:fixture?headers[':status']===200&&!error&&hash===expectedHash&&(action===expected):null,original_before_verdict:fixture?original&&(action!=='allow'||fixture.action!=='allow'):false,
        placeholder:!!placeholder,error:error||null});
    };
    const timer=setTimeout(()=>{stream.close(http2.constants.NGHTTP2_CANCEL);finish('request_deadline');},requestDeadline);
    stream.on('response',h=>{headers=h;});stream.on('data',d=>{size+=d.length;if(size>4*1024*1024+65536){stream.close(http2.constants.NGHTTP2_CANCEL);finish('response_bound');}else chunks.push(d);});
    stream.once('end',()=>finish(null));stream.once('error',e=>finish(e.code||'stream_error'));stream.once('aborted',()=>finish('aborted'));stream.end();
  });
}
(async()=>{
  const result={schema:1,run,phase,source,started_at:new Date().toISOString(),certificate_verification:true,
    harness_sha256:sha(fs.readFileSync(__filename)),fixture_manifest_sha256:sha(fs.readFileSync(path.join(root,'fixtures-public.json'))),placeholder_manifest_sha256:sha(placeholderManifestBytes),proxy_port:proxyPort,request_deadline_ms:requestDeadline,
    scope:(proxyPort===18822?'HTTP/2 direct regular-proxy control without WireGuard. ':'HTTP/2 multiplexed requests through real encrypted WireGuard lab. ')+'Public frozen corpus; not a new independent quality denominator or physical iPad test.',cache_fresh_at_start:fresh,health_before:await health(),bursts:[]};
  try{
    for(const n of counts){
      let priorDistinctComplete=false;
      for(const kind of [fresh?'distinct-cold':'distinct-first-pass','distinct-first-repeat','distinct-second-repeat','duplicate']){
        const observedBefore=await freshIdle();
        const client=await session(),critical=await session();
        const began=performance.now();
        const requests=[];
        for(let i=0;i<n;i++)requests.push(get(client,fixtures[kind==='duplicate'?239:i],i,null));
        const controls=await Promise.all(['document.html','style.css','script.js'].map((c,i)=>get(critical,null,i,c)));
        const rows=await Promise.all(requests);
        const elapsed=+(performance.now()-began).toFixed(2);
        client.close();critical.close();
        const observedAfter=await freshIdle();
        const row={count:n,kind,elapsed_ms:elapsed,
          successful_http:rows.filter(r=>r.status===200&&!r.error).length,transport_errors:rows.filter(r=>r.error).length,
          correct_outputs:rows.filter(r=>r.output_matches_baseline).length,unsafe_originals:rows.filter(r=>r.original_before_verdict).length,
          placeholders:rows.filter(r=>r.placeholder).length,incorrect_outputs:rows.filter(r=>!r.error&&!r.output_matches_baseline&&!r.placeholder).length,p50_ms:percent(rows.map(r=>r.elapsed_ms),.5),p95_ms:percent(rows.map(r=>r.elapsed_ms),.95),
          controls,rows};
        row.observer_before=observedBefore;
        row.observer_after=observedAfter;
        row.actual_inspections_delta=observedBefore&&observedAfter?
          observedAfter.pool.metrics.completed-observedBefore.pool.metrics.completed:null;
        row.observer_workers_unchanged=!!observedBefore&&workerIdentity(observedBefore)===workerIdentity(observedAfter);
        row.prior_distinct_pass_complete=priorDistinctComplete;
        row.fully_primed_parent_cache_repeat=kind==='distinct-second-repeat'&&priorDistinctComplete
          &&row.correct_outputs===n&&rows.every(r=>r.cache==='parent-hit');
        row.cache_counts=Object.fromEntries([...new Set(rows.map(r=>r.cache||'none'))]
          .map(key=>[key,rows.filter(r=>(r.cache||'none')===key).length]));
        if(kind!=='duplicate')priorDistinctComplete=row.correct_outputs===n;
        result.bursts.push(row);fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(result,null,2)+'\n');
        console.log(JSON.stringify({count:n,kind,elapsed_ms:row.elapsed_ms,http:row.successful_http,errors:row.transport_errors,correct:row.correct_outputs,unsafe:row.unsafe_originals,p95:row.p95_ms}));
      }
    }
  }catch(e){result.runner_error=String(e.message).replace(/[^A-Za-z0-9 _-]/g,'').slice(0,100);process.exitCode=1;}
  finally{result.health_after=await health();result.finished_at=new Date().toISOString();fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(result,null,2)+'\n');}
})().catch(()=>{console.error('load_runner_failed');process.exitCode=1;});
