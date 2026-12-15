#!/usr/bin/env python3
"""Acquire a bounded public challenge set without invoking any classifier."""
from __future__ import annotations
import concurrent.futures, hashlib, html, io, json, re, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

ROOT=Path("/srv/pureline-poc/quality-20261128/independent-challenge")
REPO=Path("/mnt/development/projects/pureline-performance-20261128/tools/filter-quality")
ID_PREFIX="challenge"
AGENT="Pureline-QA/1.0 (+https://github.com/davidpovarsky/htrail; bounded public evaluation)"
SEEDS=[
("Apollo 11","allow","space-scene"),("Apollo 8","allow","group"),("Apollo 12","allow","group"),
("Wright brothers","allow","group"),("The Beatles","allow","group"),("Laurel and Hardy","allow","group"),
("The Great Wave off Kanagawa","allow","illustration"),("The Starry Night","allow","illustration"),
("Sunflowers (Van Gogh series)","allow","illustration"),("The Persistence of Memory","allow","illustration"),
("Mount Everest","allow","nature"),("Yosemite Valley","allow","nature"),("Monarch butterfly","allow","nature"),
("Hummingbird","allow","nature"),("Coffee","allow","object"),("Grand piano","allow","object"),
("Steam locomotive","allow","object"),("Hubble Space Telescope","allow","object"),
("Chess","allow","object"),("Golden Gate Bridge","allow","complex-scene"),
("Artemis II","block","group"),("The Supremes","block","group"),("Spice Girls","block","group"),
("ABBA","block","group"),("The Mamas & the Papas","block","group"),("Fleetwood Mac","block","group"),
("Little Mix","block","group"),("Destiny's Child","block","group"),("Blackpink","block","group"),
("Women in science","block","complex-scene"),("Mona Lisa","block","illustration"),
("Girl with a Pearl Earring","block","illustration"),("American Gothic","block","illustration"),
("Nighthawks (painting)","block","illustration"),("Dance at Le Moulin de la Galette","block","illustration"),
("The Birth of Venus","block","illustration"),("The Swing (Fragonard)","block","illustration"),
("The Child's Bath","block","illustration"),("A Sunday Afternoon on the Island of La Grande Jatte","block","illustration"),
("The Ballet Class","block","illustration")]

def fetch(url, maximum=5*1024*1024):
    for attempt in range(2):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":AGENT})
            with urllib.request.urlopen(req,timeout=25) as response:
                body=response.read(maximum+1)
                if len(body)>maximum:raise ValueError("source-byte-limit")
                return body
        except Exception:
            if attempt:raise
            time.sleep(1)
def api(domain,**params):
    return json.loads(fetch("https://"+domain+"/w/api.php?"+urllib.parse.urlencode(dict(format="json",**params))))
