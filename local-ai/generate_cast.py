"""Generate local, fictional photorealistic cast options using operator-installed SDXL.
No hosted inference, no downloads, and no claim of verified identity consistency.
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys
import unicodedata

from render_film import atomic_json

FIELDS=("name","role","age","face","skin","eyes","hair","build","height","clothes","notes")
POSES={"portrait":"head and shoulders portrait","full-body":"full length standing reference","three-quarter":"three-quarter view, relaxed posture"}
EMOTIONS={"neutral":"neutral expression","happy":"natural genuine smile","sad":"subtle sadness","angry":"restrained angry expression","fearful":"anxious expression"}
NEGATIVE="cartoon, anime, plastic skin, illustration, distorted face, extra limbs, text, watermark, low detail"
STYLES={"Realistic cinematic":"natural live-action movie casting photograph","Dark tactical action":"gritty tactical action film, realistic charcoal fabric and weathered costume details, dramatic contrast","Action thriller":"high tension live-action action thriller, natural athletic movement, realistic wardrobe and dramatic practical lighting","Horror realism":"grounded psychological horror film, muted tones, dramatic low-key lighting","Romantic cinematic":"warm naturalistic romantic cinema, refined wardrobe and soft film lighting","Epic fantasy":"live-action epic fantasy, believable period costume materials, cinematic lighting","Stylized animation":"realistic live-action reference for animated character design"}

def make_options(project,count=4,seed=42,pose="portrait",emotion="neutral"):
    if not isinstance(project,dict) or project.get("version")!=2:
        raise ValueError("A version 2 PRIVI project is required")
    cast=project.get("characters")
    if not isinstance(cast,list) or not 1<=len(cast)<=20:
        raise ValueError("Movie plan must contain 1–20 characters")
    if type(count) is not int or not 1<=count<=8 or type(seed) is not int or not 0<=seed<2**31:
        raise ValueError("Invalid candidate count or seed")
    if pose not in POSES or emotion not in EMOTIONS:
        raise ValueError("Unsupported pose or emotion")
    style=project.get("visualStyle") or "Realistic cinematic"
    if not isinstance(style,str) or style not in STYLES:raise ValueError("Unsupported visual style")
    result=[]
    seen=set()
    for raw in cast:
        if not isinstance(raw,dict) or not isinstance(raw.get("name"),str):
            raise ValueError("Invalid character")
        profile={k:unicodedata.normalize("NFC",raw[k]).strip()[:400] for k in FIELDS if isinstance(raw.get(k),str) and raw[k].strip()}
        name=profile.get("name","")
        key=name.casefold()
        if not key or key=="narrator" or key in seen:
            raise ValueError("Duplicate, reserved or empty character name")
        seen.add(key)
        identity=hashlib.sha256(json.dumps(profile,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:20]
        features=", ".join(k+": "+profile[k] for k in FIELDS if k!="name" and k in profile)
        prompt=("Photorealistic fictional movie character, cinematic portrait photography, natural skin texture, "
                "realistic anatomy, professional film lighting, "+features+". "+POSES[pose]+", "+EMOTIONS[emotion]+
                ". "+STYLES[style]+". Plain background, one person, preserve the described outfit.")
        for variant in range(count):
            variant_seed=(seed+int(identity[:8],16)+variant)%(2**31)
            result.append({"character_id":identity,"character":name,"variant":variant+1,"seed":variant_seed,
                           "pose":pose,"emotion":emotion,"visual_style":style,"profile":profile,"prompt":prompt,
                           "file":f"{identity}-{hashlib.sha256(style.encode()).hexdigest()[:8]}-{pose}-{emotion}-{variant_seed}.png"})
    return result

def generate(options,model,out,device,steps,progress=None):
    import torch
    from diffusers import StableDiffusionXLPipeline
    if device=="cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU unavailable. Use a compatible local GPU or explicitly select CPU.")
    pipeline=StableDiffusionXLPipeline.from_pretrained(
        str(model),local_files_only=True,use_safetensors=True,
        torch_dtype=torch.float16 if device=="cuda" else torch.float32
    ).to(device)
    for entry in options:
        target=out/entry["file"]
        tmp=target.with_suffix(".pending.png")
        try:
            generator=torch.Generator(device=device).manual_seed(entry["seed"])
            with torch.inference_mode():
                image=pipeline(prompt=entry["prompt"],negative_prompt=NEGATIVE,generator=generator,
                               height=1024,width=1024,num_inference_steps=steps,guidance_scale=6.5).images[0]
            image.save(tmp,format="PNG")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        entry["status"]="generated"
        if progress:progress(sum(x.get("status")=="generated" for x in options),len(options))
        print("Generated",target.name,flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project",type=pathlib.Path)
    parser.add_argument("--out",type=pathlib.Path,default=pathlib.Path("privi_cast"))
    parser.add_argument("--model",type=pathlib.Path,help="Operator-approved local SDXL Diffusers model directory")
    parser.add_argument("--count",type=int,default=4)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--pose",choices=POSES,default="portrait")
    parser.add_argument("--emotion",choices=EMOTIONS,default="neutral")
    parser.add_argument("--device",choices=["cuda","cpu"],default="cuda")
    parser.add_argument("--steps",type=int,default=30)
    args=parser.parse_args()
    if args.project.stat().st_size>2_000_000:
        parser.error("Movie plan exceeds 2 MB")
    if not 10<=args.steps<=60:
        parser.error("Choose 10–60 inference steps")
    options=make_options(json.loads(args.project.read_text(encoding="utf-8")),args.count,args.seed,args.pose,args.emotion)
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    for entry in options:entry["status"]="planned"
    atomic_json(out/"cast-options.json",options)
    if args.model is None:
        print("Cast options planned only. Supply an installed SDXL model to generate real images.")
        return
    model=args.model.resolve()
    if not (model/"model_index.json").is_file():
        parser.error("Local Diffusers model directory is missing model_index.json")
    try:generate(options,model,out,args.device,args.steps)
    finally:atomic_json(out/"cast-options.json",options)
    print("Review candidates and use approved image paths in the local renderer's --scene-references manifest.")

if __name__=="__main__":
    main()
