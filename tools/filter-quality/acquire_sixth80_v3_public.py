#!/usr/bin/env python3
"""Frozen source acquisition, serial and bounded. This module never imports a model."""
import argparse, datetime, email.utils, hashlib, json, sys, time, urllib.error, urllib.parse, urllib.request, ssl
from pathlib import Path
import acquire_fifth80_public as base

def sha(b): return hashlib.sha256(b).hexdigest()
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
class Deferred(Exception): pass

class SerialAcquisition:
    def __init__(self, out, previous, protocol_sha):
        self.out=out; self.previous=previous
        old=json.loads(previous.read_text())
        p=out/'network-receipt.json'
        self.record=json.loads(p.read_text()) if p.exists() else {
          'schema':3,'protocol_sha256':protocol_sha,'started_utc':now(),
          'prior_receipt_sha256':sha(previous.read_bytes()),'prior_payload_bytes':old['payload_bytes'],
          'payload_bytes':old['payload_bytes'],'limit':base.LIMIT,'max_concurrency':1,
          'max_attempts_per_url':2,'requests':[],'model_imports_or_calls':0}
        if self.record['protocol_sha256']!=protocol_sha or self.record['prior_receipt_sha256']!=sha(previous.read_bytes()):
            raise ValueError('immutable-acquisition-binding-changed')
        self.history=old['requests']
        self.last=0
    @property
    def used(self): return self.record['payload_bytes']
    def save(self):
        self.record['updated_utc']=now()
        q=self.out/'network-receipt.tmp'
        q.write_text(json.dumps(self.record,ensure_ascii=False,indent=2)+'\n')
        q.replace(self.out/'network-receipt.json')
    def fetch(self,url,kind,tag,cap=base.ONE):
        base.valid_url(url)
        previous=[r for r in self.history+self.record['requests'] if r['url']==url]
        successful=[r for r in previous if r['status']=='ok']
        if successful:
            rec=successful[-1]
            if rec.get('cache_path'):
                data=Path(rec['cache_path']).read_bytes()
                if sha(data)!=rec['sha256']:raise ValueError('cached-response-changed')
                return data,dict(rec,cached_reuse=True)
            raise ValueError('v1-success-must-be-reused-without-network')
        if previous:
            last=previous[-1]
            if len(previous)>=2 or not (last.get('http_status')==429 or 'HTTP Error 429' in last.get('error','')):
                return None,dict(last,retry_not_eligible=True)
            since=datetime.datetime.fromisoformat(last['finished_utc']).timestamp()
            eligible=last.get('retry_after_utc_epoch',since+600)
            delay=max(0,eligible-time.time())
            if delay>30:raise Deferred('retry-after-not-yet-eligible:'+str(round(delay)))
            if delay:time.sleep(delay)
        for attempt in range(len(previous)+1,3):
            delay=max(0,1.05-(time.monotonic()-self.last))
            if delay:time.sleep(delay)
            entry={'url':url,'kind':kind,'tag':tag,'attempt':attempt,'started_utc':now(),'status':'pending','received_bytes':0}
            self.record['requests'].append(entry);self.save();self.last=time.monotonic()
            data=bytearray()
            try:
                opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()),base.Redirects())
                with opener.open(urllib.request.Request(url,headers={'User-Agent':base.UA,'Accept':'*/*'}),timeout=30) as response:
                    entry.update(final_url=base.valid_url(response.geturl()),http_status=response.status,
                                 content_type=response.headers.get_content_type())
                    if response.headers.get('Content-Length') and int(response.headers['Content-Length'])>cap:
                        raise ValueError('declared-response-over-bound')
                    while True:
                        size=min(16384,base.LIMIT-self.used,cap+1-len(data))
                        if size<=0:raise ValueError('acquisition-byte-bound')
                        chunk=response.read(size)
                        self.record['payload_bytes']+=len(chunk);entry['received_bytes']+=len(chunk);data.extend(chunk)
                        if len(data)>cap:raise ValueError('per-response-byte-bound')
                        if not chunk:break
                digest=sha(data);p=self.out/'raw'/ (sha(url.encode())+'.bin')
                p.write_bytes(data)
                entry.update(status='ok',sha256=digest,cache_path=str(p),finished_utc=now())
                self.save();return bytes(data),dict(entry)
            except urllib.error.HTTPError as err:
                entry.update(status='failed',http_status=err.code,error_type=type(err).__name__,
                             error=str(err)[:300],finished_utc=now(),retry_after_header=err.headers.get('Retry-After'))
                # Retain bounded error bytes and headers, including the rate-limit instruction.
                body=err.read(min(8192,base.LIMIT-self.used))
                self.record['payload_bytes']+=len(body);entry['received_bytes']+=len(body)
                p=self.out/'raw'/(sha((url+'#attempt'+str(attempt)).encode())+'.error.bin');p.write_bytes(body)
                entry.update(error_body_path=str(p),error_body_sha256=sha(body))
                if err.code==429:
                    header=entry['retry_after_header']
                    try: wait=max(0,float(header))
                    except (ValueError,TypeError):
                        try:wait=max(0,email.utils.parsedate_to_datetime(header).timestamp()-time.time())
                        except Exception:wait=600
                    entry['retry_after_utc_epoch']=time.time()+wait
                    self.save()
                    if attempt>=2 or wait>30:raise Deferred('HTTP429-backoff-recorded; retry remains bounded')
                    if wait:time.sleep(wait)
                    continue
                self.save();return None,dict(entry)
            except Deferred:raise
            except Exception as err:
                entry.update(status='failed',error_type=type(err).__name__,error=str(err)[:300],finished_utc=now())
                self.save();return None,dict(entry)
        raise AssertionError('unreachable')
    def api(self,host,params,tag):
        params={'action':'query','format':'json','formatversion':2,**params}
        data,rec=self.fetch('https://'+host+'/w/api.php?'+urllib.parse.urlencode(params),'metadata',tag)
        if data is None:return {},rec
        try:
            value=json.loads(data)
            if not isinstance(value,dict) or 'error' in value:raise ValueError('API-error-or-nonobject')
            return value,rec
        except Exception as err:return {'parse_error':str(err)[:200]},rec

