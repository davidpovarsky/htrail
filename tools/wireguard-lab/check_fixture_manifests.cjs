'use strict';
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {read}=require('./fixture_manifests.cjs');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'pureline-fixture-metadata-'));
const generation=path.join(root,'expected-manifests','frozen-v5');fs.mkdirSync(generation,{recursive:true});
const publicPath=path.join(generation,'fixtures-public.json'),placeholderPath=path.join(generation,'failure-placeholders.json');
const sha=body=>crypto.createHash('sha256').update(body).digest('hex');
const pub=Buffer.from(JSON.stringify({schema:1,rows:[]}));
const placeholder=Buffer.from(JSON.stringify({schema:1,fixture_manifest_sha256:sha(pub),fixed:{},rows:[]}));
fs.writeFileSync(publicPath,pub);fs.writeFileSync(placeholderPath,placeholder);
const env={PURELINE_ACCEPTANCE_PUBLIC_MANIFEST:publicPath,PURELINE_ACCEPTANCE_PLACEHOLDER_MANIFEST:placeholderPath,
  PURELINE_ACCEPTANCE_FIXTURE_SHA256:sha(pub),PURELINE_ACCEPTANCE_PLACEHOLDER_SHA256:sha(placeholder)};
let count=0;
try {
  assert.equal(read(root,env).publicBytes.toString(),pub.toString());count++;
  for(const key of ['PURELINE_ACCEPTANCE_FIXTURE_SHA256','PURELINE_ACCEPTANCE_PLACEHOLDER_SHA256']) {
    assert.throws(()=>read(root,{...env,[key]:'0'.repeat(64)}));count++;
  }
  const missing={...env};delete missing.PURELINE_ACCEPTANCE_PUBLIC_MANIFEST;
  assert.throws(()=>read(root,missing));count++;
  assert.throws(()=>read(root,{...env,PURELINE_ACCEPTANCE_PLACEHOLDER_MANIFEST:path.join(root,'expected-manifests','other','failure-placeholders.json')}));count++;
  assert.throws(()=>read(root,{...env,PURELINE_ACCEPTANCE_PUBLIC_MANIFEST:path.join(root,'fixtures-public.json')}));count++;
  fs.unlinkSync(publicPath);fs.symlinkSync(placeholderPath,publicPath);
  assert.throws(()=>read(root,env));count++;
  fs.unlinkSync(publicPath);fs.writeFileSync(publicPath,pub);
  const wrong=Buffer.from(JSON.stringify({schema:1,fixture_manifest_sha256:'0'.repeat(64)}));fs.writeFileSync(placeholderPath,wrong);
  assert.throws(()=>read(root,{...env,PURELINE_ACCEPTANCE_PLACEHOLDER_SHA256:sha(wrong)}));count++;
  console.log(JSON.stringify({passed:true,count,scope:'Pure temporary metadata; no models, network or services'}));
} finally { fs.rmSync(root,{recursive:true,force:true}); }
