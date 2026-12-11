"""Optional local open-source film production. Run on your own GPU computer, not Render."""
import argparse,json,pathlib,re,subprocess,sys,shutil,math
CAST=["Investigator","Explorer","Spirit","Guardian","Detective","Hero"]
def run(args, cwd=None):
    subprocess.run([str(x) for x in args],cwd=cwd,check=True)
def read_project(path):
    p=json.loads(path.read_text(encoding="utf-8"))
    raw=p.get("story","").strip()
    if not raw or len(raw)>35000:raise ValueError("Story must contain 1 to 35000 characters")
    if p.get("version")==2 and isinstance(p.get("scenes"),list) and p["scenes"]:
        characters=p.get("characters",[])
        if not isinstance(characters,list) or len(characters)>20 or len(p["scenes"])>3000:raise ValueError("Invalid movie plan")
        def clean(x,n=400):return str(x or "").replace("\\n"," ").strip()[:n]
        cast="; ".join(", ".join(clean(c.get(k),100) for k in ("name","role","age","face","skin","eyes","hair","build","height","clothes","notes") if c.get(k)) for c in characters if isinstance(c,dict))
        prompts=[]
        for scene in p["scenes"]:
            if not isinstance(scene,dict):raise ValueError("Invalid scene")
            action=clean(scene.get("text"),2500)
            if not action:raise ValueError("Empty scene")
            speaker=clean(scene.get("speaker"),60) or "Narrator"
            dialogue=clean(scene.get("voiceLine"),1000)
            actor=next((c for c in characters if isinstance(c,dict) and c.get("name")==speaker),{})
            prompts.append({"narration":dialogue or action,"speaker":speaker,"voice_style":actor.get("voiceStyle",p.get("narrator")),"voice_index":actor.get("voice",p.get("narratorIndex")),"voice_language":actor.get("voiceLanguage",p.get("lang")),"target_seconds":scene.get("durationSeconds"),"background":clean(scene.get("background")),"music":p.get("music"),"prompt":"Photorealistic fictional cinematic "+clean(p.get("genre"),40)+". Cast continuity references: "+cast+". Location: "+clean(scene.get("background"))+". Lighting and weather: "+clean(scene.get("detail"))+". Camera: "+clean(scene.get("shot"))+". Visual treatment: "+clean(p.get("visualTreatment"))+". Action: "+action})
    else:
        cast=", ".join(CAST[i] for i in p.get("cast",[]) if type(i) is int and 0<=i<len(CAST))
        cast=(cast+" "+str(p.get("custom",""))[:300]).strip()
        chunks=[]; words=raw.split()
        for i in range(0,len(words),35):chunks.append(" ".join(words[i:i+35]))
        prompts=[{"narration":c,"prompt":"Photorealistic fictional cinematic "+str(p.get("genre","Horror"))[:30]+". Consistent cast: "+cast+". Show this scene visually: "+c} for c in chunks]
    return p,prompts
def clip_duration(path):
    seconds=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)],text=True))
    if not math.isfinite(seconds) or seconds<=0:raise ValueError("Invalid media duration: "+str(path))
    return seconds

