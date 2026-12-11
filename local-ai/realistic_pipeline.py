"""Actual staged film inference on a PRIVI-managed inference host.
No animation, stock images, still-frame extension or synthetic test-tone fallback.
All paths and model configuration come from the operator; project inputs are data.
"""
import argparse,hashlib,json,math,pathlib,re,shutil,subprocess,sys
from generate_cast import make_options,generate as generate_cast
from generate_keyframes import generate as generate_frames
from render_film import read_project,atomic_json,file_digest,clip_duration,run
from speaking_video import speech_command,check_speech_coverage

STYLES={"Realistic cinematic","Dark tactical action","Action thriller","Horror realism","Romantic cinematic","Epic fantasy"}
def load(path):
    return json.loads(path.read_text(encoding="utf-8"))
def plan(root):
    p,shots=read_project(root/"project.json")
    if p.get("visualStyle") not in STYLES:raise ValueError("Select a realistic cinematic style")
    if not 1<=len(shots)<=48:raise ValueError("Select 1–48 shots")
    make_options(p,count=4)
    if len(p["characters"])>8:raise ValueError("Use up to eight characters per film")
    for s in p["scenes"]:
        if not isinstance(s.get("text"),str) or not s["text"].strip() or not isinstance(s.get("voiceLine",""),str):raise ValueError("Invalid shot text")
        if len(s.get("voiceLine",""))>160:raise ValueError("Split long dialogue into short speaking shots")
    return p,shots

def report(root,stage,phase,completed,total):
    atomic_json(root/"stage-progress.json",{"stage":stage,"phase":phase,"completed":completed,"total":total})

def cast_stage(root,model,seed=42):
    p,_=plan(root)
    out=root/"cast"
    out.mkdir(exist_ok=False)
    options=make_options(p,4,seed,pose="full-body")
    report(root,"cast","Character candidates",0,len(options))
    generate_cast(options,model,out,"cuda",30,progress=lambda n,total:report(root,"cast","Character candidates",n,total))
    for x in options:
        if x.get("status")!="generated":raise RuntimeError("Candidate inference did not finish")
        x["sha256"]=file_digest(out/x["file"])
    atomic_json(out/"manifest.json",options)

def approval_stage(root,selection):
    options=load(root/"cast"/"manifest.json")
    p,_=plan(root)
    chosen={}
    names={c["name"] for c in p["characters"]}
    if not isinstance(selection,dict) or set(selection)!=names:raise ValueError("Approve exactly one generated candidate per character")
    for name,value in selection.items():
        matches=[x for x in options if x["character"]==name and x["file"]==value and x.get("status")=="generated"]
        if len(matches)!=1:raise ValueError("Invalid candidate selection")
        entry=matches[0];path=root/"cast"/entry["file"]
        if file_digest(path)!=entry["sha256"]:raise ValueError("Candidate changed")
        chosen[name]={"file":entry["file"],"sha256":entry["sha256"],"profile":entry["profile"],"seed":entry["seed"]}
    if (root/"approved.json").exists():
        if load(root/"approved.json")==chosen:return
        raise ValueError("Identity version already locked; create a new project version")
    atomic_json(root/"approved.json",chosen)

def locked(root):
    chosen=load(root/"approved.json")
    for entry in chosen.values():
        if file_digest(root/"cast"/entry["file"])!=entry["sha256"]:raise ValueError("Approved identity changed")
    return chosen

def shot_actor(scene,chosen):
    # Explicit cast assignment is required for multi-person shots. Never silently drop characters.
    names=[name for name in chosen if re.search(r"(?<!\w)"+re.escape(name)+r"(?!\w)",scene["text"],re.I)]
    speaker=scene.get("speaker")
    if speaker in chosen and speaker not in names:names.append(speaker)
    if len(names)>1:raise ValueError("Split multi-character shot into single-character coverage shots")
    if scene.get("voiceLine") and speaker not in chosen:raise ValueError("Select the speaking character")
    return names[0] if names else None

