import pathlib,json,importlib.util,hashlib,re,html,os
root=pathlib.Path('/mnt/development/projects/pureline-performance-v5-20261128')
out=pathlib.Path('/srv/pureline-poc/quality-20261128/fifth80-acquisition-20261129-01')
p=root/'tools/filter-quality/acquire_fifth80_public.py'
spec=importlib.util.spec_from_file_location('public_acquisition',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
prior=json.loads((root/'tools/filter-quality/corpus/fifth80/prior-source-index.json').read_text())
known={m.canonical_file(x.get(k)) for x in prior['rows'] for k in ['source_group','source_url','original_source_url','file_description_url']}
known.discard(None)
prot=json.loads((root/'tools/filter-quality/corpus/fifth80/sampling-protocol.json').read_text())
plan=[];overview=[];rejected=[];selected=set()
def txt(x):return html.unescape(re.sub('<[^>]+>',' ',x or ''))
for st in prot['strata']:
 n=0
 for i,seed in enumerate(st['primary_seeds'],1):
  key=st['id']+'-p'+str(i).zfill(2)
  meta=json.loads((out/'metadata'/(key+'.json')).read_text());chosen=None
  for c in meta['candidates']:
   info=c['info'];reason=None;canonical=m.canonical_file(c['canonical_file'])
   if not info:reason='no-file-metadata'
   elif canonical in known:reason='prior-source-duplicate'
   elif canonical in selected:reason='new-source-duplicate'
   elif info.get('mime') not in ['image/jpeg','image/png','image/webp']:reason='unsupported-source-type'
   else:
    ext=info.get('extmetadata',{})
    lic=txt(ext.get('LicenseShortName',{}).get('value',''))
    nonfree=ext.get('NonFree',{}).get('value','').lower()
    if nonfree in ['true','yes','1'] or not any(s in lic.lower() for s in ['public domain','cc by','cc0']):
     reason='license-not-yet-supported-by-explicit-metadata'
   if reason:
    rejected.append({'key':key,'candidate':c['index'],'file':c['canonical_file'],'reason':reason})
    continue
   chosen=c;break
  if chosen is None:
   overview.append({'key':key,'seed':seed,'no_metadata_eligible_candidate':True})
   continue
  n+=1
  w=128 if n<=2 else 960
  plan.append({'key':key,'candidate':chosen['index'],'width':w})
  selected.add(m.canonical_file(chosen['canonical_file']))
  info=chosen['info'];ext=info.get('extmetadata',{})
  overview.append({'key':key,'seed':seed,'expected':st['expected'],'category':st['category'],
   'candidate':chosen['index'],'file':chosen['canonical_file'],'width_requested':w,
   'source_dimensions':[info.get('width'),info.get('height')],
   'license':txt(ext.get('LicenseShortName',{}).get('value','')),
   'description':txt(ext.get('ImageDescription',{}).get('value',''))[:2200],
   'source_credit':txt(ext.get('Credit',{}).get('value',''))[:500],
   'article_title':meta['article'].get('title'),'article_extract':meta['article'].get('extract','')[:1800],
   'file_description_url':info.get('descriptionurl'),'mime':info.get('mime'),'visual_review':'pending'})
for name,value in [('fetch-primary-01.json',plan),('first-selection-overview.json',overview),('metadata-selection-rejections.json',rejected)]:
 b=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
 dest=out/name;assert not dest.exists();dest.write_bytes(b);os.chown(dest,1002,1002)
print(json.dumps({'plan_sha256':hashlib.sha256((out/'fetch-primary-01.json').read_bytes()).hexdigest(),
 'n':len(plan),'overview':overview,'rejections':rejected},ensure_ascii=False))
