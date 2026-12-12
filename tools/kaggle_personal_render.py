# Executed only inside a private personal Kaggle GPU script, with PLAN injected.
import pathlib, subprocess, sys, json, shutil
subprocess.run([sys.executable,"-m","pip","install","--quiet","diffusers==0.35.1","transformers==4.53.3","accelerate==1.9.0","sentencepiece","imageio-ffmpeg"],check=True)
import torch
from diffusers import AutoencoderKLWan, WanPipeline
from diffusers.utils import export_to_video
if not torch.cuda.is_available():raise RuntimeError("GPU unavailable; refusing CPU or fake rendering.")
if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):raise RuntimeError("FFmpeg unavailable.")
model="Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
vae=AutoencoderKLWan.from_pretrained(model,subfolder="vae",torch_dtype=torch.float32)
dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
pipe=WanPipeline.from_pretrained(model,vae=vae,torch_dtype=dtype)
pipe.enable_model_cpu_offload()
root=pathlib.Path("/kaggle/working")
work=root/"shots";work.mkdir(exist_ok=True)
def cmd(*args):return subprocess.run(args,check=True,capture_output=True,text=True).stdout
def duration(p):return float(cmd("ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(p)).strip())
paths=[]
for i,prompt in enumerate(PLAN["prompts"]):
    raw=work/"raw.mp4";dest=work/f"shot-{i+1:02d}.mp4"
    frames=pipe(prompt=prompt,negative_prompt="cartoon, slideshow, static pose, blurry, distorted anatomy, watermark",height=512,width=288,num_frames=81,num_inference_steps=20,guidance_scale=5.0,generator=torch.Generator(device="cpu").manual_seed(2026+i)).frames[0]
    export_to_video(frames,str(raw),fps=16);del frames
    cmd("ffmpeg","-v","error","-y","-i",str(raw),"-an","-vf","fps=16,setsar=1","-frames:v","80","-c:v","libx264","-pix_fmt","yuv420p","-crf","23",str(dest))
    raw.unlink()
    if abs(duration(dest)-5)>0.08:raise RuntimeError("Invalid shot duration.")
    # Basic motion gate, not a perceptual identity or lip-sync score.
    hashes=cmd("ffmpeg","-v","error","-i",str(dest),"-vf","fps=2,scale=64:64","-f","framemd5","-")
    if len(set(line.split(",")[-1].strip() for line in hashes.splitlines() if line and not line.startswith("#")))<3:raise RuntimeError("Shot lacks frame variation.")
    paths.append(dest)
    print(f"Completed {len(paths)}/{len(PLAN['prompts'])} shots",flush=True)
listing=work/"concat.txt";listing.write_text("".join(f"file '{p}'\n" for p in paths))
output=root/"movie.mp4"
cmd("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(listing),"-c","copy","-movflags","+faststart",str(output))
if abs(duration(output)-PLAN["seconds"])>0.25:raise RuntimeError("Incomplete film.")
(root/"manifest.json").write_text(json.dumps({"id":PLAN["id"],"seconds":PLAN["seconds"],"shots":len(paths),"audio":False}))
