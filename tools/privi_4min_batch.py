"""Run in Kaggle after loading the working WanPipeline as pipe.
Text-to-video visual film; no reference conditioning or lip sync.
"""
from pathlib import Path
import subprocess, shutil, time
GROUPS = [
'arrives at the deserted station|checks his watch|walks past empty benches|studies the broken timetable|hears a strange noise|turns toward the tracks',
'steps onto the empty platform|notices flickering lights|looks down the rails|spots a distant silhouette|calls into the darkness|backs away cautiously',
'enters a dim waiting room|searches beneath a bench|finds an old ticket|examines a dusty photograph|sees a shadow move|rushes back outside',
'walks toward a closed ticket booth|peers through the glass|finds an abandoned lantern|raises the lantern|hears footsteps behind him|turns around in fear',
'follows a light along the platform|stops at a dark doorway|looks inside the corridor|moves through the corridor|notices a reflection in a window|retreats from the reflection',
'runs toward the station exit|finds the gate locked|pulls at the gate|hears a train approaching|turns toward the platform|slowly walks back',
'watches a distant train headlight|shields his eyes|sees an empty carriage stop|approaches the open carriage door|peers into the carriage|steps back in horror',
'runs along the platform|finds the exit gate open|rushes through the gate|looks back at the station|watches the lights go out|walks into the early morning mist',
]
ACTIONS=[a for g in GROUPS for a in g.split('|')]
FPS,SECONDS=16,5
WIDTH,HEIGHT=288,512
MAX_NEW_SHOTS=48
NEGATIVE='cartoon, blurry, distorted face, extra limbs, text, watermark, frozen pose'
ACTOR='Photorealistic Indian man in his early thirties, short black hair, trimmed beard, black jacket and dark trousers'
def run(args):
    return subprocess.run(args,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True).stdout
def duration(path):
    return float(run(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(path)]).strip())
def valid_shot(path):
    try:return path.is_file() and abs(duration(path)-SECONDS)<0.08
    except (OSError,ValueError,subprocess.SubprocessError):return False
def assemble(paths,output):
    if not paths or not all(valid_shot(p) for p in paths):raise RuntimeError('Missing or invalid shots; refusing incomplete final film.')
    listing=output.parent/'concat.txt'
    listing.write_text(''.join(f"file '{p.resolve()}'\n" for p in paths))
    tmp=output.with_suffix('.part.mp4')
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(listing),'-c','copy','-movflags','+faststart',str(tmp)])
    actual=duration(tmp)
    if abs(actual-len(paths)*SECONDS)>0.1:raise RuntimeError(f'Unexpected final duration: {actual}')
    tmp.replace(output)
    return actual
def generate(pipe,root=Path('/kaggle/working/PRIVI_4MIN'),max_new=MAX_NEW_SHOTS):
    import torch
    from diffusers.utils import export_to_video
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise RuntimeError('FFmpeg and FFprobe required.')
    assert len(ACTIONS)==48
    root.mkdir(parents=True,exist_ok=True)
    shots=root/'shots';shots.mkdir(exist_ok=True)
    paths=[shots/f'shot_{i:02d}.mp4' for i in range(1,49)]
    made=0
    try:
        for i,(action,dest) in enumerate(zip(ACTIONS,paths),1):
            if valid_shot(dest):continue
            if made>=max_new:break
            start=time.monotonic()
            print(f'Shot {i}/48: {action}',flush=True)
            raw=root/'raw.mp4';tmp=shots/f'shot_{i:02d}.part.mp4'
            frames=pipe(prompt=f'{ACTOR} {action}, abandoned Indian railway station at midnight, cinematic horror film, natural acting, realistic full body motion, dramatic practical lighting, cinematic camera movement, atmospheric mist.',negative_prompt=NEGATIVE,height=HEIGHT,width=WIDTH,num_frames=81,num_inference_steps=20,guidance_scale=5.0,generator=torch.Generator(device='cpu').manual_seed(2026+i)).frames[0]
            export_to_video(frames,str(raw),fps=FPS)
            del frames
            run(['ffmpeg','-v','error','-y','-i',str(raw),'-map','0:v:0','-an','-vf',f'fps={FPS},scale={WIDTH}:{HEIGHT},setsar=1','-frames:v',str(FPS*SECONDS),'-c:v','libx264','-pix_fmt','yuv420p','-crf','20','-movflags','+faststart',str(tmp)])
            if not valid_shot(tmp):raise RuntimeError('Shot did not contain five seconds of video.')
            tmp.replace(dest);raw.unlink(missing_ok=True)
            made+=1
            print(f'Saved {sum(valid_shot(p) for p in paths)}/48 | {time.monotonic()-start:.0f}s this shot',flush=True)
            if made%4==0:
                shutil.make_archive(str(root.parent/'PRIVI_checkpoint'),'zip',root_dir=shots)
                print('Checkpoint ZIP updated. Download a copy before ending session.',flush=True)
    finally:
        if any(valid_shot(p) for p in paths):shutil.make_archive(str(root.parent/'PRIVI_checkpoint'),'zip',root_dir=shots)
    done=sum(valid_shot(p) for p in paths)
    print(f'{done}/48 complete; {done*SECONDS}/240 seconds generated.',flush=True)
    if done==48:
        output=root.parent/'PRIVI_4min.mp4'
        print(f'Final MP4: {output}, {assemble(paths,output):.2f} seconds')
        return output
    return None
if __name__=='__main__':
    if 'pipe' not in globals():raise RuntimeError('Load the existing Wan model as pipe first.')
    result=generate(pipe)
