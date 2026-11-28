'use strict';
// Fixed public Google Images home only. No screenshots, raw URLs, text or cookies.
const fs = require('node:fs');
const crypto = require('node:crypto');
const {chromium} = require('playwright');
const ca = process.env.PURELINE_PUBLIC_CA;
const proxy = process.env.PURELINE_LAB_PROXY;
const output = process.env.PURELINE_IMAGE_RECEIPT;
const runtime = process.env.PURELINE_RUNTIME_MANIFEST;
if (!ca || !proxy || !output || !/^[a-f0-9]{64}$/.test(runtime || '')) throw Error('Explicit isolated lab inputs required');
const hash = text => crypto.createHash('sha256').update(text).digest('hex');
const cert = new crypto.X509Certificate(fs.readFileSync(ca));
const pin = hash(cert.publicKey.export({type:'spki',format:'der'}));
const spki = Buffer.from(pin, 'hex').toString('base64');
const allowedHeaders = ['x-local-image-filter','x-local-image-filter-reason','x-pureline-cache','x-pureline-inspection-ms'];
const errorClass = text => {
  for (const value of ['ERR_CERT_AUTHORITY_INVALID','ERR_CONNECTION_RESET','ERR_CONNECTION_CLOSED','ERR_TIMED_OUT','ERR_ABORTED','ERR_HTTP2_PROTOCOL_ERROR']) if (String(text).includes(value)) return value;
  return 'other';
};
(async () => {
  const browser = await chromium.launch({headless:true,args:['--ignore-certificate-errors-spki-list='+spki]});
  const context = await browser.newContext({proxy:{server:proxy},ignoreHTTPSErrors:false,viewport:{width:1180,height:820},acceptDownloads:false});
  const page = await context.newPage();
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
    const response=await page.goto('https://images.google.com/',{waitUntil:'domcontentloaded',timeout:35000});
    status=response?.status()||null;
    await page.waitForTimeout(8000);
    const observed=await page.evaluate(() => ({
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
      scope:'Fixed public Google Images home, filtered TCP path, fresh browser memory state, server cache already warmed by acceptance',
      document_status:status,challenge:observed.challenge,images,resources,failures,
      summary:{dom_images:images.length,decoded:images.filter(i=>i.complete&&i.natural_width>0).length,
        complete_zero_width:images.filter(i=>i.complete&&!i.natural_width).length,
        no_source:images.filter(i=>!i.has_src&&!i.has_current_src&&!i.has_srcset).length,
        network_image_responses:resources.filter(r=>r.type==='image').length,
        network_image_failures:failures.filter(r=>r.type==='image').length}};
    fs.writeFileSync(output,JSON.stringify(receipt,null,2)+'\n',{mode:0o600});
    console.log(JSON.stringify({document_status:status,challenge:receipt.challenge,...receipt.summary}));
  } catch(e) { failure=errorClass(e);fs.writeFileSync(output,JSON.stringify({schema:1,started,runtime_manifest:runtime,failure})+'\n',{mode:0o600});process.exitCode=1; }
  finally { await context.close();await browser.close(); }
})();
