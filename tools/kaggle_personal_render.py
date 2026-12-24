"""PRIVI private render script. Only movie.mp4 and its manifest persist on Kaggle."""
import base64
import gc
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap

WIDTH, HEIGHT, FPS = 288, 512, 16
NEGATIVE = ("cartoon, animation, still photograph, static image, slideshow, freeze frame, distorted face, "
            "deformed hands, double face, blurry eyes, closed eyes, writing, logo, watermark, subtitles, split screen")


def cmd(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def ff(*args):
    cmd("ffmpeg", "-nostdin", "-v", "error", "-y", *args)


def duration(path):
    return float(cmd("ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=nw=1:nk=1", str(path)).strip())


def prepare_voice(plan, work):
    # Prepare all lines first so incompatible voice selections don't waste a long GPU run.
    import numpy as np
    import soundfile as sf
    engines = {}
    files = {}
    for i, shot in enumerate(plan["shots"]):
        if not shot["line"]:
            continue
        if shot["attachment"] is not None:
            voice = work / f"voice-{i}.ogg"
            voice.write_bytes(base64.b64decode(plan["speech"][str(shot["attachment"])], validate=True))
        else:
            from kokoro import KPipeline
            dialect = shot["voice"][0]
            if dialect not in engines:
                engines[dialect] = KPipeline(lang_code=dialect, device="cpu")
            samples = [np.asarray(a, dtype=np.float32) for _, _, a in
                       engines[dialect](shot["line"], voice=shot["voice"], speed=1.0) if a is not None]
            if not samples:
                raise RuntimeError("Dialogue audio invalid")
            voice = work / f"voice-{i}.wav"
            sf.write(voice, np.concatenate(samples), 24000)
        speed = max(1.0, duration(voice)/4.7)
        if speed > 1.25:
            raise RuntimeError(f"Dialogue too long in shot {i+1}")
        padded = work / f"speech-{i}.wav"
        ff("-i", str(voice), "-af", f"atempo={speed:.5f},adelay=80:all=1,apad",
           "-t", "5.2", "-ar", "16000", "-ac", "1", str(padded))
        data, rate = sf.read(padded)
        if not np.isfinite(data).all() or np.max(np.abs(data)) < 0.01 or rate != 16000:
            raise RuntimeError("Dialogue audio invalid")
        files[i] = padded
    if not files:
        raise RuntimeError("No spoken dialogue rendered.")
    return files


def load_lips(work):
    from huggingface_hub import snapshot_download
    lips = Path(snapshot_download(
        "camenduru/Wav2Lip", revision="bfcd9263d1ccb60ab724f074e7c1b3555f6cb162",
        allow_patterns=["audio.py", "hparams.py", "inference.py", "models/*.py", "face_detection/*.py",
                        "face_detection/**/*.py", "checkpoints/wav2lip_gan.pth", "checkpoints/s3fd-619a316812.pth"],
        local_dir=str(work / "wav2lip")))
    (lips / "temp").mkdir(exist_ok=True)
    (lips / "results").mkdir(exist_ok=True)
    shutil.copyfile(lips / "checkpoints/s3fd-619a316812.pth", lips / "face_detection/detection/sfd/s3fd.pth")
    audio_py = lips / "audio.py"
    audio_py.write_text(audio_py.read_text().replace("librosa.filters.mel(hp.sample_rate, hp.n_fft,",
                                                    "librosa.filters.mel(sr=hp.sample_rate, n_fft=hp.n_fft,"))
    return lips


def motion_check(path):
    if abs(duration(path)-5) > .08:
        raise RuntimeError("Invalid shot duration")
    # Check decoded frame variation before subtitles, compression and audio are applied.
    import numpy as np
    frames = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-an", "-vf",
                             "fps=3,scale=64:64,format=gray", "-f", "rawvideo", "pipe:1"],
                            capture_output=True, check=True).stdout
    decoded = np.frombuffer(frames, dtype=np.uint8).reshape((-1, 4096)).astype(np.int16)
    if len(decoded) < 14 or (np.abs(np.diff(decoded, axis=0)).mean(axis=1) > 0.9).sum() < 5:
        raise RuntimeError("Shot lacks motion")


