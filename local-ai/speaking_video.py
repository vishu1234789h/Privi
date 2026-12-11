"""Real speech-driven video adapter for PRIVI's existing Wan worker.
No still-image or cartoon fallback. Reference IDs are server-bundled assets only.
"""
import pathlib,re,sys,subprocess,math

ROOT=pathlib.Path(__file__).resolve().parents[1]/"public"

def approved_reference(plan,shot,root=ROOT):
    name=shot.get("speaker")
    matches=[c for c in plan.get("characters",[]) if isinstance(c,dict) and c.get("name")==name]
    if len(matches)!=1:raise ValueError("Speaking shot needs exactly one approved character")
    actor=matches[0]
    if actor.get("referenceAttached"):raise ValueError("Native pilot accepts bundled approved references only")
    preset=actor.get("photoPreset","")
    if not isinstance(preset,str) or not re.fullmatch(r"hd[1-8]",preset):
        raise ValueError("Choose an HD reference for the speaking character")
    path=root/("cast-hd-"+preset[2:]+".png")
    if not path.is_file():raise ValueError("Approved reference file missing")
    return path

def speech_command(wan,weights,reference,audio,output,prompt):
    return [sys.executable,str(wan/"generate.py"),"--task","s2v-14B","--size","1024*704",
            "--ckpt_dir",str(weights),"--offload_model","True","--t5_cpu",
            "--prompt",str(prompt)[:4000],"--image",str(reference),"--audio",str(audio),
            "--start_from_ref","--save_file",str(output)]

def check_speech_coverage(video_seconds,audio_seconds):
    if not all(math.isfinite(x) and x>0 for x in (video_seconds,audio_seconds)):
        raise ValueError("Invalid generated duration")
    if video_seconds+0.12<audio_seconds:
        raise ValueError("Speech-driven video ends before the dialogue. Retry; no frozen-frame padding.")
