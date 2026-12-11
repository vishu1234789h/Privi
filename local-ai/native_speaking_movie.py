"""PRIVI native speaking-film pilot: approved fictional reference + generated dialogue
-> audio-conditioned video -> H.264/AAC movie. Reject unsupported shots instead of
substituting a cartoon or still. Intended to run under the private worker.
"""
import argparse,json,pathlib,shutil,sys
from speaking_video import approved_reference,speech_command,check_speech_coverage
from render_film import read_project,clip_duration,run

def validate(plan,shots):
    if plan.get("nativeSpeakingVideo") is not True:raise ValueError("Invalid native video plan")
    if not 1<=len(shots)<=6:raise ValueError("Select one to six speaking shots")
    if len(plan.get("scenes",[]))!=len(shots):raise ValueError("Invalid shots")
    refs=[]
    for s,shot in zip(plan["scenes"],shots):
        line=s.get("voiceLine","")
        if not isinstance(line,str) or not 1<=len(line.strip())<=160:
            raise ValueError("Each pilot shot needs 1–160 characters of dialogue")
        refs.append(approved_reference(plan,shot))
    return refs

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("project",type=pathlib.Path)
    p.add_argument("--out",type=pathlib.Path,required=True)
    p.add_argument("--wan",type=pathlib.Path,required=True)
    p.add_argument("--weights",type=pathlib.Path,required=True)
    p.add_argument("--voice-device",choices=["cuda","cpu"],default="cpu")
    a=p.parse_args()
    plan,shots=read_project(a.project);refs=validate(plan,shots)
    if not (a.wan/"generate.py").is_file() or not a.weights.is_dir():p.error("Model installation unavailable")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):p.error("Media encoder unavailable")
    a.out.mkdir(parents=True,exist_ok=False)
    from indic_voices import IndicVoiceEngine,choose
    import torch
    engine=IndicVoiceEngine(a.voice_device)
    for i,shot in enumerate(shots):
        index=shot.get("voice_index")
        if type(index) is not int or not 0<=index<18:index=choose(shot.get("voice_style"),shot.get("voice_language") or plan.get("lang","en-IN"))
        engine.synthesize(shot["narration"],index,a.out/f"voice-{i:04}.wav")
    del engine
    if torch.cuda.is_available():torch.cuda.empty_cache()
    for i,(shot,ref) in enumerate(zip(shots,refs)):
        voice=a.out/f"voice-{i:04}.wav"
        raw=a.out/f"generated-{i:04}.mp4"
        final=a.out/f"segment-{i:04}.mp4"
        duration=clip_duration(voice)
        if duration>15:raise ValueError("Dialogue exceeds 15-second pilot shot limit")
        prompt=shot["prompt"]+". Single visible speaker. Natural head motion, blinking and audio-aligned mouth movement. Cinematic lighting."
        run(speech_command(a.wan.resolve(),a.weights.resolve(),ref,voice.resolve(),raw.resolve(),prompt),cwd=a.wan.resolve())
        check_speech_coverage(clip_duration(raw),duration)
        # Keep real generated frames only. Do not extend the video with a still frame.
        run(["ffmpeg","-y","-i",raw,"-i",voice,"-map","0:v:0","-map","1:a:0",
             "-vf","scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24",
             "-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p",
             "-af","apad","-c:a","aac","-ar","48000","-ac","2","-shortest",final])
        check_speech_coverage(clip_duration(final),duration)
    listing=a.out/"concat.txt"
    listing.write_text("".join("file 'segment-%04d.mp4'\n"%i for i in range(len(shots))),encoding="utf-8")
    pending=a.out/"privi-cinematic.pending.mp4"
    run(["ffmpeg","-y","-f","concat","-safe","1","-i",listing,"-c","copy","-movflags","+faststart",pending])
    clip_duration(pending)
    pending.rename(a.out/"privi-cinematic.mp4")

if __name__=="__main__":main()
