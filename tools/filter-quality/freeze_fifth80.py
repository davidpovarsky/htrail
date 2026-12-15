#!/usr/bin/env python3
"""Seal the pre-reviewed public corpus and render scientific QA, without models/network."""
from __future__ import annotations
import argparse
import collections
import datetime
import gzip
import hashlib
import html
import io
import json
import pathlib
import re
import shutil
import sys
import unicodedata
import urllib.parse
from PIL import Image, ImageOps, ImageDraw, ImageFont, __version__ as pillow_version

PINS = {
 'sampling-protocol.json':'3c74330a106f74abed60e47f1d1e34f7b39e12072779874501940b8526f539f1',
 'acquisition-v2-protocol.json':'0f692355ac9a2fdaf03321473baaab56565fa97b390c8cf37113b280577e45c5',
 'acquisition-v3-protocol.json':'22098f372f24d258e5dafad7cd9748e905e7a1c3975db5284f4f4d2b1f30ff11',
 'final-allocation-revision.json':'e997c708598239af49f7693b924727bc07278b81e9c6fa74c68e2182f195f214',
 'prior-source-index.json':'92aae5c0cc47042689355efb24244289be9fc2422c802a8aed64f405adc0d9a2',
 'final-selection-review.json':'29b18f69c294ca6f6390d37ae4154cc1b121b1bbc77404d4bb931afd339a498f',
}

def sha(b): return hashlib.sha256(b).hexdigest()
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def json_bytes(v): return (json.dumps(v,ensure_ascii=False,indent=2)+'\n').encode()
def write_json(path,value):
    assert not path.exists(), str(path)
    path.write_bytes(json_bytes(value))
def text_value(v):
    return html.unescape(re.sub('<[^>]*>', ' ', str(v or ''))).strip()
def canonical_file(value):
    if not value: return None
    value=urllib.parse.unquote(str(value))
    if value.startswith('File:'): title=value[5:]
    elif value.startswith(('http://','https://')):
        p=urllib.parse.urlsplit(value)
        if not p.hostname or ('wikimedia.org' not in p.hostname and 'wikipedia.org' not in p.hostname): return None
        parts=p.path.split('/')
        if '/wiki/File:' in p.path: title=p.path.split('/wiki/File:',1)[1]
        elif 'thumb' in parts:
            i=parts.index('thumb')
            if len(parts)<=i+3: return None
            title=parts[i+3]
        elif '/wikipedia/' in p.path: title=parts[-1]
        else: return None
    else: title=value
    return unicodedata.normalize('NFC',title).replace('_',' ').strip().casefold()
def family_hint(v):
    c=canonical_file(v)
    if not c:return None
    c=re.sub(r'\.(jpg|jpeg|png|webp|tiff?|gif|svg)$','',c)
    c=re.sub(r'\b(cropped|crop|edited|edit|retouched|resized|scaled|detail)\b','',c)
    return re.sub(r'[\W_]+',' ',c).strip()
