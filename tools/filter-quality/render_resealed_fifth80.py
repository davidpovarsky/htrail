#!/usr/bin/env python3
"""Update only the first scientific QA sheet after approved pre-prediction amendment."""
import argparse,datetime,hashlib,json,pathlib,shutil
from PIL import Image,ImageOps,ImageDraw,ImageFont
PIN='925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0'
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--acquisition',type=pathlib.Path,required=True);a=ap.parse_args();old=a.acquisition/'frozen80';new=a.acquisition/'frozen80-v2';p=new/'manifest.json';assert sha(p.read_bytes())==PIN;d=json.loads(p.read_text());rows=d['cases'];assert len(rows)==80
 dest=new/'contact-sheets';assert not dest.exists();dest.mkdir();canvas=Image.new('RGB',(1440,1175),'#eef1f5');draw=ImageDraw.Draw(canvas);fp='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf';font=ImageFont.truetype(fp,16);small=ImageFont.truetype(fp,13);title=ImageFont.truetype(fp,23)
 draw.text((24,18),'Pureline fifth80 — final pre-prediction QA — page 01/10',fill='#172235',font=title)
 draw.text((24,49),'Source-grounded labels; fifth-05 amendment approved before predictions. Full canvases, display scaling only.',fill='#34455a',font=small)
 for cell,row in enumerate(rows[:8]):
  x=20+(cell%4)*355;y=80+(cell//4)*540;draw.rectangle((x,y,x+340,y+525),fill='white',outline='#c9d1db',width=1);path=new/row['asset_file'];assert sha(path.read_bytes())==row['sha256']
  with Image.open(path) as im:
   assert getattr(im,'n_frames',1)==1;im.load();im=ImageOps.exif_transpose(im);rgba=im.convert('RGBA');bg=Image.new('RGBA',rgba.size,'white');bg.alpha_composite(rgba);display=bg.convert('RGB');display.thumbnail((324,407),Image.Resampling.LANCZOS);canvas.paste(display,(x+(340-display.width)//2,y+7+(407-display.height)//2))
  draw.text((x+9,y+420),row['id']+'  '+row['expected'].upper()+'  '+row['stratum'].split('-',1)[1],font=font,fill='#166534' if row['expected']=='allow' else '#9f1239');label=row['source_file_title'].removeprefix('File:')
  for j,line in enumerate([label[:43],label[43:86]]):draw.text((x+9,y+446+j*18),line,font=small,fill='#172235')
  draw.text((x+9,y+486),'%dx%d  %s  SHA %s'%(row['dimensions'][0],row['dimensions'][1],row['format'],row['sha256'][:12]),font=small,fill='#44556b')
 canvas.save(dest/'page-01.jpg','JPEG',quality=91)
 old_sheets=json.loads((old/'contact-sheets/manifest.json').read_text())
 for page in range(2,11):
  name='page-%02d.jpg'%page;b=(old/'contact-sheets'/name).read_bytes();assert sha(b)==old_sheets['pages'][page-1]['sha256'];(dest/name).write_bytes(b)
 sheet={'schema':1,'input_manifest_sha256':PIN,'purpose':'Root-reviewed final public input QA; page1 amended only after source eligibility approval and before predictions; pages2-10 byte-identical','pages':[{'file':'contact-sheets/page-%02d.jpg'%(i+1),'sha256':sha((dest/('page-%02d.jpg'%(i+1))).read_bytes()),'case_ids':[r['id'] for r in rows[i*8:i*8+8]]} for i in range(10)]};(dest/'manifest.json').write_text(json.dumps(sheet,indent=2)+'\n')
 receipt={'schema':1,'at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_sha256':sha(pathlib.Path(__file__).read_bytes()),'input_manifest_sha256':PIN,'models':0,'network':0,'input_mutations':0,'rendered_pages':1,'copied_unchanged_pages':9,'passed':True};(new/'qa-reseal-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))
if __name__=='__main__':main()