def scene_stage(root,model,adapter,weight):
    p,shots=plan(root);chosen=locked(root)
    out=root/"scenes";out.mkdir(exist_ok=False)
    frames=[]
    for i,(s,shot) in enumerate(zip(p["scenes"],shots),1):
        actor=shot_actor(s,chosen)
        ref=root/"cast"/chosen[actor]["file"] if actor else None
        prompt=shot["prompt"]+". Cinematic live-action film still, landscape framing."
        if actor:
            profile=chosen[actor]["profile"]
            prompt+=" Visible character: "+actor+". Preserve approved hair, body and outfit: "+str(profile.get("clothes",""))+"."
        else:prompt+=" Environment establishing shot, no people."
        frames.append({"index":i,"prompt":prompt,"reference":str(ref) if ref else None,"multi_actor_review":False,"file":f"scene-{i:04}.png","status":"planned","actor":actor})
    # Separate environment-only and reference-conditioned inference to avoid
    # feeding null conditioning to a loaded adapter.
    report(root,"scenes","Scene keyframes",0,len(frames))
    for group in ([f for f in frames if not f["reference"]],[f for f in frames if f["reference"]]):
        if group:generate_frames(group,model,adapter,weight,out,"cuda",30,42,progress=lambda *_:report(root,"scenes","Scene keyframes",sum(f["status"]=="generated" for f in frames),len(frames)))
    for f in frames:
        if f["status"]!="generated":raise RuntimeError("Scene inference did not finish")
        f["sha256"]=file_digest(out/f["file"])
    # Do not expose host-local paths.
    for f in frames:f.pop("reference",None)
    atomic_json(out/"manifest.json",frames)

def approve_scenes(root):
    frames=load(root/"scenes"/"manifest.json");_,shots=plan(root)
    if len(frames)!=len(shots):raise ValueError("Missing scene outputs")
    for f in frames:
        if f["status"]!="generated" or file_digest(root/"scenes"/f["file"])!=f["sha256"]:raise ValueError("Invalid scene")
    atomic_json(root/"scenes-approved.json",{"manifest_sha256":file_digest(root/"scenes"/"manifest.json")})

def video_stage(root,wan,ti2v,s2v,voice_device):
    p,shots=plan(root);locked(root)
    m=root/"scenes"/"manifest.json";frames=load(m)
    if load(root/"scenes-approved.json")["manifest_sha256"]!=file_digest(m):raise ValueError("Scene approval changed")
    for f in frames:
        if file_digest(root/"scenes"/f["file"])!=f["sha256"]:raise ValueError("Scene image changed")
    out=root/"video";out.mkdir(exist_ok=False)
    from indic_voices import IndicVoiceEngine,choose
    import torch
    # Audio first: use the selected voice's real generated dialogue, not test tones.
    speech=[i for i,s in enumerate(p["scenes"]) if s.get("voiceLine")]
    if speech:
        report(root,"video","Dialogue audio",0,len(speech))
        engine=IndicVoiceEngine(voice_device)
        for completed,i in enumerate(speech,1):
            shot=shots[i];index=shot.get("voice_index")
            if type(index) is not int or not 0<=index<18:index=choose(shot.get("voice_style"),shot.get("voice_language") or p.get("lang","en-IN"))
            engine.synthesize(shot["narration"],index,out/f"voice-{i:04}.wav")
            if clip_duration(out/f"voice-{i:04}.wav")>15:raise ValueError("Split dialogue into shots of up to 15 seconds")
            report(root,"video","Dialogue audio",completed,len(speech))
        del engine
        if torch.cuda.is_available():torch.cuda.empty_cache()
    result=[]
    report(root,"video","Moving video clips",0,len(shots))
    for i,(s,shot,f) in enumerate(zip(p["scenes"],shots,frames)):
        ref=root/"scenes"/f["file"];raw=out/f"raw-{i:04}.mp4";clip=out/f"clip-{i:04}.mp4";voice=out/f"voice-{i:04}.wav"
        if s.get("voiceLine"):
            cmd=speech_command(wan,s2v,ref,voice,raw,shot["prompt"]+". Natural speaking, blinking and head movement.")
        else:
            cmd=[sys.executable,str(wan/"generate.py"),"--task","ti2v-5B","--size","1280*704","--ckpt_dir",str(ti2v),"--offload_model","True","--convert_model_dtype","--t5_cpu","--prompt",shot["prompt"],"--image",str(ref),"--save_file",str(raw)]
        run(cmd,cwd=wan)
        seconds=clip_duration(raw)
        if voice.exists():check_speech_coverage(seconds,clip_duration(voice))
        command=["ffmpeg","-y","-i",raw]
        if voice.exists():command+=["-i",voice]
        else:command+=["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
        command+=["-map","0:v:0","-map","1:a:0","-vf","scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-af","apad","-c:a","aac","-ar","48000","-ac","2","-shortest",clip]
        run(command)
        if voice.exists():check_speech_coverage(clip_duration(clip),clip_duration(voice))
        validate_motion(clip)
        result.append({"index":i+1,"file":clip.name,"sha256":file_digest(clip),"duration":clip_duration(clip),"speaking":voice.exists()})
        report(root,"video","Moving video clips",i+1,len(shots))
    atomic_json(out/"manifest.json",result)

def validate_motion(clip):
    # A necessary (not sufficient) quality check: verify streams, duration and
    # multiple distinct decoded frames. Human performance needs visual review.
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(clip)],timeout=30))
    if not {"video","audio"}.issubset({s.get("codec_type") for s in info.get("streams",[])}):raise ValueError("Missing media streams")
    frames=subprocess.check_output(["ffmpeg","-v","error","-i",str(clip),"-t","4","-vf","fps=2,scale=64:36","-an","-f","framemd5","-"],timeout=60,text=True)
    hashes={line.rsplit(",",1)[-1].strip() for line in frames.splitlines() if line and not line.startswith("#")}
    if len(hashes)<3:raise ValueError("No useful frame variation; reject still output")

