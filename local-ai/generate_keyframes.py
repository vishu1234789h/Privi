"""Prepare or generate cinematic scene keyframes from an imported PRIVI project.
The local SDXL/IP-Adapter model must already be installed. No network download.
Single-character conditioning is supported. Multi-character identity composition
must be manually approved; it is not silently claimed as consistent.
"""
import argparse
import hashlib
import json
import pathlib
import re
from render_film import atomic_json,read_project,scene_references,file_digest

def plan_frames(project,reference_manifest):
    p,shots=read_project(project)
    refs=scene_references(reference_manifest,shots)
    names=[c["name"] for c in p.get("characters",[]) if isinstance(c,dict) and isinstance(c.get("name"),str)]
    result=[]
    for i,(shot,ref) in enumerate(zip(shots,refs),1):
        scene=p["scenes"][i-1]
        text=(str(scene.get("text",""))+" "+str(scene.get("voiceLine",""))).casefold()
        matches=[n for n in names if re.search(r"(?<!\w)"+re.escape(n.casefold())+r"(?!\w)",text)]
        speaker=scene.get("speaker")
        if speaker in names and speaker not in matches:matches.append(speaker)
        multi=len(matches)>1
        prompt=("Cinematic live-action film still, photorealistic people, natural anatomy, realistic environment, "
                "wide landscape composition, detailed lighting. "+shot["prompt"])
        result.append({"index":i,"prompt":prompt,"actors":matches,"reference":str(ref) if ref else None,
                       "reference_sha256":file_digest(ref) if ref else None,"multi_actor_review":multi,
                       "file":f"scene-{i:04}.png","status":"planned"})
    return result

def generate(frames,model,adapter,weight,out,device,steps,seed,progress=None):
    import torch
    from PIL import Image
    from diffusers import StableDiffusionXLPipeline
    if device=="cuda" and not torch.cuda.is_available():raise RuntimeError("CUDA unavailable")
    pipe=StableDiffusionXLPipeline.from_pretrained(str(model),local_files_only=True,use_safetensors=True,
            torch_dtype=torch.float16 if device=="cuda" else torch.float32).to(device)
    if any(f["reference"] and not f["multi_actor_review"] for f in frames):
        pipe.load_ip_adapter(str(adapter),subfolder="",weight_name=weight,local_files_only=True)
    adapter_loaded=any(f["reference"] and not f["multi_actor_review"] for f in frames)
    for f in frames:
        if f["multi_actor_review"]:
            f["status"]="requires_composed_reference";continue
        if adapter_loaded and not f["reference"]:
            # Avoid unconditioned input on an adapter-enabled pipeline.
            f["status"]="requires_scene_reference";continue
        kwargs={}
        if f["reference"]:
            with Image.open(f["reference"]) as im:kwargs["ip_adapter_image"]=im.convert("RGB")
            pipe.set_ip_adapter_scale(.65)
        gen=torch.Generator(device=device).manual_seed((seed+f["index"])%2**31)
        path=out/f["file"];tmp=path.with_suffix(".pending.png")
        try:
            with torch.inference_mode():
                image=pipe(prompt=f["prompt"],negative_prompt="cartoon, illustration, plastic skin, malformed anatomy, text, watermark",
                           width=1024,height=576,num_inference_steps=steps,guidance_scale=6.5,generator=gen,**kwargs).images[0]
            image.save(tmp,format="PNG");tmp.replace(path)
            f["status"]="generated";f["sha256"]=file_digest(path)
            if progress:progress(sum(x["status"]=="generated" for x in frames),len(frames))
        finally:tmp.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("project",type=pathlib.Path)
    p.add_argument("--references",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,default=pathlib.Path("privi-keyframes"))
    p.add_argument("--model",type=pathlib.Path)
    p.add_argument("--adapter",type=pathlib.Path)
    p.add_argument("--adapter-weight",default="ip-adapter-plus-face_sdxl_vit-h.safetensors")
    p.add_argument("--device",choices=["cuda","cpu"],default="cuda")
    p.add_argument("--steps",type=int,default=30)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--max-shots",type=int,default=12)
    a=p.parse_args()
    if not 10<=a.steps<=60 or not 1<=a.max_shots<=300 or not 0<=a.seed<2**31:p.error("Invalid inference bounds")
    if a.out.exists():p.error("Choose a new output directory")
    frames=plan_frames(a.project.resolve(),a.references.resolve())
    if len(frames)>a.max_shots:p.error("Explicitly increase --max-shots after reviewing compute requirements")
    a.out.mkdir(parents=True,exist_ok=False)
    atomic_json(a.out/"keyframe-plan.json",frames)
    if not a.model:print("Keyframes planned only; no inference performed.");return
    if not (a.model/"model_index.json").is_file() or not a.adapter or not (a.adapter/a.adapter_weight).is_file():p.error("Local SDXL and IP-Adapter installation required")
    try:generate(frames,a.model.resolve(),a.adapter.resolve(),a.adapter_weight,a.out,a.device,a.steps,a.seed)
    finally:atomic_json(a.out/"keyframe-plan.json",frames)
    mapping={str(f["index"]):f["file"] for f in frames if f["status"]=="generated"}
    atomic_json(a.out/"scene-references.json",mapping)
    print(f"{len(mapping)}/{len(frames)} keyframes generated. Review every image and compose missing multi-character scenes before video rendering.")
if __name__=="__main__":main()