def motion(plan, work):
    import torch
    from PIL import Image
    from diffusers import AutoencoderKLWan, WanPipeline, WanVACEPipeline, UniPCMultistepScheduler
    from diffusers.utils import export_to_video
    portraits = {k: Image.open(io.BytesIO(base64.b64decode(v, validate=True))).convert("RGB")
                 for k, v in plan["assets"].items() if k != "score"}
    model = ("Wan-AI/Wan2.1-VACE-1.3B-diffusers" if portraits else "Wan-AI/Wan2.1-T2V-1.3B-Diffusers")
    vae = AutoencoderKLWan.from_pretrained(model, subfolder="vae", torch_dtype=torch.float32)
    if hasattr(vae, "enable_tiling"):
        vae.enable_tiling()
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    pipeline = WanVACEPipeline if portraits else WanPipeline
    pipe = pipeline.from_pretrained(model, vae=vae, torch_dtype=dtype)
    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=3.0)
    pipe.enable_model_cpu_offload()
    shots = []
    for i, prompt in enumerate(plan["prompts"]):
        raw, dest = work / "raw.mp4", work / f"shot-{i:02}.mp4"
        kwargs = {}
        if portraits:
            key = plan["shots"][i]["portrait"]
            if key:
                kwargs["reference_images"] = [portraits[key]]
        frames = pipe(prompt=prompt, negative_prompt=NEGATIVE, height=HEIGHT, width=WIDTH,
                      num_frames=81, num_inference_steps=24, guidance_scale=5.0,
                      generator=torch.Generator(device="cpu").manual_seed(2026+i), **kwargs).frames[0]
        export_to_video(frames, str(raw), fps=FPS)
        del frames
        ff("-i", str(raw), "-an", "-vf", "fps=16,setsar=1", "-frames:v", "80",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(dest))
        raw.unlink()
        motion_check(dest)
        shots.append(dest)
        print(f"PRIVI motion {i+1}/{len(plan['prompts'])}", flush=True)
    return shots


def sync(lips, source, speech, output):
    # Force safe checkpoint loading in this subprocess only. Input is a moving clip.
    subprocess.run([sys.executable, "inference.py", "--checkpoint_path", str(lips / "checkpoints/wav2lip_gan.pth"),
                    "--face", str(source), "--audio", str(speech), "--outfile", str(output),
                    "--face_det_batch_size", "8", "--wav2lip_batch_size", "32"],
                   cwd=lips, check=True, env={**os.environ, "TORCH_FORCE_WEIGHTS_ONLY_LOAD": "1"})
    if not output.is_file() or duration(output) < 4.95:
        raise RuntimeError("Lip sync output incomplete")


def caption_filter(work, index, line):
    # Dialogue is data only. No user string is interpolated into filter expressions.
    path = work / f"caption-{index}.txt"
    path.write_text("\n".join(textwrap.wrap(" ".join(line.split()), 26)), encoding="utf-8")
    return (f",drawtext=textfile={path}:expansion=none:fontcolor=white:fontsize=16:line_spacing=3:"
            "box=1:boxcolor=black@0.65:boxborderw=5:x=(w-text_w)/2:y=h*0.825-text_h/2:"
            "enable='between(t,0.08,4.82)'")


