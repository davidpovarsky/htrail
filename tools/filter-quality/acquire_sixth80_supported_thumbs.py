#!/usr/bin/env python3
"""Prospective, same-source 128px -> publisher-supported 120px correction only."""
import argparse, datetime, hashlib, json
from pathlib import Path
import acquire_fifth80_public as base
from acquire_sixth80_v3_public import SerialAcquisition, Deferred

def sha(b): return hashlib.sha256(b).hexdigest()
def write_new(p,value):
    with p.open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2);f.write('\n')
def main():
    p=argparse.ArgumentParser()
    for k in ['out','previous','amendment','protocol','prior-index']:p.add_argument('--'+k,type=Path,required=True)
    for k in ['amendment-sha','protocol-sha']:p.add_argument('--'+k,required=True)
    p.add_argument('--phase',choices=['metadata','fetch'],required=True)
    p.add_argument('--batch-id',default='01')
    args=p.parse_args()
    if not args.batch_id.isdigit() or len(args.batch_id)!=2:raise ValueError('invalid-batch-id')
    metadata_path=args.out/('supported120-source-metadata.json' if args.batch_id=='01' else 'supported120-source-metadata-'+args.batch_id+'.json')
    if sha(args.amendment.read_bytes())!=args.amendment_sha or sha(args.protocol.read_bytes())!=args.protocol_sha:
        raise ValueError('frozen-acquisition-amendment-changed')
    am=json.loads(args.amendment.read_text())
    if am['requested_small_width']!=120 or am['candidate_predictions']!=0 or am['new_subjects']!=0:
        raise ValueError('invalid-size-only-amendment')
    base.UA='PurelineQualityValidation/20261202 (+https://github.com/davidpovarsky/htrail; public-source study)'
    a=SerialAcquisition(args.out,args.previous,args.protocol_sha)
    a.record.setdefault('prospective_amendments',{})[args.amendment_sha]=str(args.amendment)
    a.save()
    try:
        if args.phase=='metadata':
            names=[]
            for x in am['same_source_choices']:
                d=json.loads((args.out/'metadata'/(x['key']+'.json')).read_text())
                c=d['candidates'][x['candidate']]
                names.append(c['canonical_file'])
            names=list(dict.fromkeys(names))
            data,receipt=a.api('commons.wikimedia.org',{'prop':'imageinfo','titles':'|'.join(names),'redirects':1,
                'iiprop':'url|size|mime|sha1|extmetadata','iiextmetadatalanguage':'en','iiurlwidth':120},'same-source-supported120-metadata')
            write_new(metadata_path,{'data':data,'request':receipt,'amendment_sha256':args.amendment_sha,'predictions':0})
        else:
            data=json.loads((metadata_path).read_text())
            if data['amendment_sha256']!=args.amendment_sha or data['request']['status']!='ok':
                raise ValueError('thumbnail-metadata-not-verified')
            pages={base.canonical_file(p['title']):p for p in data['data'].get('query',{}).get('pages',[])}
            prior=json.loads(args.prior_index.read_text())
            old_hashes={x.get('sha256') for x in prior['rows'] if x.get('sha256')}
            for x in am['same_source_choices']:
                name=x['key']+'-c'+str(x['candidate'])+'-w120'
                dest=args.out/'asset-receipts'/(name+'.json')
                if dest.exists():continue
                meta=json.loads((args.out/'metadata'/(x['key']+'.json')).read_text());c=meta['candidates'][x['candidate']]
                page=pages.get(base.canonical_file(c['canonical_file']),{});images=page.get('imageinfo',[])
                if not images:raise ValueError('same-source-thumbnail-metadata-missing')
                info=images[0];old=c['info']
                if page.get('pageid')!=c['file_page_id'] or any(info.get(k)!=old.get(k) for k in ['sha1','width','height','mime']):
                    raise ValueError('same-source-identity-changed')
                url=base.valid_url(info.get('thumburl') or info['url'])
                data,receipt=a.fetch(url,'asset',x['key']+'-'+str(x['candidate'])+'-supported120')
                row={'schema':4,'choice':dict(x,width=120),'source':c,'publisher_thumbnail_info':info,
                     'request':receipt,'received_sha256':sha(data) if data is not None else None,
                     'prior_exact_hash_duplicate':data is not None and sha(data) in old_hashes,
                     'visual_label_review':'pending','predictions':0,'amendment_sha256':args.amendment_sha}
                if data is not None:
                    ext={'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp'}[info['mime']]
                    asset=args.out/'assets'/(name+ext);asset.write_bytes(data);row['asset_path']=str(asset)
                write_new(dest,row)
        a.save();print(json.dumps({'phase':args.phase,'status':'completed','payload_bytes':a.used,'predictions':0}),flush=True)
    except Deferred as error:
        a.save();print(json.dumps({'status':'rate-limit-deferred','reason':str(error),'predictions':0}),flush=True)
if __name__=='__main__':main()
