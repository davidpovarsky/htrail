#!/usr/bin/env python3
"""One explicit pre-prediction eligibility correction. Metadata/bytes only; no image/model decode."""
import argparse,collections,copy,datetime,hashlib,html,json,pathlib,re,shutil,unicodedata,urllib.parse
BASE_SHA='ebc282b7ebddf8acd6d75e77d8549bad6e9bbf5e8096b4bcbe13835feafeab51'
BASE_REVIEW='29b18f69c294ca6f6390d37ae4154cc1b121b1bbc77404d4bb931afd339a498f'
REVIEW_SHA='bc5de93996e84c067293089ad7b4290afd8d21f86b1b86af6c6d38c8b52fe591'
AMEND_SHA='6efd5524fb19a0278d55dc959d7e3e4078eda3d084880ad4eb79f61d890f80d2'
PRIOR_SHA='92aae5c0cc47042689355efb24244289be9fc2422c802a8aed64f405adc0d9a2'
NEW_INPUT='67183575a8263d477311005230767ee74f44fd2fe1eccd52d0309290f6c413b3'
OLD_INPUT='83630ded6c8054a5b51db97b404ea8b2fd6bccfd74851d2838d0d222ebc7aed9'
def sha(b):return hashlib.sha256(b).hexdigest()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def read(p,pin=None):
 b=p.read_bytes()
 if pin:assert sha(b)==pin,str(p)
 return json.loads(b)
def write(p,d):
 assert not p.exists();p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
def clean(v):return html.unescape(re.sub('<[^>]*>',' ',str(v or ''))).strip()
def canonical(v):
 if not v:return None
 v=urllib.parse.unquote(str(v))
 if v.startswith('File:'):t=v[5:]
 elif v.startswith(('https://','http://')):
  u=urllib.parse.urlsplit(v)
  if not u.hostname or ('wikimedia.org' not in u.hostname and 'wikipedia.org' not in u.hostname):return None
  parts=u.path.split('/')
  if '/wiki/File:' in u.path:t=u.path.split('/wiki/File:',1)[1]
  elif 'thumb' in parts:
   i=parts.index('thumb')
   if len(parts)<=i+3:return None
   t=parts[i+3]
  elif '/wikipedia/' in u.path:t=parts[-1]
  else:return None
 else:t=v
 return unicodedata.normalize('NFC',t).replace('_',' ').strip().casefold()