def validate_candidate_bounds(protocol, out, pending=None):
    """Fail before networking if aggregate/per-seed bounds are inconsistent."""
    rules = protocol["rules"]
    limits = {name: rules[name] for name in
              ("max_seeds", "max_candidates", "max_candidates_per_seed")}
    if any(type(value) is not int or value < 1 for value in limits.values()):
        raise ValueError("candidate-bounds-must-be-explicit-positive-integers")
    keys = [seed["key"] for seed in protocol["seeds"]]
    if len(keys) != len(set(keys)) or len(keys) > limits["max_seeds"]:
        raise ValueError("candidate-seed-bound-or-identity")
    # Discovery visits every declared seed. Its worst-case capacity must fit
    # the explicitly declared aggregate; never silently enlarge that value.
    if len(keys) * limits["max_candidates_per_seed"] > limits["max_candidates"]:
        raise ValueError("inconsistent-aggregate-candidate-capacity")
    observed = {}
    for path in sorted((Path(out) / "metadata").glob("*.json")):
        item = json.loads(path.read_text())
        key = item["seed"]["key"]
        if key not in keys or path.stem != key or key in observed:
            raise ValueError("unexpected-existing-metadata-identity")
        observed[key] = len(item["candidates"])
    if pending is not None:
        key, count = pending
        if key not in keys or type(count) is not int or count < 0:
            raise ValueError("unexpected-pending-metadata")
        if key in observed and count != observed[key]:
            raise ValueError("existing-metadata-membership-is-immutable")
        observed[key] = count
    if any(count > limits["max_candidates_per_seed"] for count in observed.values()):
        raise ValueError("per-seed-candidate-bound-exceeded")
    if sum(observed.values()) > limits["max_candidates"]:
        raise ValueError("aggregate-candidate-bound-exceeded")
    return {"seed_count": len(keys), "metadata_entries": sum(observed.values()),
            "per_seed_limit": limits["max_candidates_per_seed"],
            "aggregate_limit": limits["max_candidates"]}


def discover_one(a,seed,old_dir,expand,protocol):
    target=a.out/'metadata'/(seed['key']+'.json')
    if target.exists():return json.loads(target.read_text())
    oldp=old_dir/'metadata'/(seed['key']+'.json')
    old=json.loads(oldp.read_text()) if oldp.exists() else {}
    article=old.get('article',{});receipts=[];names=[]
    title=seed['article_title'];mapped=title!=seed['seed']
    old_good=bool(old) and bool(old.get('metadata_receipts')) and old['metadata_receipts'][0].get('status')=='ok' and not mapped
    if not old_good:
        wiki,wr=a.api('en.wikipedia.org',{'prop':'pageimages|extracts|info','titles':title,'redirects':1,
            'piprop':'name|original','exintro':1,'explaintext':1,'inprop':'url'},seed['key']+'-lead-v3')
        pages=wiki.get('query',{}).get('pages',[]);article=pages[0] if pages else {};receipts.append(wr)
    lead=article.get('pageimage')
    if lead:names.append(lead if lead.startswith('File:') else 'File:'+lead)
    # Retain all v1 candidate order before any additionally declared top-ten results.
    names += [c['requested_file'] for c in old.get('candidates',[])]
    hits=[]
    if expand or not old:
        search,sr=a.api('commons.wikimedia.org',{'list':'search','srnamespace':6,'srlimit':10,
                   'srsearch':seed['commons_query'],'srprop':'snippet'},seed['key']+'-first10-v3')
        hits=search.get('query',{}).get('search',[])[:10];receipts.append(sr)
        names += [x['title'] for x in hits]
    names=list(dict.fromkeys(names))
    validate_candidate_bounds(protocol, a.out, (seed['key'], len(names)))
    old_info_ok=bool(old.get('metadata_receipts')) and bool(old['metadata_receipts'][-1]) and old['metadata_receipts'][-1].get('status')=='ok'
    found={base.canonical_file(c.get('canonical_file') or c.get('requested_file')):c for c in old.get('candidates',[]) if c.get('info') or old_info_ok}
    aliases={}
    for c in old.get('candidates',[]):
        if c.get('info') or old_info_ok:aliases[base.canonical_file(c['requested_file'])]=base.canonical_file(c.get('canonical_file') or c['requested_file'])
    missing=[n for n in names if aliases.get(base.canonical_file(n),base.canonical_file(n)) not in found]
    if missing:
        info,ir=a.api('commons.wikimedia.org',{'prop':'imageinfo','titles':'|'.join(missing),'redirects':1,
            'iiprop':'url|size|mime|sha1|extmetadata','iiextmetadatalanguage':'en','iiurlwidth':960},seed['key']+'-new-file-metadata-v3')
        receipts.append(ir)
        for item in info.get('query',{}).get('normalized',[])+info.get('query',{}).get('redirects',[]):
            aliases[base.canonical_file(item.get('from'))]=base.canonical_file(item.get('to'))
        for page in info.get('query',{}).get('pages',[]):
            im=page.get('imageinfo',[])
            found[base.canonical_file(page.get('title'))]={'canonical_file':page.get('title'),'file_page_id':page.get('pageid'),'info':im[0] if im else None}
    candidates=[]
    for i,n in enumerate(names):
        canonical=aliases.get(base.canonical_file(n),base.canonical_file(n));c=found.get(canonical,{})
        candidates.append({'index':i,'requested_file':n,'canonical_file':c.get('canonical_file'),
            'file_page_id':c.get('file_page_id'),'info':c.get('info'),
            'discovery':'article-lead' if lead and i==0 else 'preserved-v1-then-frozen-first10'})
    result={'schema':3,'seed':seed,'article':article,'candidates':candidates,'new_commons_search_order':hits,
      'acquired_utc':now(),'metadata_receipts':receipts,'v1_metadata_sha256':sha(oldp.read_bytes()) if old else None,'predictions':0}
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    return result