def main():
    ROOT.mkdir(parents=True,exist_ok=True);(ROOT/"images").mkdir(exist_ok=True)
    target=ROOT/"acquisition.json"
    assert not target.exists(),"Never overwrite acquired source identities"
    old=json.loads((REPO/"corpus/main.json").read_text())["rows"]+json.loads((REPO/"corpus/supplemental.json").read_text())["rows"]
    old_hashes={r["sha256"] for r in old}
    old_groups={r.get("source_group") for r in old}
    discovered=[];errors=[]
    for offset in range(0,len(SEEDS),10):
        batch=SEEDS[offset:offset+10]
        response=api("en.wikipedia.org",action="query",titles="|".join(x[0] for x in batch),
                    redirects=1,prop="pageimages",piprop="name|original|thumbnail",pithumbsize=512,pilicense="free")
        pages=response.get("query",{}).get("pages",{})
        aliases={r["from"]:r["to"] for r in response.get("query",{}).get("redirects",[])}
        normalized={r["from"]:r["to"] for r in response.get("query",{}).get("normalized",[])}
        by_title={p["title"]:p for p in pages.values()}
        for i,(title,expected,category) in enumerate(batch,offset):
            name=normalized.get(title,title);name=aliases.get(name,name);page=by_title.get(name,{})
            if not page.get("thumbnail") or not page.get("pageimage"):
                errors.append({"seed":title,"reason":"no-free-page-image"});continue
            discovered.append({"id":f"{ID_PREFIX}-{i+1:02d}","seed":title,"article_title":name,
                "article_url":"https://en.wikipedia.org/wiki/"+urllib.parse.quote(name.replace(" ","_")),
                "source_group":page["pageimage"],"source_url":page["thumbnail"]["source"],
                "original_source_url":page.get("original",{}).get("source"),
                "proposed_expected":expected,"proposed_category":category,
                "expected":None,"requires_visual_label_review":True})
        print(json.dumps({"stage":"metadata","discovered":len(discovered),"unavailable":len(errors)}),flush=True)
    metadata={}
    for offset in range(0,len(discovered),10):
        names=["File:"+r["source_group"] for r in discovered[offset:offset+10]]
        response=api("commons.wikimedia.org",action="query",titles="|".join(names),prop="imageinfo",
            iiprop="url|extmetadata",iiurlwidth=512)
        for p in response.get("query",{}).get("pages",{}).values():
            if p.get("imageinfo"):metadata[p["title"].removeprefix("File:").replace("_"," ")]=p["imageinfo"][0]
    def download(record):
        r=dict(record)
        try:
            info=metadata.get(r["source_group"].replace("_"," "),{})
            ext=info.get("extmetadata",{})
            fields={}
            for field in ["LicenseShortName","LicenseUrl","Artist","Credit","ImageDescription","ObjectName"]:
                value=ext.get(field,{}).get("value","")
                fields[field]=html.unescape(re.sub("<[^>]*>","",value))[:4000]
            if not fields["LicenseShortName"]:raise ValueError("license-metadata-unavailable")
            r["license"]=fields
            r["file_description_url"]=info.get("descriptionurl")
            # Publisher thumbnails are independent source images; no local transforms.
            width=128 if int(r["id"].split("-")[-1])%5==0 else 512
            if width==128:
                narrow=api("commons.wikimedia.org",action="query",titles="File:"+r["source_group"],
                    prop="imageinfo",iiprop="url",iiurlwidth=128)
                info2=next(p["imageinfo"][0] for p in narrow["query"]["pages"].values() if p.get("imageinfo"))
                r["source_url"]=info2.get("thumburl",info2["url"])
            content=fetch(r["source_url"],4*1024*1024)
            r["sha256"]=hashlib.sha256(content).hexdigest()
            if r["sha256"] in old_hashes or r["source_group"] in old_groups:raise ValueError("overlap-with-original-corpus")
            with Image.open(io.BytesIO(content)) as image:
                image.verify()
            with Image.open(io.BytesIO(content)) as image:
                r.update(width=image.width,height=image.height,mime=Image.MIME.get(image.format),source_format=image.format)
            r["bytes"]=len(content);r["path"]="images/"+r["id"]+".image"
            (ROOT/r["path"]).write_bytes(content)
            return r
        except Exception as error:return {"seed":r["seed"],"id":r["id"],"reason":type(error).__name__+":"+str(error)[:200]}
    good=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for r in pool.map(download,discovered):
            (errors if "reason" in r else good).append(r)
    seen=set();unique=[]
    for r in good:
        if r["sha256"] in seen:
            errors.append({"seed":r["seed"],"reason":"duplicate-within-new-set"});continue
        seen.add(r["sha256"]);unique.append(r)
    receipt={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),
        "actual_model_inference":False,"labels_frozen":False,"selection":"Forty public article seeds declared before any new-set model inference",
        "limitations":["Challenge sample is intentionally diverse but not a random sample of the internet.",
            "Proposed labels are publisher/content-policy categories, not identity judgments; visual review required before freezing.",
            "No unavailable/ambiguous image may be excluded based on a model result."],
        "seed_count":len(SEEDS),"rows":unique,"acquisition_failures":errors}
    target.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n")
    for batchno,start in enumerate(range(0,len(unique),12),1):
        batch=unique[start:start+12];sheet=Image.new("RGB",(1200,1120),"white");draw=ImageDraw.Draw(sheet)
        for pos,r in enumerate(batch):
            x=(pos%4)*300;y=(pos//4)*370
            with Image.open(ROOT/r["path"]) as image:
                thumb=ImageOps.contain(image.convert("RGB"),(280,310))
                sheet.paste(thumb,(x+(300-thumb.width)//2,y))
            draw.text((x+5,y+315),r["id"]+" "+r["article_title"][:28],fill="black")
            draw.text((x+5,y+335),r["proposed_expected"]+" / "+r["proposed_category"],fill="black")
            draw.text((x+5,y+350),f'{r["width"]}x{r["height"]}',fill="black")
        sheet.save(ROOT/f"contact-{batchno}.jpg",quality=90)
    print(json.dumps({"acquired":len(unique),"failures":errors,"receipt":str(target)}),flush=True)
if __name__=="__main__":main()