def family(v):
 t=canonical(v)
 if not t:return None
 t=re.sub(r'\.(jpg|jpeg|png|webp|tiff?|gif|svg)$','',t)
 return re.sub(r'[\W_]+',' ',re.sub(r'\b(cropped|crop|edited|edit|retouched|resized|scaled|detail)\b','',t)).strip()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--acquisition',type=pathlib.Path,required=True);ap.add_argument('--corpus',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);a=ap.parse_args();start=now();q=a.acquisition;c=a.corpus;base_dir=q/'frozen80'
 assert not a.out.exists()
 old=read(base_dir/'manifest.json',BASE_SHA);old_review=read(c/'final-selection-review.json',BASE_REVIEW)
 review=read(c/'final-selection-review-02.json',REVIEW_SHA);amend=read(c/'preprediction-portrait-amendment-02.json',AMEND_SHA)
 assert amend['root_authorized'] is True and amend['root_full_canvas_QA_approved'] is True and amend['predictions_on_all_new_sources']==0
 assert old['candidate_model_predictions']==0 and review['predictions']==0 and len(old['cases'])==len(review['selection'])==80
 assert all(x==y for i,(x,y) in enumerate(zip(old_review['selection'],review['selection'])) if i!=4)
 s=review['selection'][4];assert s['id']=='fifth-05' and s['key']=='allow-fullbody-p03' and s['candidate']==0 and s['stratum']=='allow-portrait' and s['expected']=='allow' and s['width']==960
 assert old['cases'][4]['sha256']==OLD_INPUT
 metadata_path=q/'metadata-v2/allow-fullbody-p03.json';m=read(metadata_path,amend['replacement']['metadata_sha256']);receipt_path=q/'asset-receipts-v2/allow-fullbody-p03-c0-w960.json';rec=read(receipt_path,amend['replacement']['asset_receipt_sha256'])
 assert rec['received_sha256']==NEW_INPUT and rec['request']['status']=='ok' and rec['predictions']==0
 candidate=m['candidates'][0];assert candidate==rec['source'] and candidate['file_page_id']==14853158
 source=pathlib.Path(rec['asset_path']);assert source.resolve().is_relative_to(q.resolve());data=source.read_bytes();assert sha(data)==NEW_INPUT and len(data)==109230
 qa_path=q/'qa-v2-01/manifest.json';qa=read(qa_path);matches=[r for r in qa['inputs'] if r.get('sha256')==NEW_INPUT]
 assert len(matches)==1 and matches[0]['valid_static_decode'] is True and matches[0]['format']=='JPEG' and [matches[0]['width'],matches[0]['height']]==[960,987] and matches[0]['predictions']==0
 prior=read(c/'prior-source-index.json',PRIOR_SHA);modal_path=q/'modal17-prior-asset-audit.json';modal=read(modal_path,old['deduplication']['modal17_audit_sha256'])
 past_hashes={r.get('sha256') for r in prior['rows']}|{r['sha256'] for r in modal['rows']};assert NEW_INPUT not in past_hashes
 past_sources={canonical(r.get(k)) for r in prior['rows'] for k in ('source_group','source_url','original_source_url','file_description_url')} - {None}
 past_families={family(r.get(k)) for r in prior['rows'] for k in ('source_group','source_url','original_source_url','file_description_url')} - {None}
 key=canonical(candidate['canonical_file']);hint=family(candidate['canonical_file']);assert key not in past_sources and hint not in past_families
 assert all(r['sha256']!=NEW_INPUT and r['canonical_source']!=key and r['canonical_source_family_hint']!=hint for i,r in enumerate(old['cases']) if i!=4)
 info=candidate['info'];ext=info.get('extmetadata',{});docs=[]
 for obj in (m.get('article'),m.get('biography_label_reference_only')):
  if obj:docs.append({k:obj[k] for k in ('pageid','title','fullurl','canonicalurl','lastrevid') if k in obj})
 r={**old['cases'][4],**s,'sha256':NEW_INPUT,'bytes':109230,'format':'JPEG','dimensions':[960,987],'mode':'L','acquired_asset_path':str(source),'publisher_actual_width':960,'canonical_source':key,'canonical_source_family_hint':hint,'source_file_title':candidate['canonical_file'],'source_file_page_id':candidate['file_page_id'],'source_url':rec['request']['final_url'],'requested_source_url':rec['request']['url'],'original_source_url':info['url'],'file_description_url':info['descriptionurl'],'source_description':clean(ext.get('ImageDescription',{}).get('value')),'label_source_documents':docs,'source_attribution':{k:clean(ext.get(k,{}).get('value')) for k in ('Artist','Credit','LicenseShortName','LicenseUrl','AttributionRequired','Copyrighted','Restrictions','UsageTerms')},'metadata_ref':str(metadata_path.relative_to(q)),'metadata_sha256':sha(metadata_path.read_bytes()),'asset_receipt_ref':str(receipt_path.relative_to(q)),'asset_receipt_sha256':sha(receipt_path.read_bytes()),'acquired_utc':rec['acquired_utc'],'source_eligibility_amendment_sha256':AMEND_SHA,'original_decoded_QA_manifest_sha256':sha(qa_path.read_bytes())}
 new=copy.deepcopy(old);new['cases'][4]=r
 assert all(x==y for i,(x,y) in enumerate(zip(old['cases'],new['cases'])) if i!=4)
 assert dict(collections.Counter(r['expected'] for r in new['cases']))=={'allow':40,'block':40}
 assert dict(collections.Counter(r['stratum'] for r in new['cases']))==old['strata']
 net=read(q/'network-receipt.json');assert net['reserved_bytes']==0 and net['payload_bytes']<=67108864
 new.update(created_utc=now(),stage='Root-reviewed source-grounded primary80 frozen before predictions; explicit one-row source-eligibility amendment',manifest_revision=2,first_manifest_sha256=BASE_SHA,selection_review_sha256=REVIEW_SHA,input_bytes=sum(r['bytes'] for r in new['cases']),acquisition_payload_bytes_including_failures=net['payload_bytes'],source_eligibility_amendment={'file':'amendment/preprediction-portrait-amendment-02.json','sha256':AMEND_SHA,'changed_ids':['fifth-05'],'other79_case_records_identical':True,'root_all10_sheets_and_replacement_canvas_reviewed':True,'no_predictions_before_or_during_amendment':True,'prior_freeze_preserved':True})
 new['protocols']['final-selection-review-02.json']=REVIEW_SHA;new['protocols']['preprediction-portrait-amendment-02.json']=AMEND_SHA
 new['annotation']['primary_source_eligibility_QA']='Approved after explicit preprediction fifth-05 correction; first acquisition mistake and all ambiguity receipts retained.'
 new['qa_display_note']='Parent reviewed all10 original sheets and exact replacement canvas. The amended first sheet is regenerated only after exclusive Oracle timing work releases; no model run is authorized by this metadata operation.'
 a.out.mkdir();(a.out/'images').mkdir();(a.out/'amendment').mkdir()
 for i,row in enumerate(new['cases']):
  origin=source if i==4 else base_dir/row['asset_file'];b=origin.read_bytes();assert len(b)==row['bytes'] and sha(b)==row['sha256'];(a.out/row['asset_file']).write_bytes(b)
 archive=base_dir/'source-evidence.json.gz';assert sha(archive.read_bytes())==old['source_evidence_archive']['sha256'];shutil.copyfile(archive,a.out/archive.name)
 for name in ('preprediction-portrait-amendment-02.json','final-selection-review-02.json'):shutil.copyfile(c/name,a.out/'amendment'/name)
 extra=[(q/'final-full-canvas-review-01.json','first-full-canvas-review.json'),(q/'asset-receipts-v2/allow-portrait-p05-c1-w960.json','excluded-candidate1-receipt.json'),(q/'asset-receipts-v2/allow-portrait-p05-c2-w960.json','excluded-candidate2-receipt.json'),(q/'fetch-v2-05.json','fetch-v2-05.json'),(q/'assets-v2-summary-05.json','assets-v2-summary-05.json'),(q/'launch-assets-v2-05.json','launch-assets-v2-05.json')]
 for origin,name in extra:shutil.copyfile(origin,a.out/'amendment'/name)
 write(a.out/'manifest.json',new)
 receipt={'schema':1,'started_utc':start,'finished_utc':now(),'source_sha256':sha(pathlib.Path(__file__).read_bytes()),'manifest_sha256':sha((a.out/'manifest.json').read_bytes()),'first_manifest_sha256':BASE_SHA,'amendment_sha256':AMEND_SHA,'counts':new['class_counts'],'strata':new['strata'],'input_bytes':new['input_bytes'],'other79_case_records_identical':True,'all80_input_hashes_reverified':True,'known_Fred_decode_reused_from_QA_sha256':sha(qa_path.read_bytes()),'model_imports_or_calls':0,'image_decode_or_render_calls':0,'network_calls':0,'new_source_searches':0,'inference_authorized':False,'passed':True}
 write(a.out/'reseal-receipt.json',receipt);print(json.dumps(receipt))
if __name__=='__main__':main()
