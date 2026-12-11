"""Import a PRIVI browser-exported realistic package on a trusted local workstation.
Validates images, strips metadata, and generates per-shot reference mapping.
No inference or network access is performed here.
"""
import argparse
import base64
import binascii
import hashlib
import io
import json
import pathlib
import tempfile
import os
import unicodedata
from render_film import atomic_json, read_project

MAX_PACKAGE=48*1024*1024
MAX_IMAGE=4*1024*1024
STYLES={"Realistic cinematic","Dark tactical action","Horror realism","Romantic cinematic","Epic fantasy","Stylized animation"}

def key(name):
    return unicodedata.normalize("NFC",name).strip().casefold()

def import_package(source,out):
    from PIL import Image,ImageOps
    if source.stat().st_size>MAX_PACKAGE:raise ValueError("Package exceeds 48 MB")
    data=json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or data.get("format")!="privi-realistic-package-v1":raise ValueError("Unsupported package")
    plan=data.get("plan")
    if not isinstance(plan,dict) or plan.get("version")!=2:raise ValueError("Invalid movie plan")
    cast=plan.get("characters");refs=data.get("references")
    if not isinstance(cast,list) or not 1<=len(cast)<=20 or not isinstance(refs,list) or len(refs)!=len(cast):raise ValueError("Invalid cast or reference list")
    if plan.get("visualStyle") not in STYLES:raise ValueError("Invalid visual style")
    names={}
    for c in cast:
        if not isinstance(c,dict) or not isinstance(c.get("name"),str) or not 1<=len(c["name"])<=60:raise ValueError("Invalid cast name")
        k=key(c["name"])
        if not k or k=="narrator" or k in names:raise ValueError("Duplicate or reserved character name")
        names[k]=c["name"]
    if out.exists():raise ValueError("Output directory already exists; choose a new directory")
    out.parent.mkdir(parents=True,exist_ok=True)
    total=0
    with tempfile.TemporaryDirectory(prefix=".privi-import-",dir=out.parent) as work:
        root=pathlib.Path(work)/"package";root.mkdir(mode=0o700)
        images=root/"references";images.mkdir(mode=0o700)
        approved={}
        for r in refs:
            if not isinstance(r,dict) or not isinstance(r.get("character"),str) or not isinstance(r.get("image"),str):raise ValueError("Invalid reference")
            k=key(r["character"])
            if k not in names or k in approved:raise ValueError("Unexpected or duplicate character reference")
            header,sep,encoded=r["image"].partition(",")
            formats={"data:image/png;base64":"PNG","data:image/jpeg;base64":"JPEG","data:image/webp;base64":"WEBP"}
            if not sep or header not in formats or len(encoded)>MAX_IMAGE*4//3+8:raise ValueError("Invalid image encoding")
            try:raw=base64.b64decode(encoded,validate=True)
            except binascii.Error as e:raise ValueError("Invalid image encoding") from e
            total+=len(raw)
            if not 0<len(raw)<=MAX_IMAGE or total>32*1024*1024:raise ValueError("Image size limit exceeded")
            with Image.open(io.BytesIO(raw)) as im:
                if im.format!=formats[header] or im.width*im.height>16000000 or getattr(im,"n_frames",1)!=1:raise ValueError("Invalid image type, dimensions or animation")
                im=ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((1536,1536))
                digest=hashlib.sha256(raw).hexdigest()
                filename=hashlib.sha256(k.encode()).hexdigest()[:16]+".jpg"
                im.save(images/filename,format="JPEG",quality=92,optimize=True)
            approved[k]={"name":names[k],"file":"references/"+filename,"source_sha256":digest}
        if set(approved)!=set(names):raise ValueError("Missing approved reference")
        atomic_json(root/"movie-plan.json",plan)
        _,shots=read_project(root/"movie-plan.json")
        mapping={}
        for i,shot in enumerate(shots,1):
            speaker=key(shot.get("speaker","Narrator"))
            if speaker in approved:mapping[str(i)]=approved[speaker]["file"]
            else:
                # Narration shots with multiple named characters need an explicit scene reference.
                matches=[k for k in names if k in shot.get("narration","").casefold()]
                if len(matches)==1:mapping[str(i)]=approved[matches[0]]["file"]
        atomic_json(root/"approved-cast.json",list(approved.values()))
        atomic_json(root/"scene-references.json",mapping)
        atomic_json(root/"shot-plan.json",shots)
        os.rename(root,out)
    return len(shots),len(mapping)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("package",type=pathlib.Path)
    p.add_argument("--out",type=pathlib.Path,default=pathlib.Path("privi-imported"))
    a=p.parse_args()
    shots,refs=import_package(a.package.resolve(),a.out.resolve())
    print(f"Imported {shots} shots, {refs} single-character references. Review unassigned and multi-character scenes before rendering.")
    print("Run render_film.py with movie-plan.json and --scene-references scene-references.json on your installed AI workstation.")
if __name__=="__main__":main()