def assemble_stage(root):
    p,shots=plan(root);out=root/"video";entries=load(out/"manifest.json")
    if len(entries)!=len(shots):raise ValueError("Missing generated clips")
    for i,x in enumerate(entries):
        if x["file"]!=f"clip-{i:04}.mp4" or file_digest(out/x["file"])!=x["sha256"]:raise ValueError("Changed clip")
    listing=out/"concat.txt"
    listing.write_text("".join("file '"+x["file"]+"'\n" for x in entries),encoding="utf-8")
    pending=root/"movie.pending.mp4"
    report(root,"render","Movie assembly",0,3)
    try:
        run(["ffmpeg","-y","-f","concat","-safe","1","-i",listing,"-c","copy","-movflags","+faststart",pending])
        report(root,"render","Movie assembly",1,3)
        from movie_audio import make_score,scene_cues
        music=root/"score.wav";mixed=root/"mixed.pending.mp4"
        try:
            make_score(music,clip_duration(pending),p.get("genre",""),scene_cues(p["scenes"],entries))
            report(root,"render","Movie assembly",2,3)
            run(["ffmpeg","-y","-i",pending,"-i",music,"-filter_complex","[0:a][1:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]","-map","0:v:0","-map","[a]","-c:v","copy","-c:a","aac","-movflags","+faststart",mixed])
            validate_motion(mixed)
            if mixed.stat().st_size>50*1024*1024:raise ValueError("Movie exceeds Android export limit; use shorter shots")
            mixed.replace(root/"movie.mp4");report(root,"render","Movie assembly",3,3)
        finally:mixed.unlink(missing_ok=True)
    finally:pending.unlink(missing_ok=True)

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("root",type=pathlib.Path)
    a.add_argument("stage",choices=["cast","approve-cast","scenes","approve-scenes","video","render"])
    a.add_argument("--selection",type=pathlib.Path);a.add_argument("--sdxl",type=pathlib.Path);a.add_argument("--adapter",type=pathlib.Path)
    a.add_argument("--adapter-weight",default="ip-adapter-plus-face_sdxl_vit-h.safetensors")
    a.add_argument("--wan",type=pathlib.Path);a.add_argument("--ti2v",type=pathlib.Path);a.add_argument("--s2v",type=pathlib.Path);a.add_argument("--voice-device",choices=["cpu","cuda"],default="cpu")
    args=a.parse_args();root=args.root.resolve()
    if args.stage=="cast":cast_stage(root,args.sdxl)
    elif args.stage=="approve-cast":approval_stage(root,load(args.selection))
    elif args.stage=="scenes":scene_stage(root,args.sdxl,args.adapter,args.adapter_weight)
    elif args.stage=="approve-scenes":approve_scenes(root)
    elif args.stage=="video":video_stage(root,args.wan.resolve(),args.ti2v.resolve(),args.s2v.resolve(),args.voice_device)
    elif args.stage=="render":assemble_stage(root)
if __name__=="__main__":main()