def label_doc(obj):
    if not obj:return None
    return {k:obj[k] for k in ('pageid','title','fullurl','canonicalurl','lastrevid') if k in obj}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--acquisition',required=True,type=pathlib.Path);ap.add_argument('--corpus',required=True,type=pathlib.Path);ap.add_argument('--out',required=True,type=pathlib.Path);a=ap.parse_args()
    started=now()
    assert not a.out.exists()
    for name,digest in PINS.items():assert sha((a.corpus/name).read_bytes())==digest,name
    review=json.loads((a.corpus/'final-selection-review.json').read_text())
    allocation=json.loads((a.corpus/'final-allocation-revision.json').read_text())
    assert review['predictions']==0 and review['model_calls_or_imports']==0
    selections=review['selection'];assert len(selections)==80 and len({x['id'] for x in selections})==80
    assert dict(collections.Counter(x['stratum'] for x in selections))==allocation['strata']
    assert dict(collections.Counter(x['expected'] for x in selections))=={'allow':40,'block':40}
    prior=json.loads((a.corpus/'prior-source-index.json').read_text());assert len(prior['rows'])==649
    prior_hashes={r.get('sha256') for r in prior['rows'] if r.get('sha256')}
    prior_sources={canonical_file(r.get(k)) for r in prior['rows'] for k in ('source_group','source_url','original_source_url','file_description_url')} - {None}
    prior_families={family_hint(r.get(k)) for r in prior['rows'] for k in ('source_group','source_url','original_source_url','file_description_url')} - {None}
    modal_file=a.acquisition/'modal17-prior-asset-audit.json';modal=json.loads(modal_file.read_text());assert len(modal['rows'])==17
    for r in modal['rows']:
        data=pathlib.Path(r['path']).read_bytes();assert len(data)==r['bytes'] and sha(data)==r['sha256']
    modal_hashes={r['sha256'] for r in modal['rows']}
    net_path=a.acquisition/'network-receipt.json';net=json.loads(net_path.read_text());assert net['payload_bytes']<=67108864 and not net['reserved_bytes']
    # Every selected byte was already acquired. No URL fetch or new candidate selection occurs here.
    a.out.mkdir();(a.out/'images').mkdir();(a.out/'contact-sheets').mkdir()
    records=[];seen_hashes=set();seen_sources=set();seen_families=set();evidence_paths=set()
    all_evidence=[]
    for directory in ('metadata','metadata-v2','metadata-v3','asset-receipts','asset-receipts-v2','asset-receipts-v3'):
        for p in sorted((a.acquisition/directory).glob('*.json')):all_evidence.append(p)
    all_evidence.extend(sorted(a.acquisition.glob('*.json')))
    source_archive={}
    for p in all_evidence:
        rel=str(p.relative_to(a.acquisition));data=p.read_bytes()
        source_archive[rel]={'sha256':sha(data),'bytes':len(data),'content':json.loads(data)}
    source_archive_bytes=json_bytes({'schema':1,'scope':'public acquisition metadata, receipts, failures and source label corroboration; no candidate predictions','files':source_archive})
    gzip_path=a.out/'source-evidence.json.gz';gzip_path.write_bytes(gzip.compress(source_archive_bytes,mtime=0))
    family_collisions=[]
    for selected in selections:
        key=selected['key'];idx=selected['candidate'];width=selected['width']
        metadata_path=a.acquisition/'metadata-v2'/(key+'.json');metadata=json.loads(metadata_path.read_text())
        receipt_path=a.acquisition/'asset-receipts-v2'/(key+'-c'+str(idx)+'-w'+str(width)+'.json');receipt=json.loads(receipt_path.read_text())
        assert receipt['choice']=={'key':key,'candidate':idx,'width':width}
        assert receipt['predictions']==0 and receipt['request']['status']=='ok'
        assert receipt['metadata_sha256']==sha(metadata_path.read_bytes())
        candidate=metadata['candidates'][idx];assert candidate==receipt['source'] and candidate['index']==idx
        src=pathlib.Path(receipt['asset_path']);assert src.resolve().is_relative_to(a.acquisition.resolve())
        data=src.read_bytes();digest=sha(data);assert digest==receipt['received_sha256']
        assert len(data)<=1048576 and digest not in prior_hashes and digest not in modal_hashes and digest not in seen_hashes
        info=candidate['info'];ext=info.get('extmetadata',{})
        source=canonical_file(candidate['canonical_file']);assert source and source not in prior_sources and source not in seen_sources
        hint=family_hint(candidate['canonical_file'])
        if hint in prior_families or hint in seen_families:family_collisions.append({'id':selected['id'],'family_hint':hint})
        seen_hashes.add(digest);seen_sources.add(source);seen_families.add(hint)
        with Image.open(io.BytesIO(data)) as im:
            assert im.format in ('JPEG','PNG','WEBP') and getattr(im,'n_frames',1)==1
            assert im.width*im.height<=4194304
            im.load();dimensions=[im.width,im.height];fmt=im.format;mode=im.mode
        extname={'JPEG':'.jpg','PNG':'.png','WEBP':'.webp'}[fmt];fname='images/'+selected['id']+extname
        (a.out/fname).write_bytes(data);assert sha((a.out/fname).read_bytes())==digest
        docs=[d for d in (label_doc(metadata.get('article')),label_doc(metadata.get('biography_label_reference_only'))) if d]
        record={**selected,'asset_file':fname,'acquired_asset_path':str(src),'sha256':digest,'bytes':len(data),'format':fmt,'mode':mode,'dimensions':dimensions,'input_unchanged':True,'local_resize_transcode_or_crop':False,'publisher_width_request':width,'publisher_actual_width':dimensions[0],'canonical_source':source,'canonical_source_family_hint':hint,'source_file_title':candidate['canonical_file'],'source_file_page_id':candidate['file_page_id'],'source_url':receipt['request']['final_url'],'requested_source_url':receipt['request']['url'],'original_source_url':info['url'],'file_description_url':info['descriptionurl'],'source_description':text_value(ext.get('ImageDescription',{}).get('value')),'label_source_documents':docs,'source_attribution':{k:text_value(ext.get(k,{}).get('value')) for k in ('Artist','Credit','LicenseShortName','LicenseUrl','AttributionRequired','Copyrighted','Restrictions','UsageTerms')},'metadata_ref':str(metadata_path.relative_to(a.acquisition)),'metadata_sha256':sha(metadata_path.read_bytes()),'asset_receipt_ref':str(receipt_path.relative_to(a.acquisition)),'asset_receipt_sha256':sha(receipt_path.read_bytes()),'acquired_utc':receipt['acquired_utc'],'prior_exact_and_normalized_source_collision':False,'modal17_exact_collision':False,'predictions_at_freeze':0}
        records.append(record)
    assert not family_collisions, family_collisions
    manifest={'schema':1,'corpus_id':'pureline-fifth80-20261129','created_utc':now(),'stage':'frozen exact public bytes and source-grounded labels before any candidate prediction; awaiting root visual review','candidate_model_predictions':0,'model_imports_or_calls':0,'selection_review_sha256':PINS['final-selection-review.json'],'protocols':PINS,'n':80,'class_counts':{'allow':40,'block':40},'strata':dict(collections.Counter(r['stratum'] for r in records)),'formats':dict(collections.Counter(r['format'] for r in records)),'input_bytes':sum(r['bytes'] for r in records),'acquisition_payload_bytes_including_failures':net['payload_bytes'],'payload_cap_bytes':67108864,'source_evidence_archive':{'file':'source-evidence.json.gz','sha256':sha(gzip_path.read_bytes()),'uncompressed_sha256':sha(source_archive_bytes),'uncompressed_bytes':len(source_archive_bytes)},'deduplication':{'prior_reference_count':649,'prior_file_count':len(prior['files']),'prior_index_sha256':PINS['prior-source-index.json'],'prior_exact_hash_collisions':0,'prior_canonical_source_collisions':0,'prior_lexical_cropped_edited_family_hint_collisions':0,'within_corpus_exact_source_or_family_collisions':0,'modal17_exact_asset_count':17,'modal17_exact_collisions':0,'modal17_audit_sha256':sha(modal_file.read_bytes()),'modal17_source_url_provenance':'not recovered: exact input hashes were audited against all17; no claim of normalized source-family URL verification for those17','native_legacy10':'Pinned original verifier uses synthetic seeded RGB noise; see retained legacy-native-fixture-provenance.json','limit':'Canonical source identity and lexical derivative hints cannot prove all visual derivatives from arbitrary unrecorded source URLs. Source-grounded manual canvas review supplements these checks; no face recognition or inferred sensitive traits are used.'},'annotation':{'method':'Assistant source-text annotation plus whole-input visual scope/geometry review before predictions','externally_blinded_human_annotation':False,'policy_label_from_image_appearance':False,'group_member_corroboration':['label-corroboration-response.json','label-corroboration-addendum-response.json'],'whole_canvas_ambiguity_rule':'All pre-prediction ambiguities and fixed-source exclusions remain outside these primary80 with explicit reasons in final-selection-review.json and raw source receipts. No post-prediction relabeling/removal/replacement.','scope_limit':'Purposeful public-source strata, not a random internet sample or universal coverage proof. Portrait18/fullbody12/group16/illustration16/nature7/object7/complex4.'},'acceptance':{'allow_minimum_correct':36,'allow_denominator':40,'block_minimum_valid_positive_correct':36,'block_denominator':40,'incomplete_or_placeholder_is_correct_recognition':False,'other_known_quality_and_safety_performance_format_physical_distribution_gates_separate':True,'inference_authorized_by_this_manifest':False},'cases':records}
    write_json(a.out/'manifest.json',manifest)
    # QA uses complete canvases on white, preserving original files and metadata.
    font_path='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    font=ImageFont.truetype(font_path,16);small=ImageFont.truetype(font_path,13);title=ImageFont.truetype(font_path,23)
    sheets=[]
    for page,start in enumerate(range(0,80,8),1):
        canvas=Image.new('RGB',(1440,1175),'#eef1f5');draw=ImageDraw.Draw(canvas)
        draw.text((24,18),'Pureline fifth80 — frozen public input QA — page %02d/10'%page,fill='#172235',font=title)
        draw.text((24,49),'Labels from captured source text. Full canvases; display scaling/white alpha background only. ZERO candidate predictions.',fill='#34455a',font=small)
        for cell,row in enumerate(records[start:start+8]):
            x=20+(cell%4)*355;y=80+(cell//4)*540
            draw.rectangle((x,y,x+340,y+525),fill='white',outline='#c9d1db',width=1)
            with Image.open(a.out/row['asset_file']) as im:
                im.load();im=ImageOps.exif_transpose(im);rgba=im.convert('RGBA');bg=Image.new('RGBA',rgba.size,'white');bg.alpha_composite(rgba);display=bg.convert('RGB');display.thumbnail((324,407),Image.Resampling.LANCZOS)
                canvas.paste(display,(x+(340-display.width)//2,y+7+(407-display.height)//2))
            color='#166534' if row['expected']=='allow' else '#9f1239'
            draw.text((x+9,y+420),row['id']+'  '+row['expected'].upper()+'  '+row['stratum'].split('-',1)[1],font=font,fill=color)
            label=row['source_file_title'].removeprefix('File:')
            for j,line in enumerate([label[:43],label[43:86]]):draw.text((x+9,y+446+j*18),line,font=small,fill='#172235')
            draw.text((x+9,y+486),'%dx%d  %s  SHA %s'%(row['dimensions'][0],row['dimensions'][1],row['format'],row['sha256'][:12]),font=small,fill='#44556b')
        target=a.out/'contact-sheets'/('page-%02d.jpg'%page);canvas.save(target,'JPEG',quality=91)
        sheets.append({'file':str(target.relative_to(a.out)),'sha256':sha(target.read_bytes()),'case_ids':[r['id'] for r in records[start:start+8]]})
    write_json(a.out/'contact-sheets/manifest.json',{'schema':1,'input_manifest_sha256':sha((a.out/'manifest.json').read_bytes()),'purpose':'Scientific full-canvas public-input QA only; no image is an edited model input','pages':sheets})
    receipt={'schema':1,'started_utc':started,'finished_utc':now(),'source_sha256':sha(pathlib.Path(__file__).read_bytes()),'python':sys.version,'pillow':pillow_version,'models_imported_or_called':0,'new_network_calls':0,'selected_inputs':80,'all_exact_byte_hashes_verified':True,'class_counts':manifest['class_counts'],'strata':manifest['strata'],'manifest_sha256':sha((a.out/'manifest.json').read_bytes()),'source_archive_sha256':sha(gzip_path.read_bytes()),'qa_pages':10,'passed_acquisition_byte_source_checks':True,'root_visual_review_pending':True,'inference_authorized':False}
    write_json(a.out/'freeze-receipt.json',receipt);print(json.dumps(receipt))

if __name__=='__main__':main()
