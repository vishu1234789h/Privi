# Executed only inside a private personal Kaggle GPU script, with PLAN injected.
import pathlib, subprocess, sys, json, shutil, os, gc, math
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
dialogue=PLAN.get("mode")=="dialogue"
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
# Release the video model before running the separate speech and face model.
if dialogue:
    del pipe,vae
    gc.collect();torch.cuda.empty_cache()
    # Personal/noncommercial Wav2Lip only. No hosted generation endpoint.
    subprocess.run([sys.executable,"-m","pip","install","--quiet","kokoro==0.9.4","soundfile","librosa==0.11.0","opencv-python-headless","espeakng-loader"],check=True)
    from kokoro import KPipeline
    import numpy as np
    import soundfile as sf
    from huggingface_hub import snapshot_download
    lips=pathlib.Path(snapshot_download("camenduru/Wav2Lip",revision="bfcd9263d1ccb60ab724f074e7c1b3555f6cb162",allow_patterns=["audio.py","hparams.py","inference.py","models/*.py","face_detection/**/*.py","checkpoints/wav2lip_gan.pth","checkpoints/s3fd-619a316812.pth"],local_dir=str(work/"wav2lip")))
    (lips/"temp").mkdir(exist_ok=True)
    (lips/"results").mkdir(exist_ok=True)
    shutil.copyfile(lips/"checkpoints/s3fd-619a316812.pth",lips/"face_detection/detection/sfd/s3fd.pth")
    # Upstream uses positional mel args that modern librosa no longer accepts.
    audio_py=lips/"audio.py";source=audio_py.read_text()
    source=source.replace("librosa.filters.mel(hp.sample_rate, hp.n_fft,", "librosa.filters.mel(sr=hp.sample_rate, n_fft=hp.n_fft,")
    audio_py.write_text(source)
    os.environ["TORCH_FORCE_WEIGHTS_ONLY_LOAD"]="1"
    voice_engine=KPipeline(lang_code="a",device="cpu")
    final=[];speaking=0
    for i,(base,shot) in enumerate(zip(paths,PLAN["shots"])):
        dest=work/f"final-{i+1:02d}.mp4"
        if shot["line"]:
            samples=[np.asarray(a,dtype=np.float32) for _,_,a in voice_engine(shot["line"],voice=shot["voice"],speed=1.0)]
            if not samples:raise RuntimeError("Dialogue synthesis returned no audio.")
            pcm=np.concatenate(samples)
            if not np.isfinite(pcm).all() or np.max(np.abs(pcm))<0.01:raise RuntimeError("Dialogue audio invalid.")
            wav=work/f"voice-{i+1:02d}.wav";sf.write(wav,pcm,24000)
            secs=duration(wav);speed=max(1.0,secs/4.65)
            if speed>1.25:raise RuntimeError("Dialogue too long for a five-second shot; shorten the line.")
            padded=work/f"speech-{i+1:02d}.wav"
            cmd("ffmpeg","-v","error","-y","-i",str(wav),"-af",f"atempo={speed:.5f},apad","-t","5.2","-ar","16000","-ac","1",str(padded))
            synced=work/f"sync-{i+1:02d}.mp4"
            # Wav2Lip accepts a moving video and actual generated speech, not a still.
            subprocess.run([sys.executable,"inference.py","--checkpoint_path",str(lips/"checkpoints/wav2lip_gan.pth"),"--face",str(base),"--audio",str(padded),"--outfile",str(synced),"--face_det_batch_size","8","--wav2lip_batch_size","32"],cwd=lips,check=True)
            if not synced.is_file() or duration(synced)<4.95:raise RuntimeError("Lip sync output incomplete.")
            source=synced;audio=padded;speaking+=1
            cmd("ffmpeg","-v","error","-y","-i",str(source),"-i",str(audio),"-map","0:v:0","-map","1:a:0","-t","5","-vf","fps=16,setsar=1","-c:v","libx264","-pix_fmt","yuv420p","-crf","23","-c:a","aac","-ar","48000","-ac","2",str(dest))
        else:
            cmd("ffmpeg","-v","error","-y","-i",str(base),"-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","5","-c:v","copy","-c:a","aac",str(dest))
        if abs(duration(dest)-5)>0.12:raise RuntimeError("Dialogue shot duration invalid.")
        hashes=cmd("ffmpeg","-v","error","-i",str(dest),"-an","-vf","fps=2,scale=64:64","-f","framemd5","-")
        if len(set(line.split(",")[-1].strip() for line in hashes.splitlines() if line and not line.startswith("#")))<3:raise RuntimeError("Dialogue shot lacks motion.")
        final.append(dest)
        print(f"Completed dialogue/assembly {len(final)}/{len(paths)} shots",flush=True)
    if not speaking:raise RuntimeError("No spoken dialogue rendered.")
    paths=final
listing=work/"concat.txt";listing.write_text("".join(f"file '{p}'\nduration 5\n" for p in paths))
output=root/"movie.mp4"
if dialogue:
    cmd("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(listing),"-map","0:v:0","-map","0:a:0","-c:v","copy","-af","aresample=async=1:first_pts=0,apad","-c:a","aac","-t",str(PLAN["seconds"]),"-movflags","+faststart",str(output))
else:
    cmd("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(listing),"-c","copy","-movflags","+faststart",str(output))
if abs(duration(output)-PLAN["seconds"])>0.25:raise RuntimeError("Incomplete film.")
manifest={"id":PLAN["id"],"seconds":PLAN["seconds"],"shots":len(paths),"audio":dialogue}
if dialogue:manifest.update(speaking_shots=speaking,lip_sync_engine="wav2lip")
(root/"manifest.json").write_text(json.dumps(manifest))
