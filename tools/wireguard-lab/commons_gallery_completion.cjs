'use strict';
// Fixed public gallery, bounded scrolling and privacy-preserving image accounting.
const fs=require('node:fs'),crypto=require('node:crypto'),http=require('node:http');
const {chromium}=require('playwright');
const mode=process.env.PURELINE_GALLERY_MODE,proxy=process.env.PURELINE_LAB_PROXY,ca=process.env.PURELINE_PUBLIC_CA;
const runtime=process.env.PURELINE_RUNTIME_MANIFEST,output=process.env.PURELINE_GALLERY_RECEIPT;
if(!['full','none','direct'].includes(mode)||!output||fs.existsSync(output))throw Error('explicit_fresh_isolated_run_required');
if(mode!=='direct'&&(!proxy||!ca||!/^[a-f0-9]{64}$/.test(runtime||'')))throw Error('explicit_lab_identity_required');
const budgetMs=180000,maxImages=200,maxSteps=120;
const hash=text=>crypto.createHash('sha256').update(text).digest('hex');
const category=e=>{const s=String(e);for(const v of ['ERR_CERT_AUTHORITY_INVALID','ERR_CONNECTION_CLOSED','ERR_CONNECTION_RESET','ERR_TIMED_OUT','ERR_ABORTED','ERR_HTTP2_PROTOCOL_ERROR','health_invalid','filter_not_ready'])if(s.includes(v))return v;return 'other';};
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function health(){
 if(mode==='direct')return null;
 const nonce=crypto.randomBytes(16).toString('hex'),endpoint=new URL(proxy);
 return new Promise((resolve,reject)=>{let body=Buffer.alloc(0);const req=http.request({host:endpoint.hostname,port:endpoint.port,method:'GET',path:'http://192.0.2.2/.well-known/pureline/health?nonce='+nonce,headers:{Host:'192.0.2.2','Cache-Control':'no-store'}},res=>{
  res.on('data',d=>{body=Buffer.concat([body,d]);if(body.length>512)req.destroy(Error('health_invalid'));});
  res.on('end',()=>{try{const d=JSON.parse(body),v={status:res.statusCode,ready:d.ready===true,schema_matches:d.schema===1,nonce_matches:d.nonce===nonce,manifest_matches:d.runtime_manifest===runtime,fresh:Math.abs(Date.now()/1000-d.timestamp)<30};if(!v.schema_matches||!v.nonce_matches||!v.manifest_matches||!v.fresh||![200,503].includes(v.status))throw Error('health_invalid');resolve(v);}catch{reject(Error('health_invalid'));}});
 });req.once('error',()=>reject(Error('health_invalid')));req.setTimeout(5000,()=>req.destroy(Error('health_invalid')));req.end();});
}
(async()=>{
 const receipt={schema:1,started_at:new Date().toISOString(),mode,runtime_manifest:runtime||null,site:'Commons Mountain_lakes',harness_sha256:hash(fs.readFileSync(__filename)),budget_ms:budgetMs,max_active_images:maxImages,max_scroll_steps:maxSteps,
  cache_scope:'Fresh Chromium profile; full mode reuses the previously warmed acceptance phase. No claim of pristine cold server cache.',transport_scope:mode==='direct'?'Direct Mac public browsing':'Actual WireGuard through scoped HTTP proxy and pinned interhost SSH/TCP carrier; not native UDP WAN timing',steps:[],resources:[],failures:[],gallery_complete:false};
 const save=()=>fs.writeFileSync(output,JSON.stringify(receipt,null,2)+'\n',{mode:0o600});
 let browser,context,page;const pending=new Map(),resources=new Map(),headers=[];let lastImageActivity=0;
 try{
  receipt.health_before=await health();
  for(let i=0;mode==='full'&&!receipt.health_before.ready&&i<30;i++){await sleep(1000);receipt.health_before=await health();}
  if(mode==='full'&&!receipt.health_before.ready)throw Error('filter_not_ready');
  const args=[];
  if(mode!=='direct'){const cert=new crypto.X509Certificate(fs.readFileSync(ca));const spki=crypto.createHash('sha256').update(cert.publicKey.export({type:'spki',format:'der'})).digest('base64');args.push('--ignore-certificate-errors-spki-list='+spki);}
  browser=await chromium.launch({headless:true,args});
  context=await browser.newContext({...(mode==='direct'?{}:{proxy:{server:proxy}}),ignoreHTTPSErrors:false,viewport:{width:1180,height:820},acceptDownloads:false});page=await context.newPage();
  await page.addInitScript(()=>{window.purelineFirstVisibleImageMs=null;document.addEventListener('load',e=>{const im=e.target;if(!(im instanceof HTMLImageElement)||!im.naturalWidth||window.purelineFirstVisibleImageMs!==null)return;const r=im.getBoundingClientRect(),s=getComputedStyle(im);if((im.currentSrc||im.getAttribute('src'))&&r.width>0&&r.height>0&&r.top<innerHeight&&r.bottom>0&&r.left<innerWidth&&r.right>0&&s.display!=='none'&&s.visibility!=='hidden')window.purelineFirstVisibleImageMs=performance.now();},true);});
  page.on('request',request=>{if(request.resourceType()!=='image')return;const id=hash(request.url());pending.set(request,{id,start:performance.now()});lastImageActivity=performance.now();if(!resources.has(id)&&resources.size<256)resources.set(id,{id,requested_at_ms:performance.now(),finished:false,status:null,action:null,reason:null});});
  page.on('response',response=>{if(response.request().resourceType()!=='image')return;const row=resources.get(hash(response.url()));if(!row)return;row.status=response.status();headers.push((async()=>{const all=await response.allHeaders();row.mime=(all['content-type']||'').split(';')[0].replace(/[^A-Za-z0-9.+/-]/g,'').slice(0,80);for(const [name,key]of[['x-local-image-filter','action'],['x-local-image-filter-reason','reason'],['x-pureline-cache','cache']]){const v=all[name];if(v&&/^[A-Za-z0-9_. -]{1,100}$/.test(v))row[key]=v;}})());});
  page.on('requestfinished',request=>{const x=pending.get(request);if(!x)return;pending.delete(request);lastImageActivity=performance.now();const row=resources.get(x.id);if(row){row.finished=true;row.elapsed_ms=+(performance.now()-x.start).toFixed(2);}});
  page.on('requestfailed',request=>{const x=pending.get(request);if(x){pending.delete(request);lastImageActivity=performance.now();const row=resources.get(x.id);if(row){row.finished=false;row.error=category(request.failure()?.errorText);}}if(receipt.failures.length<256)receipt.failures.push({id:hash(request.url()),type:request.resourceType(),category:category(request.failure()?.errorText)});});
  async function snapshot(){
   const d=await page.evaluate(()=>{
    const rows=[...document.images].slice(0,512).map((im,index)=>{const r=im.getBoundingClientRect(),s=getComputedStyle(im),src=im.currentSrc||(im.getAttribute('src')?im.src:'');return{index,_src:src,assigned:!!(src||im.getAttribute('srcset')),complete:im.complete,width:im.naturalWidth,height:im.naturalHeight,visible:r.width>0&&r.height>0&&r.top<innerHeight&&r.bottom>0&&r.left<innerWidth&&r.right>0&&s.display!=='none'&&s.visibility!=='hidden',lazy:im.loading==='lazy'};});
    const nav=performance.getEntriesByType('navigation')[0];return{images:rows,dom_image_count:document.images.length,scroll_y:scrollY,scroll_height:document.documentElement.scrollHeight,viewport_height:innerHeight,at_bottom:scrollY+innerHeight>=document.documentElement.scrollHeight-2,body_characters:document.body?.innerText?.length||0,stylesheets:document.styleSheets.length,challenge:!!document.querySelector('iframe[src*="recaptcha"],form[action*="/sorry/"]')||/unusual traffic|not a robot|verify you are human/i.test(document.body?.innerText||''),fcp_ms:performance.getEntriesByType('paint').find(x=>x.name==='first-contentful-paint')?.startTime??null,first_visible_image_ms:window.purelineFirstVisibleImageMs??null,ttfb_ms:nav?.responseStart??null,next_hop_protocol:nav?.nextHopProtocol??null};
   });
   for(const im of d.images){im.resource_id=im._src?hash(im._src):null;im.scheme=im._src.startsWith('data:')?'data':im._src.startsWith('blob:')?'blob':/^https?:/.test(im._src)?'http':im._src?'other':'empty';delete im._src;}
   const active=d.images.filter(x=>x.assigned);d.active_images=active.length;d.active_loaded=active.filter(x=>x.complete&&x.width>0).length;d.active_failed=active.filter(x=>x.complete&&!x.width).length;d.active_pending=active.filter(x=>!x.complete).length;d.visible_active=active.filter(x=>x.visible).length;d.visible_loaded=active.filter(x=>x.visible&&x.complete&&x.width>0).length;d.pending_network_images=pending.size;d.requested_unique_images=resources.size;return d;
  }
  const began=performance.now(),deadline=began+budgetMs;
  const response=await page.goto('https://commons.wikimedia.org/wiki/Category:Mountain_lakes',{waitUntil:'domcontentloaded',timeout:35000});receipt.document_status=response?.status()||null;
  let current=await snapshot(),bottomStable=0,lastHeight=null;receipt.initial=current;save();
  for(let step=0;step<maxSteps&&performance.now()<deadline;step++){
   if(current.challenge){receipt.stop_reason='challenge';break;}
   if(current.active_images>maxImages||current.requested_unique_images>maxImages){receipt.stop_reason='image_bound';break;}
   const remain=deadline-performance.now();
   try{await page.waitForFunction(()=>[...document.images].filter(im=>{const r=im.getBoundingClientRect(),s=getComputedStyle(im);return!!(im.currentSrc||im.getAttribute('src')||im.getAttribute('srcset'))&&r.width>0&&r.height>0&&r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth&&s.display!=='none'&&s.visibility!=='hidden';}).every(im=>im.complete),null,{timeout:Math.max(1,Math.min(6000,remain))});}catch{}
   await page.waitForTimeout(Math.min(300,Math.max(1,deadline-performance.now())));
   current=await snapshot();
   receipt.steps.push({step,elapsed_ms:+(performance.now()-began).toFixed(2),scroll_y:current.scroll_y,scroll_height:current.scroll_height,at_bottom:current.at_bottom,active_images:current.active_images,active_loaded:current.active_loaded,active_failed:current.active_failed,active_pending:current.active_pending,visible_active:current.visible_active,visible_loaded:current.visible_loaded,pending_network_images:pending.size,requested_unique_images:resources.size});
   if(current.at_bottom&&lastHeight===current.scroll_height)bottomStable++;else bottomStable=0;lastHeight=current.scroll_height;
   receipt.final=current;receipt.resources=[...resources.values()];save();
   if(current.at_bottom&&bottomStable>=2&&!current.active_pending&&!pending.size&&performance.now()-lastImageActivity>=500){receipt.stop_reason='bottom_quiescent';break;}
   if(!current.at_bottom)await page.evaluate(()=>window.scrollBy(0,Math.max(400,Math.floor(innerHeight*.8))));
   else await page.waitForTimeout(Math.min(500,Math.max(1,deadline-performance.now())));
  }
  if(!receipt.stop_reason)receipt.stop_reason=performance.now()>=deadline?'time_budget':'scroll_step_bound';
  await Promise.allSettled(headers);receipt.final=await snapshot();receipt.resources=[...resources.values()];receipt.elapsed_ms=+(performance.now()-began).toFixed(2);
  const images=receipt.resources;receipt.summary={active_images:receipt.final.active_images,active_loaded:receipt.final.active_loaded,active_failed:receipt.final.active_failed,active_pending:receipt.final.active_pending,visible_active:receipt.final.visible_active,visible_loaded:receipt.final.visible_loaded,requested_unique_images:images.length,completed_image_requests:images.filter(x=>x.finished).length,image_http_errors:images.filter(x=>x.status>=400).length,image_transport_errors:receipt.failures.filter(x=>x.type==='image').length,allowed:images.filter(x=>x.action==='allow').length,blurred:images.filter(x=>x.action==='blur').length,placeholders:images.filter(x=>['replace','error','fail'].includes(x.action)).length};
  receipt.gallery_complete=receipt.stop_reason==='bottom_quiescent'&&receipt.document_status===200&&!receipt.final.challenge&&!receipt.final.active_failed&&!receipt.final.active_pending&&!receipt.summary.image_http_errors&&!receipt.summary.image_transport_errors&&receipt.final.active_images<=maxImages&&images.length<=maxImages;
  receipt.output_quality_note='Loaded/decoded is a transport completion measure. Blur and placeholders are reported separately and are not independently relabeled as correct policy decisions.';
 }catch(e){receipt.failure=category(e);}
 finally{
  if(context)await context.close();if(browser)await browser.close();
  try{receipt.health_after=await health();}catch{receipt.health_after={failure:'health_invalid'};}
  receipt.finished_at=new Date().toISOString();save();console.log(JSON.stringify({gallery_complete:receipt.gallery_complete,stop_reason:receipt.stop_reason,failure:receipt.failure,elapsed_ms:receipt.elapsed_ms,summary:receipt.summary}));
 }
})();
