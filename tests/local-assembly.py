import importlib.util, pathlib, tempfile, subprocess, json
spec=importlib.util.spec_from_file_location("render_film", pathlib.Path(__file__).resolve().parents[1]/"local-ai"/"render_film.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def run(args):subprocess.run(args,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
with tempfile.TemporaryDirectory() as temp:
    out=pathlib.Path(temp)
    for i in range(2):
        run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"color=c={'red' if i==0 else 'blue'}:s=320x180:r=24:d=0.5","-c:v","libx264","-pix_fmt","yuv420p",str(out/f"shot-{i:04}.mp4")])
        run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"sine=frequency={440+i*220}:duration=0.8",str(out/f"voice-{i:04}.wav")])
    original=m.assemble_segments([{"target_seconds":1.2},{"target_seconds":1.5}],out,True)
    assert original.is_file()
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(original)],text=True))
    assert {"video","audio"}=={x["codec_type"] for x in info["streams"]}
    assert 2.6<=float(info["format"]["duration"])<=2.9, info["format"]["duration"]
    run(["ffmpeg","-v","error","-i",str(original),"-f","null","-"])
    print("PASS: local clip assembly, scene timing, audio and video streams, decoding. Synthetic clips/tones, not AI inference.")
