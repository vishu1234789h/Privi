"""PRIVI app-exported four-minute screenplay runner. Reuses an existing Wan pipeline. Silent text-to-video; no identity or lip-sync guarantee."""
from pathlib import Path
import subprocess, shutil, time
FPS,SECONDS=16,5
WIDTH,HEIGHT=288,512
MAX_NEW_SHOTS=48
NEGATIVE='cartoon, blurry, distorted face, extra limbs, text, watermark, frozen pose'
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
def generate(pipe,plan,max_new=48):
    import torch,json,hashlib,re,zipfile
    from diffusers.utils import export_to_video
    from IPython.display import FileLink,display
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise RuntimeError('FFmpeg and FFprobe required.')
    if not isinstance(plan,dict) or plan.get('version')!=1 or plan.get('durationSeconds')!=240:raise ValueError('Use the four-minute plan exported from PRIVI.')
    prompts=plan.get('shots')
    if not isinstance(prompts,list) or len(prompts)!=48 or any(not isinstance(x,dict) or not isinstance(x.get('prompt'),str) or not 1<=len(x['prompt'])<=3000 for x in prompts):raise ValueError('Expected 48 valid shot prompts.')
    if not isinstance(max_new,int) or not 1<=max_new<=48:raise ValueError('max_new must be 1–48.')
    identity=hashlib.sha256(json.dumps(plan,ensure_ascii=True,sort_keys=True).encode()).hexdigest()[:16]
    root=Path('/kaggle/working')/('PRIVI_'+identity)
    root.mkdir(parents=True,exist_ok=True)
    shots=root/'shots';shots.mkdir(exist_ok=True)
    paths=[shots/f'shot_{i:02d}.mp4' for i in range(1,49)]
    checkpoint=root.parent/('PRIVI_'+identity+'_checkpoint.zip')
    # To resume in a fresh session, attach your previously downloaded ZIP as a
    # private Kaggle input, then copy it to this exact checkpoint path.
    if checkpoint.is_file():
        with zipfile.ZipFile(checkpoint) as z:
            for info in z.infolist():
                if not re.fullmatch(r'shot_(0[1-9]|[1-3][0-9]|4[0-8])\.mp4',info.filename) or not 0<info.file_size<=30*1024*1024:continue
                dest=shots/info.filename
                if valid_shot(dest):continue
                with z.open(info) as src,dest.open('wb') as out:shutil.copyfileobj(src,out)
                if not valid_shot(dest):dest.unlink(missing_ok=True)
    def backup():
        tmp=checkpoint.with_suffix('.part.zip')
        with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_STORED) as z:
            for p in paths:
                if valid_shot(p):z.write(p,p.name)
        tmp.replace(checkpoint)
    made=0
    try:
        for i,(item,dest) in enumerate(zip(prompts,paths),1):
            if valid_shot(dest):continue
            if made>=max_new:break
            start=time.monotonic()
            print(f"Shot {i}/48 · scene {item.get('scene','?')}",flush=True)
            raw=root/'raw.mp4';tmp=shots/f'shot_{i:02d}.part.mp4'
            frames=pipe(prompt=item['prompt'],negative_prompt=NEGATIVE,height=HEIGHT,width=WIDTH,num_frames=81,num_inference_steps=20,guidance_scale=5.0,generator=torch.Generator(device='cpu').manual_seed(2026+i)).frames[0]
            export_to_video(frames,str(raw),fps=FPS)
            del frames
            run(['ffmpeg','-v','error','-y','-i',str(raw),'-map','0:v:0','-an','-vf',f'fps={FPS},scale={WIDTH}:{HEIGHT},setsar=1','-frames:v',str(FPS*SECONDS),'-c:v','libx264','-pix_fmt','yuv420p','-crf','20','-movflags','+faststart',str(tmp)])
            if not valid_shot(tmp):raise RuntimeError('Shot did not contain five seconds of video.')
            tmp.replace(dest);raw.unlink(missing_ok=True)
            made+=1
            print(f'Saved {sum(valid_shot(p) for p in paths)}/48 | {time.monotonic()-start:.0f}s this shot',flush=True)
            if made%4==0:
                backup()
                print('Checkpoint updated:',checkpoint,flush=True)
    finally:
        if any(valid_shot(p) for p in paths):
            backup()
            print('Checkpoint:',checkpoint,flush=True)
            display(FileLink(str(checkpoint),result_html_prefix='Download checkpoint: '))
    done=sum(valid_shot(p) for p in paths)
    print(f'{done}/48 complete; {done*SECONDS}/240 seconds generated.',flush=True)
    if done==48:
        output=root.parent/('PRIVI_'+identity+'_4min.mp4')
        print(f'Final MP4: {output}, {assemble(paths,output):.2f} seconds')
        display(FileLink(str(output),result_html_prefix='Download final MP4: '))
        return output
    return None