def main():
    p=argparse.ArgumentParser()
    for k in ['protocol','prior-index','previous','out']:p.add_argument('--'+k,type=Path,required=True)
    for k in ['protocol-sha','prior-sha']:p.add_argument('--'+k,required=True)
    p.add_argument('--phase',choices=['discover','fetch'],required=True)
    p.add_argument('--fetch-plan',type=Path)
    p.add_argument('--maximum-new-seeds',type=int,default=0)
    args=p.parse_args()
    if sha(args.protocol.read_bytes())!=args.protocol_sha or sha(args.prior_index.read_bytes())!=args.prior_sha:
        raise ValueError('frozen-input-changed')
    protocol=json.loads(args.protocol.read_text())
    if protocol['actual_candidate_model_predictions_on_new_sources']!=0 or len(protocol['seeds'])>140:
        raise ValueError('protocol-not-prospective-or-pool-over-limit')
    validate_candidate_bounds(protocol, args.out)
    for n in ['metadata','assets','asset-receipts','asset-receipts/history','raw']: (args.out/n).mkdir(parents=True,exist_ok=True)
    base.UA='PurelineQualityValidation/20261202 (+https://github.com/davidpovarsky/htrail; public-source study)'
    a=SerialAcquisition(args.out,args.previous,args.protocol_sha)
    try:
        if args.phase=='discover':
            new=0
            for seed in protocol['seeds']:
                if (args.out/'metadata'/(seed['key']+'.json')).exists():continue
                discover_one(a,seed,args.previous.parent,seed['key'] in protocol['expand_first10_keys'],protocol)
                new+=1
                print(json.dumps({'done_seed':seed['key'],'new':new,'payload_bytes':a.used,'predictions':0}),flush=True)
                if args.maximum_new_seeds and new>=args.maximum_new_seeds:break
        else:
            plan=json.loads(args.fetch_plan.read_text());prior=json.loads(args.prior_index.read_text())
            for choice in plan:
                name=choice['key']+'-c'+str(choice['candidate'])+'-w'+str(choice['width'])
                oldp=args.out/'asset-receipts'/(name+'.json')
                if oldp.exists():
                    old=json.loads(oldp.read_text())
                    if old.get('asset_path') and Path(old['asset_path']).exists():continue
                    (args.out/'asset-receipts/history'/(name+'-'+sha(oldp.read_bytes())[:12]+'.json')).write_bytes(oldp.read_bytes())
                base.fetch_selected(a,[choice],prior)
        a.save()
        summary={'schema':3,'status':'completed','phase':args.phase,'protocol_sha256':args.protocol_sha,
                 'metadata_seeds':len(list((args.out/'metadata').glob('*.json'))),
                 'payload_bytes':a.used,'predictions':0,'completed_utc':now()}
    except Deferred as err:
        a.save();summary={'schema':3,'status':'rate-limit-deferred','reason':str(err),'phase':args.phase,
         'metadata_seeds':len(list((args.out/'metadata').glob('*.json'))),'payload_bytes':a.used,'predictions':0,'at_utc':now()}
    (args.out/(args.phase+'-summary.json')).write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary),flush=True)
if __name__=='__main__':main()