def assemble(plan, work, root, sources, speech, lips=None):
    dialogue = plan["mode"] == "dialogue"
    if len(sources)*5 != plan["seconds"] or (dialogue and not speech):
        raise RuntimeError("Incomplete shot list")
    # Keep audio on a separate sample-accurate timeline. Encoding AAC per shot introduces drift.
    pcm = work / "dialogue.pcm"
    paths = []
    with pcm.open("wb") as dest:
        for i, base in enumerate(sources):
            filters = "fps=16,setsar=1"
            if i in speech:
                source = work / f"synced-{i}.mp4"
                sync(lips, base, speech[i], source)
                if plan["captions"]:
                    filters += caption_filter(work, i, plan["shots"][i]["line"])
                samples = subprocess.run(["ffmpeg", "-v", "error", "-i", str(speech[i]), "-t", "5",
                                          "-f", "s16le", "-ac", "1", "-ar", "16000", "pipe:1"],
                                         check=True, capture_output=True).stdout
                if len(samples) != 160000:
                    raise RuntimeError("Invalid speech timing")
                dest.write(samples)
            else:
                source = base
                if dialogue:
                    dest.write(bytes(160000))
            part = work / f"ready-{i:02}.mp4"
            ff("-i", str(source), "-an", "-vf", filters, "-frames:v", "80", "-c:v", "libx264", "-pix_fmt",
               "yuv420p", "-crf", "20", "-maxrate", "1150k", "-bufsize", "2000k", str(part))
            if abs(duration(part)-5) > .08:
                raise RuntimeError("Incomplete synced shot")
            paths.append(part)
            print(f"PRIVI finishing {i+1}/{len(sources)}", flush=True)
    listing = work / "concat.txt"
    listing.write_text("".join(f"file '{p.name}'\nduration 5\n" for p in paths))
    inputs = ["-f", "concat", "-safe", "1", "-i", str(listing)]
    maps = ["-map", "0:v:0", "-c:v", "copy"]
    if dialogue:
        inputs += ["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", str(pcm)]
        if "score" in plan["assets"]:
            score = work / "midnight.mp3"
            score.write_bytes(base64.b64decode(plan["assets"]["score"], validate=True))
            inputs += ["-stream_loop", "-1", "-i", str(score)]
            fade = plan["seconds"]-1
            mix = (f"[2:a]volume=0.24,afade=t=out:st={fade}:d=1[bed];"
                   "[1:a][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[out]")
            inputs += ["-filter_complex", mix]
            maps += ["-map", "[out]"]
        else:
            maps += ["-map", "1:a:0"]
        maps += ["-c:a", "aac", "-ar", "48000", "-b:a", "96k", "-ac", "2"]
    output = root / "movie.mp4"
    ff(*inputs, *maps, "-t", str(plan["seconds"]), "-movflags", "+faststart", str(output))
    if abs(duration(output)-plan["seconds"]) > .12 or output.stat().st_size > 50*1024*1024:
        raise RuntimeError("Incomplete or oversized film")
    manifest = dict(id=plan["id"], seconds=plan["seconds"], shots=len(paths), audio=dialogue)
    if dialogue:
        manifest.update(speaking_shots=len(speech), lip_sync_engine="wav2lip")
    (root / "manifest.json").write_text(json.dumps(manifest))


def main(plan):
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("GPU unavailable")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg unavailable")
    packages = ["diffusers==0.35.1", "transformers==4.53.3", "accelerate==1.9.0",
                "huggingface-hub>=0.34,<1", "sentencepiece", "imageio-ffmpeg", "ftfy"]
    dialogue = plan["mode"] == "dialogue"
    if dialogue:
        packages += ["soundfile", "librosa==0.11.0", "opencv-python-headless"]
        if any(s["line"] and s["attachment"] is None for s in plan["shots"]):
            packages += ["kokoro==0.9.4", "espeakng-loader"]
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", *packages], check=True)
    root = Path("/kaggle/working")
    with tempfile.TemporaryDirectory(prefix="privi-") as tmp:
        work = Path(tmp)
        lips = load_lips(work) if dialogue else None
        files = prepare_voice(plan, work) if dialogue else {}
        gc.collect()
        sources = motion(plan, work)
        gc.collect()
        torch.cuda.empty_cache()
        assemble(plan, work, root, sources, files, lips)


if __name__ == "__main__":
    main(PLAN)
