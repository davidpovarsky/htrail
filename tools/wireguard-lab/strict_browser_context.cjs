'use strict';
// Never substitute SPKI exception flags for a trusted CA. A filtered Chromium
// run needs a dedicated profile with the public lab CA imported through the
// browser's supported certificate manager. This helper does NOT import trust.
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');

async function strictBrowserContext(chromium,{proxy,ca,viewport={width:1180,height:820}}={}) {
  const options={ignoreHTTPSErrors:false,viewport,acceptDownloads:false};
  if (!proxy) {
    const browser=await chromium.launch({headless:true});
    const context=await browser.newContext(options);
    return {context,close:async()=>{await context.close();await browser.close();},
      trust:{verification_disabled:false,trust_source:'standard browser trust',negative_controls_required:false}};
  }
  const profile=process.env.PURELINE_CHROMIUM_TRUST_PROFILE;
  if (!profile || !path.isAbsolute(profile) || !path.basename(profile).startsWith('pureline-trust-'))
    throw Error('scoped_browser_trust_profile_required');
  const stat=fs.lstatSync(profile);
  if (!stat.isDirectory() || stat.isSymbolicLink() || (stat.mode&0o077) ||
      (typeof process.getuid==='function' && stat.uid!==process.getuid()))
    throw Error('scoped_browser_trust_profile_private_owned_directory_required');
  if (!ca) throw Error('public_lab_ca_required');
  const cert=new crypto.X509Certificate(fs.readFileSync(ca));
  if (!cert.ca) throw Error('public_lab_ca_required');
  // No ignore-certificate-errors, SPKI exception, custom verification bypass,
  // system Keychain change, or raw protocol fallback is permitted here.
  const context=await chromium.launchPersistentContext(profile,{...options,headless:true,proxy:{server:proxy}});
  return {context,close:()=>context.close(),trust:{verification_disabled:false,
    trust_source:'caller-prepared private browser profile; standard verifier',
    public_ca_sha256:crypto.createHash('sha256').update(cert.raw).digest('hex'),
    negative_controls_required:true,
    note:'A directory and CA identity do not prove trust was installed. The live verified navigation and expired/wrong-name/untrusted controls are separate acceptance gates.'}};
}
module.exports={strictBrowserContext};
