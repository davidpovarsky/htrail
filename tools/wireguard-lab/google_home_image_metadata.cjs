'use strict';
// Fixed public Google Images home only. No screenshots, raw URLs, text or cookies.
const fs = require('node:fs');
const crypto = require('node:crypto');
const http = require('node:http');
const {chromium} = require('playwright');
const {strictBrowserContext}=require('./strict_browser_context.cjs');
const ca = process.env.PURELINE_PUBLIC_CA;
const proxy = process.env.PURELINE_LAB_PROXY;
const output = process.env.PURELINE_IMAGE_RECEIPT;
const runtime = process.env.PURELINE_RUNTIME_MANIFEST;
const mode = process.env.PURELINE_IMAGE_MODE || 'full';
if (!['full','none'].includes(mode)) throw Error('Explicit full or isolated none mode required');
if (!ca || !proxy || !output || !/^[a-f0-9]{64}$/.test(runtime || '')) throw Error('Explicit isolated lab inputs required');
if (fs.existsSync(output)) throw Error('Fresh receipt required');
const hash = text => crypto.createHash('sha256').update(text).digest('hex');
const allowedHeaders = ['x-local-image-filter','x-local-image-filter-reason','x-pureline-cache','x-pureline-inspection-ms'];
const errorClass = text => {
  for (const value of ['scoped_browser_trust_profile_required','scoped_browser_trust_profile_private_owned_directory_required','filter_not_ready','health_invalid','health_transport','health_timeout','ERR_CERT_AUTHORITY_INVALID','ERR_CONNECTION_RESET','ERR_CONNECTION_CLOSED','ERR_TIMED_OUT','ERR_ABORTED','ERR_HTTP2_PROTOCOL_ERROR']) if (String(text).includes(value)) return value;
  return 'other';
};
async function health() {
  const nonce=crypto.randomBytes(16).toString('hex');
  const endpoint=new URL(proxy);
  return new Promise((resolve,reject)=> {
    let body=Buffer.alloc(0);
    const request=http.request({host:endpoint.hostname,port:endpoint.port,path:'http://192.0.2.2/.well-known/pureline/health?nonce='+nonce,method:'GET',headers:{Host:'192.0.2.2','Cache-Control':'no-store'}}, response=> {
      response.on('data',d=>{body=Buffer.concat([body,d]);if(body.length>512)request.destroy(Error('health_bound'));});
      response.on('end',()=>{try {
        const j=JSON.parse(body), result={status:response.statusCode,ready:j.ready===true,schema_matches:j.schema===1,nonce_matches:j.nonce===nonce,manifest_matches:j.runtime_manifest===runtime,fresh:Math.abs(Date.now()/1000-j.timestamp)<30};
        if(!result.schema_matches||!result.nonce_matches||!result.manifest_matches||!result.fresh||![200,503].includes(result.status))throw Error('health_identity');
        resolve(result);
      }catch{reject(Error('health_invalid'));}});
    });
    request.once('error',()=>reject(Error('health_transport')));request.setTimeout(5000,()=>request.destroy(Error('health_timeout')));request.end();
  });
}
(async () => {
  const session=await strictBrowserContext(chromium,{proxy,ca});
  const context=session.context;
  const page = await context.newPage();
  await page.addInitScript(() => {
    window.purelineFirstActiveImageMs=null;
    document.addEventListener('load', event => {
      const im=event.target;
      if (!(im instanceof HTMLImageElement) || !im.naturalWidth || window.purelineFirstActiveImageMs!==null) return;
      const r=im.getBoundingClientRect(),s=getComputedStyle(im);
      if ((im.currentSrc||im.getAttribute('src')) && r.width>0 && r.height>0 && r.bottom>0 && r.top<innerHeight && r.right>0 && r.left<innerWidth && s.display!=='none' && s.visibility!=='hidden') window.purelineFirstActiveImageMs=performance.now();
    },true);
  });
  const resources = [], failures = [], pending = [];
  page.on('requestfailed', req => {
    if (failures.length < 256) failures.push({id:hash(req.url()),type:req.resourceType(),error:errorClass(req.failure()?.errorText)});
  });
  page.on('response', res => {
    const type=res.request().resourceType();
    if (!['image','document'].includes(type) || resources.length+pending.length >= 256) return;
    pending.push((async () => {
      const headers={};
      for (const name of allowedHeaders) {
        const value=await res.headerValue(name);
        if (value && /^[a-zA-Z0-9_.;= :/-]{1,120}$/.test(value) && !/https?:\/\//i.test(value)) headers[name]=value;
      }
      const mime=(await res.headerValue('content-type')||'').split(';')[0];
      resources.push({id:hash(res.url()),type,status:res.status(),mime:/^[a-z0-9.+/-]{1,80}$/i.test(mime)?mime:'other',filter:headers});
    })());
  });
  const started=new Date().toISOString();
  let status=null, failure=null;
  try {
    let healthBefore=await health();
    for(let i=0;mode==='full'&&!healthBefore.ready&&i<30;i++){await page.waitForTimeout(1000);healthBefore=await health();}
    if(mode==='full'&&!healthBefore.ready)throw Error('filter_not_ready');
    const response=await page.goto('https://images.google.com/',{waitUntil:'domcontentloaded',timeout:35000});
    status=response?.status()||null;
    await page.waitForTimeout(8000);
    const observed=await page.evaluate(() => ({
      timings:{fcp_ms:performance.getEntriesByType('paint').find(x=>x.name==='first-contentful-paint')?.startTime??null,first_active_visible_image_ms:window.purelineFirstActiveImageMs??null,ttfb_ms:performance.getEntriesByType('navigation')[0]?.responseStart??null,next_hop_protocol:performance.getEntriesByType('navigation')[0]?.nextHopProtocol??null},
      challenge:!!document.querySelector('iframe[src*="recaptcha"],form[action*="/sorry/"]') || /unusual traffic|not a robot|verify you are human/i.test(document.body?.innerText||''),
      images:[...document.images].slice(0,64).map((im,index) => {
        const r=im.getBoundingClientRect(),style=getComputedStyle(im),src=im.currentSrc||(im.getAttribute('src')?im.src:'');
        let scheme='empty';try{if(src)scheme=['http:','https:','data:','blob:'].includes(new URL(src,location.href).protocol)?new URL(src,location.href).protocol.slice(0,-1):'other';}catch{scheme='invalid';}
        return {index,has_src:!!im.getAttribute('src'),has_current_src:!!im.currentSrc,has_srcset:!!im.getAttribute('srcset'),
          complete:im.complete,natural_width:im.naturalWidth,natural_height:im.naturalHeight,
          loading:['lazy','eager'].includes(im.loading)?im.loading:'auto',
          displayed:style.display!=='none'&&style.visibility!=='hidden'&&r.width>0&&r.height>0,
          in_viewport:r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth,
          box_width:r.width,box_height:r.height,scheme,_hash_input:src};
      })
    }));
    // Hash resource identity in-process and discard the temporary URL before writing.
    for (const image of observed.images) { image.resource_id=image._hash_input?hash(image._hash_input):null;delete image._hash_input; }
    await Promise.allSettled(pending);
    const images=observed.images;
    const receipt={schema:1,started,finished:new Date().toISOString(),runtime_manifest:runtime,
      mode,tls:session.trust,health_before:healthBefore,health_after:await health(),
      scope:'Fixed public Google Images home, isolated TCP path, fresh browser memory state; full mode uses the previously warmed acceptance phase, none mode is an explicit isolated unfiltered control',
      timings:observed.timings,
      document_status:status,challenge:observed.challenge,images,resources,failures,
      summary:{dom_images:images.length,decoded:images.filter(i=>i.complete&&i.natural_width>0).length,
        complete_zero_width:images.filter(i=>i.complete&&!i.natural_width).length,
        no_source:images.filter(i=>!i.has_src&&!i.has_current_src&&!i.has_srcset).length,
        active_images:images.filter(i=>i.has_src||i.has_current_src||i.has_srcset).length,
        active_loaded:images.filter(i=>(i.has_src||i.has_current_src||i.has_srcset)&&i.complete&&i.natural_width>0).length,
        active_failed:images.filter(i=>(i.has_src||i.has_current_src||i.has_srcset)&&i.complete&&!i.natural_width).length,
        active_pending:images.filter(i=>(i.has_src||i.has_current_src||i.has_srcset)&&!i.complete).length,
        visible_active:images.filter(i=>(i.has_src||i.has_current_src||i.has_srcset)&&i.displayed&&i.in_viewport).length,
        visible_active_loaded:images.filter(i=>(i.has_src||i.has_current_src||i.has_srcset)&&i.displayed&&i.in_viewport&&i.complete&&i.natural_width>0).length,
        network_image_responses:resources.filter(r=>r.type==='image').length,
        network_image_failures:failures.filter(r=>r.type==='image').length}};
    fs.writeFileSync(output,JSON.stringify(receipt,null,2)+'\n',{mode:0o600});
    console.log(JSON.stringify({document_status:status,challenge:receipt.challenge,timings:receipt.timings,...receipt.summary}));
  } catch(e) { failure=errorClass(e);fs.writeFileSync(output,JSON.stringify({schema:1,started,runtime_manifest:runtime,failure})+'\n',{mode:0o600});process.exitCode=1; }
  finally { await session.close(); }
})().catch(e=>{if(!fs.existsSync(output))fs.writeFileSync(output,JSON.stringify({schema:1,started:new Date().toISOString(),runtime_manifest:runtime,phase:'browser_setup',failure:errorClass(e)})+'\n',{mode:0o600});process.stderr.write('strict_browser_setup_failed\n');process.exitCode=1;});