def assemble_segments(shots,out,with_voice=False,bgm=None):
    """Join existing clips with optional speech and licensed music; no model inference."""
    segments=[]
    for i,shot in enumerate(shots):
        video=out/f"shot-{i:04}.mp4";final=out/f"segment-{i:04}.mp4"
        if not video.is_file():raise ValueError("Missing clip: "+str(video))
        clip_len=clip_duration(video)
        target=shot.get("target_seconds")
        if type(target) not in (int,float) or not math.isfinite(target) or target<=0:target=clip_len
        audio=out/f"voice-{i:04}.wav"
        if with_voice:
            if not audio.is_file():raise ValueError("Missing dialogue: "+str(audio))
            speech_len=clip_duration(audio)
        else:speech_len=0
        duration=max(clip_len,target,speech_len+.15)
        if duration>1800:raise ValueError("Scene duration exceeds 30 minutes")
        cmd=["ffmpeg","-y","-i",video]
        if with_voice:cmd+=["-i",audio]
        else:cmd+=["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
        cmd+=["-t",f"{duration:.6f}","-map","0:v:0","-map","1:a:0","-vf",
              f"scale=1280:704:force_original_aspect_ratio=decrease,pad=1280:704:(ow-iw)/2:(oh-ih)/2,fps=24,tpad=stop_mode=clone:stop_duration={duration:.6f}",
              "-af","apad","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-ar","48000","-ac","2",final]
        run(cmd);segments.append(final)
    listing=out/"concat.txt"
    listing.write_text("".join("file '"+x.name+"'\n" for x in segments),encoding="utf-8")
    original=out/"privi-cinematic.mp4"
    run(["ffmpeg","-y","-f","concat","-safe","1","-i",listing,"-c","copy","-movflags","+faststart",original])
    if bgm:
        mixed=out/"privi-cinematic-mixed.mp4"
        run(["ffmpeg","-y","-i",original,"-stream_loop","-1","-i",bgm.resolve(),"-filter_complex","[1:a]volume=0.13[music];[0:a][music]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]","-map","0:v:0","-map","[a]","-c:v","copy","-c:a","aac","-movflags","+faststart","-shortest",mixed])
        print("Created",mixed)
    print("Created",original,"duration:",round(clip_duration(original),2),"seconds. Extended scenes use a still-frame hold; no lip-sync is performed.")
    return original

def main():
    a=argparse.ArgumentParser()
    a.add_argument("project",type=pathlib.Path)
    a.add_argument("--out",type=pathlib.Path,default=pathlib.Path("privi_output"))
    a.add_argument("--wan",type=pathlib.Path,help="Installed Wan2.2 checkout")
    a.add_argument("--weights",type=pathlib.Path,help="Wan2.2-TI2V-5B weights")
    a.add_argument("--reference-image",type=pathlib.Path,help="Optional authorized fictional character reference")
    a.add_argument("--voice",type=pathlib.Path,help="Your own voice sample")
    a.add_argument("--indic",action="store_true",help="Generate individual dialogue with local Indic Parler-TTS")
    a.add_argument("--bgm",type=pathlib.Path,help="Optional licensed soundtrack file")
    a.add_argument("--consent",action="store_true",help="Confirm permission to synthesize this voice")
    a.add_argument("--language",choices=["en","hi"],default="en")
    a.add_argument("--voice-device",choices=["cpu","cuda"],default="cpu")
    a.add_argument("--max-shots",type=int,default=3,help="Explicit local compute limit")
    a.add_argument("--render",action="store_true",help="Actually run installed local AI; otherwise export shot plan")
    a.add_argument("--assemble-only",action="store_true",help="Assemble existing shot-NNNN.mp4 clips without AI inference")
    a.add_argument("--use-existing-dialogue",action="store_true",help="Use existing voice-NNNN.wav files during assembly or rendering")
    args=a.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    p,shots=read_project(args.project)
    (out/"shot-plan.json").write_text(json.dumps(shots,ensure_ascii=False,indent=2),encoding="utf-8")
    print(len(shots),"shots planned; all story text preserved. Target minutes:",p.get("length"))
    if args.render and args.assemble_only:raise SystemExit("Choose render or assemble-only, not both.")
    if not args.render and not args.assemble_only:return
    if args.assemble_only:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):raise SystemExit("Install FFmpeg and ffprobe.")
        if args.bgm and not args.bgm.is_file():raise SystemExit("Soundtrack not found.")
        if args.indic or args.voice:raise SystemExit("Assembly uses existing dialogue files; do not select a speech model.")
        assemble_segments(shots,out,args.use_existing_dialogue,args.bgm)
        return
    print("Experimental local renderer: target runtime, lip-sync and actor consistency are not guaranteed. Named Indic voices require model access; a supplied cloned voice sample applies to all narration.")
    if len(shots)>args.max_shots:raise SystemExit("Shot count exceeds limit; explicitly increase --max-shots or split project.")
    if not args.wan or not args.weights:raise SystemExit("Install Wan and supply --wan and --weights.")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):raise SystemExit("Install FFmpeg and ffprobe.")
    if sum(bool(x) for x in (args.indic,args.voice,args.use_existing_dialogue))>1:raise SystemExit("Select one source of dialogue.")
    if args.bgm and not args.bgm.is_file():raise SystemExit("Soundtrack file not found.")
    if args.voice and (not args.consent or not args.voice.is_file()):raise SystemExit("Voice sample and consent required.")
    wan=args.wan.resolve();weights=args.weights.resolve()
    if not (wan/"generate.py").is_file() or not weights.is_dir():raise SystemExit("Wan installation or weights missing.")
    if args.reference_image and not args.reference_image.is_file():raise SystemExit("Reference image not found.")
    if args.indic:
        from indic_voices import IndicVoiceEngine,choose
        import torch
        engine=IndicVoiceEngine(args.voice_device)
        for i,shot in enumerate(shots):
            index=shot.get("voice_index")
            if type(index) is not int or not 0<=index<18:index=choose(shot.get("voice_style"),shot.get("voice_language") or p.get("lang","en-IN"))
            engine.synthesize(shot["narration"],index,out/f"voice-{i:04}.wav")
            print(f"Speech {i+1}/{len(shots)} ready",flush=True)
        del engine
        if torch.cuda.is_available():torch.cuda.empty_cache()
    if args.voice:
        import torch,torchaudio
        if args.language=="en":
            from chatterbox.tts import ChatterboxTTS
            model=ChatterboxTTS.from_pretrained(device=args.voice_device)
        else:
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
            model=ChatterboxMultilingualTTS.from_pretrained(device=args.voice_device)
        for i,shot in enumerate(shots):
            kwargs={"audio_prompt_path":str(args.voice.resolve())}
            if args.language!="en":kwargs["language_id"]=args.language
            wav=model.generate(shot["narration"],**kwargs)
            torchaudio.save(str(out/f"voice-{i:04}.wav"),wav.cpu(),model.sr)
        del model
        if torch.cuda.is_available():torch.cuda.empty_cache()
    for i,shot in enumerate(shots):
        video=out/f"shot-{i:04}.mp4"
        cmd=[sys.executable,wan/"generate.py","--task","ti2v-5B","--size","1280*704","--ckpt_dir",weights,"--offload_model","True","--convert_model_dtype","--t5_cpu","--prompt",shot["prompt"],"--save_file",video]
        if args.reference_image:cmd+=["--image",args.reference_image.resolve()]
        run(cmd,cwd=wan)
        print(f"Generated clip {i+1}/{len(shots)}",flush=True)
    assemble_segments(shots,out,bool(args.voice or args.indic or args.use_existing_dialogue),args.bgm)
if __name__=="__main__":main()
