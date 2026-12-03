'use strict';
// Public-page timing acceptance. All resource identifiers are hashes; no headers,
// cookies, full resource URLs or browsing content are written to telemetry.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { chromium } = require('playwright');
const root = process.env.PURELINE_ACCEPTANCE_ROOT;
const run = process.env.PURELINE_ACCEPTANCE_RUN;
const mode = process.env.PURELINE_ACCEPTANCE_MODE;
const proxy = process.env.PURELINE_ACCEPTANCE_PROXY || '';
const caPath = process.env.PURELINE_ACCEPTANCE_CA || '';
const source = process.env.PURELINE_ACCEPTANCE_SOURCE;
if (!root || !run || !source || !/^[a-zA-Z0-9_-]+$/.test(run) ||
    !['direct', 'wireguard-no-inference', 'wireguard-full'].includes(mode)) {
  throw new Error('Explicit run, evidence root, source and mode required');
}
if (mode !== 'direct' && (!proxy || !caPath)) throw new Error('WireGuard proxy and documented lab CA required');
const out = path.join(root, 'evidence', run);
const profile = path.join(root, 'profiles', run);
if (fs.existsSync(out) || fs.existsSync(profile)) throw new Error('Run already exists');
fs.mkdirSync(out, {recursive:true});
fs.mkdirSync(profile, {recursive:true});
const digest = x => crypto.createHash('sha256').update(x).digest('hex');
const selected = (process.env.PURELINE_ACCEPTANCE_PAGES || '').split(',').filter(Boolean);
const pages = [
  {id:'example', url:'https://example.com/'},
  {id:'neverssl', url:'http://neverssl.com/'},
  {id:'google-search', url:'https://www.google.com/search?q=mountain+lake+nature'},
  {id:'google-images-home', url:'https://images.google.com/'},
  {id:'google-images', url:'https://www.google.com/search?tbm=isch&q=mountain+lake+nature'},
  {id:'wikipedia', url:'https://en.wikipedia.org/wiki/Nature'},
  {id:'commons-gallery', url:'https://commons.wikimedia.org/wiki/Category:Mountain_lakes'},
  {id:'unsplash-nature', url:'https://unsplash.com/s/photos/nature'}
].filter(p => !selected.length || selected.includes(p.id));
if (!pages.length) throw new Error('No valid public target pages');
async function health() {
  if (!proxy) return null;
  try { return await (await fetch(proxy+'/__pureline_lab_health', {signal:AbortSignal.timeout(4000)})).json(); }
  catch { return {unavailable:true}; }
}
const safeError = e => {
  const s=String(e);
  for (const category of ['ERR_CERT_AUTHORITY_INVALID','ERR_CERT_COMMON_NAME_INVALID','ERR_CONNECTION_RESET','ERR_CONNECTION_CLOSED','ERR_TIMED_OUT','ERR_ABORTED','ERR_HTTP2_PROTOCOL_ERROR','ERR_QUIC_PROTOCOL_ERROR'])
    if(s.includes(category)) return category;
  return /timeout/i.test(s) ? 'timeout' : 'browser_error';
};
const percentile=(a,p)=>a.length ? [...a].sort((x,y)=>x-y)[Math.min(a.length-1,Math.ceil(a.length*p)-1)] : null;
function stats(a) {return {count:a.length,p50_ms:percentile(a,.5),p95_ms:percentile(a,.95),max_ms:a.length?Math.max(...a):null};}
(async()=>{
  const summary={schema:1,run,mode,source,started_at:new Date().toISOString(),
    evidence_scope:'Isolated Mac Chromium public browsing. WireGuard route, if enabled, uses encrypted netstack with documented carrier; this is not physical iPad Network Extension acceptance.',
    trust:{ignoreHTTPSErrors:false,certificate_verifier_bypass:false,system_trust_modified:false,
      scope:'Default browser certificate verifier. This harness does not install CA trust; intercepted HTTPS requires a separately verified trust setup.'},health_before:await health(),pages:[]};
  let context;
  try {
    if(proxy){
      const cert=new crypto.X509Certificate(fs.readFileSync(caPath));
      summary.trust.lab_ca_sha256=digest(cert.raw);
    }
    context=await chromium.launchPersistentContext(profile,{headless:true,
      ...(proxy?{proxy:{server:proxy,bypass:'127.0.0.1,localhost'}}:{}),
      ignoreHTTPSErrors:false,viewport:{width:1180,height:820},acceptDownloads:false,
      serviceWorkers:'allow'});
    summary.browser=context.browser().version();
    summary.playwright=require('playwright/package.json').version;
    await context.addInitScript(()=>{
      window.__purelineTiming={firstImage:null,fcp:null,imageLoads:0};
      const image=im=>{if(im instanceof HTMLImageElement && im.naturalWidth>0){window.__purelineTiming.imageLoads++;if(window.__purelineTiming.firstImage===null)window.__purelineTiming.firstImage=performance.now();}};
      document.addEventListener('load',e=>image(e.target),true);
      try{new PerformanceObserver(list=>{for(const e of list.getEntries())if(e.name==='first-contentful-paint')window.__purelineTiming.fcp=e.startTime;}).observe({type:'paint',buffered:true});}catch{}
    });
    for(const target of pages){
      const page=await context.newPage();
      for(const phase of ['cold','warm']){
        const row={id:target.id,phase,started_at:new Date().toISOString(),resources:[],failures:[]};
        const requests=new Map();
        const pending=[];
        const onRequest=req=>requests.set(req,{type:req.resourceType(),start:Date.now(),id:digest(req.url()).slice(0,20)});
        const onFailed=req=>{const q=requests.get(req);if(q)row.failures.push({id:q.id,type:q.type,category:safeError(req.failure()?.errorText)});};
        const onResponse=res=>{
          const req=res.request(),q=requests.get(req);if(!q)return;
          pending.push((async()=>{
            const h=await res.allHeaders();
            await res.finished();
            const timing=req.timing();
            row.resources.push({id:q.id,type:q.type,status:res.status(),
              elapsed_ms:Date.now()-q.start,ttfb_ms:timing.responseStart>=0?timing.responseStart:null,
              mime:(h['content-type']||'').split(';')[0],filter_action:h['x-local-image-filter']||null,
              filter_reason:h['x-local-image-filter-reason']||null,
              from_service_worker:res.fromServiceWorker()});
          })().catch(()=>{}));
        };
        page.on('request',onRequest);page.on('requestfailed',onFailed);page.on('response',onResponse);
        const start=Date.now();
        try{
          const response=phase==='cold'?await page.goto(target.url,{waitUntil:'domcontentloaded',timeout:35000}):await page.reload({waitUntil:'domcontentloaded',timeout:35000});
          row.document_status=response?.status()||null;
          row.dom_content_loaded_ms=Date.now()-start;
          await page.waitForTimeout(6000);
          row.initial=await page.evaluate(()=>({title:document.title,timing:window.__purelineTiming,
            challenge:!!document.querySelector('iframe[src*="recaptcha"],form[action*="/sorry/"]')||/unusual traffic|not a robot|verify you are human/i.test(document.body?.innerText||''),
            images:[...document.images].reduce((o,im)=>{o.total++;if(im.complete&&im.naturalWidth>0)o.decoded++;if(im.complete&&!im.naturalWidth)o.failed++;if(im.currentSrc.startsWith('data:'))o.inline++;if(im.currentSrc.startsWith('blob:'))o.blob++;return o;},{total:0,decoded:0,failed:0,inline:0,blob:0}),
            text_characters:document.body?.innerText.length||0,
            nav:(()=>{const n=performance.getEntriesByType('navigation')[0];return n?{responseStart:n.responseStart,domContentLoadedEventEnd:n.domContentLoadedEventEnd,loadEventEnd:n.loadEventEnd,nextHopProtocol:n.nextHopProtocol}:{};})()}));
          await page.screenshot({path:path.join(out,target.id+'-'+phase+'-initial.png'),...(row.initial.challenge?{clip:{x:0,y:0,width:1180,height:220}}:{})});
          for(let n=0;n<3;n++){await page.evaluate(()=>window.scrollBy(0,600));await page.waitForTimeout(1200);}
          row.scrolled=await page.evaluate(()=>({images:[...document.images].reduce((o,im)=>{o.total++;if(im.complete&&im.naturalWidth>0)o.decoded++;if(im.complete&&!im.naturalWidth)o.failed++;return o;},{total:0,decoded:0,failed:0}),scroll_y:window.scrollY}));
          if(!row.initial.challenge)await page.screenshot({path:path.join(out,target.id+'-'+phase+'-scrolled.png')});
          row.document_rendered=row.document_status>=200&&row.document_status<400&&row.initial.text_characters>20;
          row.target_content_available=row.document_rendered&&!row.initial.challenge&&(!['google-images','commons-gallery','unsplash-nature'].includes(target.id)||row.scrolled.images.decoded>0);
        }catch(e){row.error=safeError(e);row.document_rendered=false;}
        page.off('request',onRequest);page.off('requestfailed',onFailed);page.off('response',onResponse);
        await Promise.race([Promise.allSettled(pending),new Promise(resolve=>setTimeout(resolve,3000))]);
        row.elapsed_ms=Date.now()-start;
        row.metrics={};
        for(const type of ['document','stylesheet','script','image','font','fetch','xhr'])row.metrics[type]=stats(row.resources.filter(x=>x.type===type).map(x=>x.elapsed_ms));
        summary.pages.push(row);
        fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(summary,null,2)+'\n');
        console.log(JSON.stringify({page:row.id,phase,rendered:row.document_rendered,status:row.document_status,fcp:row.initial?.timing?.fcp,firstImage:row.initial?.timing?.firstImage,images:row.scrolled?.images,failed:row.failures.length,error:row.error}));
        if(row.initial?.challenge)break;
      }
      await page.close();
    }
  }catch(e){summary.error=safeError(e);}
  finally{
    if(context)await context.close();
    summary.health_after=await health();summary.finished_at=new Date().toISOString();
    summary.all_documents_rendered=summary.pages.length===pages.length*2&&summary.pages.every(x=>x.document_rendered);
    summary.all_target_content_available=summary.pages.length===pages.length*2&&summary.pages.every(x=>x.target_content_available);
    fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(summary,null,2)+'\n');
  }
})().catch(()=>{console.error('acceptance_runner_failed');process.exitCode=1;});
