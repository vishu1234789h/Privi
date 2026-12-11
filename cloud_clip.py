"""Founder-only Ovi clip generation on the public Hugging Face ZeroGPU Space.
No paid inference endpoint, automatic retries or fal.ai fallback.
Jobs are process-local; a server restart invalidates pending receipts.
"""
import hashlib,hmac,json,os,re,threading,time,uuid,logging,shutil,subprocess,tempfile,pathlib
from urllib.parse import urlsplit,quote
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
SPACE="https://alexnasa-ovi-zerogpu.hf.space"
SCENE_SPACE="https://black-forest-labs-flux-2-klein-4b.hf.space"
KEY=os.environ.get("HF_TOKEN","").strip()
ENABLED=os.environ.get("PRIVI_CLOUD_CLIP_ENABLED","0")=="1"
OWNER_KEY=os.environ.get("PRIVI_OWNER_TOKEN","")
UUID=re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
LOCK=threading.Lock()
JOBS={}
ATTEMPTS=[]
MEDIA=pathlib.Path(tempfile.mkdtemp(prefix="privi-media-"))
MAX_VIDEO=24*1024*1024
FFMPEG=shutil.which("ffmpeg")
FFPROBE=shutil.which("ffprobe")
LOG=logging.getLogger("privi.zerogpu")
class Error(Exception):
    def __init__(self,status,message):super().__init__(message);self.status=status
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=build_opener(NoRedirect())
def available():
    return ENABLED and KEY.startswith("hf_") and len(OWNER_KEY)>=24 and bool(FFMPEG and FFPROBE)
def request(url,method="GET",data=None,content_type="application/json",accept="application/json",timeout=30):
    if not (url.startswith(SPACE+"/") or url.startswith(SCENE_SPACE+"/") or url=="https://huggingface.co/api/whoami-v2"):
        raise Error(502,"Invalid inference endpoint")
    auth="Authorization" if url=="https://huggingface.co/api/whoami-v2" else "X-HF-Authorization"
    req=Request(url,headers={auth:"Bearer "+KEY,"Content-Type":content_type,"Accept":accept,"User-Agent":"PRIVI-ZeroGPU/2"},data=data,method=method)
    try:return OPENER.open(req,timeout=timeout)
    except HTTPError as e:
        if e.code in (401,403):raise Error(503,"Hugging Face token or Space access unavailable")
        if e.code in (402,429):raise Error(429,"Free ZeroGPU quota exhausted or busy. No paid fallback.")
        raise Error(502,"Hugging Face Space request failed (HTTP %d)"%e.code)
    except (OSError,ValueError):raise Error(503,"Hugging Face Space unavailable")
def json_request(url,method="GET",data=None,content_type="application/json"):
    with request(url,method,data,content_type) as response:
        raw=response.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise Error(502,"Invalid inference response")
        return json.loads(raw)
def check_free_account():
    # Fail closed for accounts eligible for paid ZeroGPU overage.
    info=json_request("https://huggingface.co/api/whoami-v2")
    if not isinstance(info,dict) or info.get("type")!="user" or info.get("isPro") is not False:
        raise Error(403,"A verified free personal Hugging Face account is required")
    if any(isinstance(org,dict) and (org.get("isEnterprise") or org.get("isTeam") or org.get("plan") in ("team","enterprise")) for org in info.get("orgs",[])):
        raise Error(403,"Paid organization accounts are not supported by this free trial")
def sign(uid,jid):
    expiry=str(int(time.time())+7*86400);payload=uid+"."+jid+"."+expiry
    mac=hmac.new(OWNER_KEY.encode(),("zerogpu-clip-v1:"+payload).encode(),hashlib.sha256).hexdigest()
    return jid+"."+expiry+"."+mac
def verify(uid,receipt):
    if not isinstance(receipt,str) or len(receipt)>130:raise Error(400,"Invalid movie receipt")
    try:jid,exp,mac=receipt.split(".")
    except ValueError:raise Error(400,"Invalid movie receipt")
    if not UUID.fullmatch(jid) or not exp.isdigit() or int(exp)<=time.time():raise Error(400,"Expired or invalid movie receipt")
    expected=hmac.new(OWNER_KEY.encode(),("zerogpu-clip-v1:"+uid+"."+jid+"."+exp).encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,mac):raise Error(403,"Movie receipt is not authorized")
    return jid
def media_url(value):
    if not isinstance(value,str) or len(value)>4096:raise Error(502,"No valid MP4 was returned")
    p=urlsplit(value)
    if p.scheme!="https" or p.netloc!=urlsplit(SPACE).netloc or p.fragment or not p.path.startswith(("/gradio_api/file=","/file=")) or not p.path.lower().endswith(".mp4"):
        raise Error(502,"Invalid video URL")
    return value
def output_url(data):
    if not isinstance(data,list) or not data or not isinstance(data[0],dict):raise Error(502,"Space returned no video")
    video=data[0].get("video",data[0])
    if not isinstance(video,dict):raise Error(502,"Space returned no video")
    url=video.get("url")
    if not url and isinstance(video.get("path"),str):
        url=SPACE+"/gradio_api/file="+quote(video["path"],safe="/")
    if isinstance(url,str) and url.startswith(("/gradio_api/file=","/file=")):url=SPACE+url
    return media_url(url)
def set_job(jid,**values):
    with LOCK:JOBS[jid].update(values)
def upload_image(space,img,name,mime):
    boundary="privi"+uuid.uuid4().hex
    prefix=("--"+boundary+"\r\nContent-Disposition: form-data; name=\"files\"; filename=\""+name+"\"\r\nContent-Type: "+mime+"\r\n\r\n").encode()
    upload=prefix+img+("\r\n--"+boundary+"--\r\n").encode()
    files=json_request(space+"/gradio_api/upload","POST",upload,"multipart/form-data; boundary="+boundary)
    if not isinstance(files,list) or not files or not isinstance(files[0],str) or not files[0].startswith("/") or len(files[0])>2048:raise Error(502,"Reference upload failed")
    return {"path":files[0],"orig_name":name,"mime_type":mime,"meta":{"_type":"gradio.FileData"}}
def run_queue(space,api,make_data,jid,stage):
    config=json_request(space+"/config")
    deps=config.get("dependencies",[]) if isinstance(config,dict) else []
    dep=next((d for d in deps if isinstance(d,dict) and d.get("api_name")==api),None)
    if not dep or type(dep.get("id")) is not int:raise Error(502,stage+": API schema unavailable")
    inputs=dep.get("inputs",[])
    data=make_data(len(inputs))
    if len(data)!=len(inputs):raise Error(502,stage+": API schema changed")
    session=uuid.uuid4().hex
    payload=json.dumps({"data":data,"fn_index":dep["id"],"session_hash":session}).encode()
    result=json_request(space+"/gradio_api/queue/join","POST",payload)
    event=result.get("event_id","") if isinstance(result,dict) else ""
    if not isinstance(event,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",event):raise Error(502,stage+": no queue receipt")
    deadline=time.monotonic()+900
    with request(space+"/gradio_api/queue/data?session_hash="+session,accept="text/event-stream",timeout=120) as stream:
        parts=[]
        while time.monotonic()<deadline:
            line=stream.readline(1024*1024+1)
            if not line:break
            if len(line)>1024*1024:raise Error(502,"Invalid inference event")
            line=line.decode("utf-8").rstrip("\r\n")
            if line.startswith("data:"):
                parts.append(line[5:].lstrip())
                if sum(map(len,parts))>1024*1024:raise Error(502,"Invalid inference event")
            elif not line and parts:
                message=json.loads("\n".join(parts));parts=[]
                if not isinstance(message,dict) or message.get("event_id") not in (None,event):continue
                kind=message.get("msg")
                if kind in ("process_starts","process_generating","progress"):set_job(jid,status="running",stage=stage)
                if kind=="process_completed" and message.get("success") is True:
                    output=message.get("output") or {}
                    if not isinstance(output.get("data"),list):raise Error(502,stage+": empty result")
                    return output["data"]
                if kind in ("process_completed","unexpected_error","queue_full","server_stopped"):
                    detail=json.dumps(message.get("output") or message.get("message") or message).lower()
                    if any(word in detail for word in ("quota","gpu time","credit","rate limit","duration")):raise Error(429,stage+": free GPU quota unavailable. No paid fallback.")
                    if any(word in detail for word in ("moderation","blocked","content filter")):raise Error(400,stage+": provider content filter rejected the request.")
                    if any(word in detail for word in ("login","log in","authentication","unauthorized","sign in")):raise Error(403,stage+": authentication rejected.")
                    if kind=="queue_full" or any(word in detail for word in ("gpu","cuda","memory","capacity","busy")):raise Error(503,stage+": GPU unavailable or overloaded.")
                    if any(word in detail for word in ("image","filepath","file data","validation","argument")):raise Error(502,stage+": provider rejected input format.")
                    raise Error(502,stage+": generation failed at provider.")
    raise Error(502,stage+": queue ended without result")
def scene_image(data):
    if not data or not isinstance(data[0],dict):raise Error(502,"FLUX returned no scene image")
    value=data[0]
    url=value.get("url")
    if not url and isinstance(value.get("path"),str):url=SCENE_SPACE+"/gradio_api/file="+quote(value["path"],safe="/")
    if isinstance(url,str) and url.startswith(("/gradio_api/file=","/file=")):url=SCENE_SPACE+url
    if not isinstance(url,str) or len(url)>4096:raise Error(502,"Invalid scene image URL")
    p=urlsplit(url)
    if p.scheme!="https" or p.netloc!=urlsplit(SCENE_SPACE).netloc or p.fragment or not p.path.startswith(("/gradio_api/file=","/file=")):raise Error(502,"Invalid scene image host")
    with request(url,accept="image/*",timeout=60) as response:
        raw=response.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise Error(502,"Invalid scene image size")
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):return raw,"scene.png","image/png"
    if raw.startswith(b"\xff\xd8"):return raw,"scene.jpg","image/jpeg"
    if raw.startswith(b"RIFF") and raw[8:12]==b"WEBP":return raw,"scene.webp","image/webp"
    raise Error(502,"Provider did not return an image")
def run_ff(args,timeout=90):
    try:
        return subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=timeout).stdout
    except (OSError,subprocess.SubprocessError):
        raise Error(502,"Video processing failed; no substitute video generated")
def inspect_clip(path):
    if not FFMPEG or not FFPROBE:raise Error(503,"Video validation tools unavailable")
    info=json.loads(run_ff([FFPROBE,"-v","error","-show_entries","stream=codec_type,width,height:format=duration","-of","json",str(path)],30))
    streams=info.get("streams",[])
    if not any(x.get("codec_type")=="audio" for x in streams):raise Error(502,"Generated clip contains no audio track")
    sound=run_ff([FFMPEG,"-v","error","-threads","1","-i",str(path),"-t","10","-vn","-ac","1","-ar","8000","-f","s16le","pipe:1"],30)
    if len(sound)<16000 or max((abs(int.from_bytes(sound[i:i+2],"little",signed=True)) for i in range(0,len(sound)-1,2)),default=0)<64:raise Error(502,"Generated clip audio appears silent")
    video=next((x for x in streams if x.get("codec_type")=="video"),None)
    if not video:raise Error(502,"Generated clip contains no video track")
    try:duration=float(info["format"]["duration"])
    except (KeyError,TypeError,ValueError):raise Error(502,"Invalid clip duration")
    if not 1<=duration<=20:raise Error(502,"Unexpected shot duration")
    samples=run_ff([FFMPEG,"-v","error","-threads","1","-i",str(path),"-t","8","-an","-vf","fps=3,scale=64:64,format=gray","-f","rawvideo","-pix_fmt","gray","pipe:1"],45)
    frames=[samples[i:i+4096] for i in range(0,len(samples)-4095,4096)]
    motion=max((sum(abs(x-y) for x,y in zip(frames[0],f))/4096 for f in frames[1:]),default=0)
    if motion<0.65:raise Error(502,"Generated clip appears static; no reel clip saved")
    return round(duration,2)
def cache_clip(jid,url):
    dest=MEDIA/(jid+".mp4")
    try:
        with request(media_url(url),accept="video/mp4",timeout=60) as response,dest.open("wb") as out:
            total=0
            while True:
                block=response.read(65536)
                if not block:break
                total+=len(block)
                if total>MAX_VIDEO:raise Error(502,"Generated clip exceeds storage limit")
                out.write(block)
        duration=inspect_clip(dest)
        return duration
    except Exception:
        dest.unlink(missing_ok=True)
        raise
def cleanup(now):
    for old in list(JOBS):
        if JOBS[old]["status"] not in ("queued","running") and now-JOBS[old]["created"]>86400:
            (MEDIA/(old+".mp4")).unlink(missing_ok=True)
            del JOBS[old]
def render_reel(sources,dest):
    with tempfile.TemporaryDirectory(prefix="privi-reel-") as tmp:
        folder=pathlib.Path(tmp)
        for i,source in enumerate(sources):
            target=folder/("shot%d.mp4"%i)
            run_ff([FFMPEG,"-v","error","-y","-threads","1","-i",str(source),"-map","0:v:0","-map","0:a:0","-vf","scale=576:1024:force_original_aspect_ratio=increase,crop=576:1024,setsar=1,fps=24","-c:v","libx264","-threads","1","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-c:a","aac","-ar","48000","-ac","2","-af","apad","-shortest",str(target)],120)
        listing=folder/"shots.txt"
        listing.write_text("".join("file 'shot%d.mp4'\n"%i for i in range(len(sources))))
        run_ff([FFMPEG,"-v","error","-y","-f","concat","-safe","1","-i",str(listing),"-c","copy","-movflags","+faststart",str(dest)],60)
        if not 0<dest.stat().st_size<=50*1024*1024:raise Error(502,"Reel exceeds export limit")
def reel_worker(jid,ids):
    try:
        set_job(jid,status="running",stage="Assembling selected shots in 9:16")
        render_reel([MEDIA/(src+".mp4") for src in ids],MEDIA/(jid+".mp4"))
        set_job(jid,status="completed",stage="Vertical reel ready",local=True,kind="reel")
        LOG.info("Reel assembly completed")
    except Exception as e:
        (MEDIA/(jid+".mp4")).unlink(missing_ok=True)
        set_job(jid,status="failed",error=str(e) if isinstance(e,Error) else "Reel assembly failed")
def smoke_check():
    # Isolated technical test only; no GPU requests, user data, or sample output in the app.
    LOG.info("PRIVI renderer capabilities ffmpeg=%s ffprobe=%s",bool(FFMPEG),bool(FFPROBE))
    if not FFMPEG or not FFPROBE:return
    try:
        with tempfile.TemporaryDirectory(prefix="privi-smoke-") as tmp:
            root=pathlib.Path(tmp)
            paths=[]
            for i in range(2):
                p=root/("source%d.mp4"%i)
                run_ff([FFMPEG,"-v","error","-y","-f","lavfi","-i","testsrc2=size=96x160:rate=24","-f","lavfi","-i","sine=frequency=440:sample_rate=16000","-t","1.5","-c:v","libx264","-threads","1","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(p)],30)
                inspect_clip(p)
                paths.append(p)
            dest=root/"result.mp4"
            render_reel(paths,dest)
            info=json.loads(run_ff([FFPROBE,"-v","error","-show_entries","stream=codec_type,width,height:format=duration","-of","json",str(dest)],30))
            streams=info["streams"]
            if not any(x.get("codec_type")=="video" and x.get("width")==576 and x.get("height")==1024 for x in streams):raise Error(502,"Invalid reel dimensions")
            if not any(x.get("codec_type")=="audio" for x in streams) or float(info["format"]["duration"])<2.7:raise Error(502,"Invalid reel audio or duration")
        LOG.info("PRIVI renderer smoke test PASSED: two moving audio test clips assembled to vertical MP4")
    except Exception as e:
        LOG.warning("PRIVI renderer smoke test FAILED: %s",str(e) if isinstance(e,Error) else type(e).__name__)
def assemble(uid,body):
    if not available() or not FFMPEG or not FFPROBE:raise Error(503,"Reel renderer unavailable")
    receipts=body.get("receipts")
    if not isinstance(receipts,list) or not 2<=len(receipts)<=3:raise Error(400,"Choose two or three completed shots")
    ids=[verify(uid,r) for r in receipts]
    if len(set(ids))!=len(ids):raise Error(400,"Choose distinct shots")
    jid=str(uuid.uuid4());now=time.time()
    with LOCK:
        cleanup(now)
        if any(j["status"] in ("queued","running") for j in JOBS.values()):raise Error(429,"Another generation or export is running")
        if sum(j.get("kind")=="reel" for j in JOBS.values())>=3:raise Error(429,"Reel export limit reached for this server")
        if any(not JOBS.get(i) or JOBS[i]["status"]!="completed" or JOBS[i].get("kind")!="shot" or not (MEDIA/(i+".mp4")).is_file() for i in ids):raise Error(409,"One or more shots expired; generate new shots")
        JOBS[jid]={"status":"queued","created":now,"kind":"reel"}
    threading.Thread(target=reel_worker,args=(jid,ids),daemon=True).start()
    return {"receipt":sign(uid,jid),"status":"queued"}
def local_media(uid,receipt):
    jid=verify(uid,receipt)
    with LOCK:
        j=JOBS.get(jid)
        if not j or j.get("status")!="completed" or not j.get("local"):return None
        path=MEDIA/(jid+".mp4")
        return path if path.is_file() else None
def archive_source(uid,receipt):
    jid=verify(uid,receipt)
    with LOCK:
        j=JOBS.get(jid)
        path=MEDIA/(jid+".mp4")
        if not j or j.get("status")!="completed" or j.get("kind") not in ("shot","reel") or not path.is_file():
            raise Error(409,"Only completed videos can be saved")
        return j["kind"]+"-"+jid+".mp4",path
def restore_archive(uid,name,stream):
    if not isinstance(name,str) or not re.fullmatch(r"(shot|reel)-[0-9a-f-]{36}\.mp4",name):
        raise Error(400,"Invalid saved video")
    kind,jid=name[:-4].split("-",1)
    if not UUID.fullmatch(jid):raise Error(400,"Invalid saved video")
    dest=MEDIA/(jid+".mp4")
    with LOCK:
        j=JOBS.get(jid)
        if j and j.get("status")=="completed" and dest.is_file():
            return {"receipt":sign(uid,jid),"kind":kind,"status":"completed"}
        if j and j.get("status") in ("queued","running"):raise Error(409,"Video is being processed")
    tmp=MEDIA/(uuid.uuid4().hex+".part")
    try:
        total=0
        with tmp.open("wb") as out:
            while True:
                block=stream.read(65536)
                if not block:break
                total+=len(block)
                if total>50*1024*1024:raise Error(413,"Saved video exceeds the size limit")
                out.write(block)
        if not total:raise Error(502,"Saved video was empty")
        duration=inspect_clip(tmp) if kind=="shot" else None
        with LOCK:
            existing=JOBS.get(jid)
            if existing and existing.get("status") in ("queued","running"):raise Error(409,"Video is being processed")
            os.replace(tmp,dest)
            JOBS[jid]={"status":"completed","kind":kind,"local":True,"created":time.time(),"stage":"Restored from private library"}
            if duration is not None:JOBS[jid]["duration"]=duration
        return {"receipt":sign(uid,jid),"kind":kind,"status":"completed"}
    finally:tmp.unlink(missing_ok=True)
def worker(jid,img,scene_prompt,motion_prompt):
    try:
        check_free_account()
        set_job(jid,status="running",stage="Generating scene, costume and expression (FLUX)")
        ref=upload_image(SCENE_SPACE,img,"reference.png","image/png")
        def flux_inputs(n):
            if n!=10:raise Error(502,"FLUX API schema changed")
            return [scene_prompt,[{"image":ref,"caption":None}],"Distilled (4 steps)",42,False,576,1024,4,1.0,False]
        result=run_queue(SCENE_SPACE,"infer",flux_inputs,jid,"Generating scene, costume and expression (FLUX)")
        frame,name,mime=scene_image(result)
        if frame==img:raise Error(502,"Scene model returned the original portrait; video generation stopped")
        set_job(jid,status="running",stage="Animating the scene and generating speech (Ovi)")
        ref=upload_image(SPACE,frame,name,mime)
        def ovi_inputs(n):
            if n not in (3,4):raise Error(502,"Ovi API schema changed")
            data=[motion_prompt,20,ref]
            if n==4:data.append(None)
            return data
        result=run_queue(SPACE,"generate_scene",ovi_inputs,jid,"Animating the scene and generating speech (Ovi)")
        url=output_url(result)
        set_job(jid,stage="Checking video movement and audio track")
        duration=cache_clip(jid,url)
        set_job(jid,status="completed",stage="Clip ready for playback and quality review",local=True,kind="shot",duration=duration)
        LOG.info("Cinematic two-stage job completed")
    except Error as e:
        LOG.info("Cinematic job failed: %s",str(e))
        set_job(jid,status="failed",error=str(e))
    except Exception as e:
        LOG.warning("Cinematic job failed: %s",type(e).__name__)
        set_job(jid,status="failed",error="Generation request failed; no automatic retry")
def submit(uid,body,root):
    if not available():raise Error(503,"Free ZeroGPU inference is not enabled")
    if body.get("accept_cost") is not True and body.get("accept_free_quota") is not True:raise Error(400,"Approve use of free GPU quota first")
    index=body.get("reference")
    if type(index) is not int or not 1<=index<=8:raise Error(400,"Choose a fictional HD reference")
    action=body.get("action","");dialogue=body.get("dialogue","")
    if not isinstance(action,str) or not 1<=len(action.strip())<=500 or not isinstance(dialogue,str) or not 1<=len(dialogue.strip())<=100:raise Error(400,"Provide a short action and dialogue")
    if any(x in action+dialogue for x in "<>"):raise Error(400,"Remove angle brackets from the prompt")
    try:img=(root/("cast-hd-%d.png"%index)).read_bytes()
    except OSError:raise Error(503,"Reference unavailable")
    if not 0<len(img)<=4*1024*1024:raise Error(503,"Reference unavailable")
    costume=body.get("costume","");emotion=body.get("emotion","");shot=body.get("shot","")
    for value in (costume,emotion,shot):
        if not isinstance(value,str) or len(value)>250 or any(c in value for c in "<>"):raise Error(400,"Invalid scene direction")
    direction=" Setting and action: "+action.strip()+". Costume: "+(costume or "appropriate clothing for this scene")+". Expression: "+(emotion or "natural emotion appropriate to the story")+". Framing: "+(shot or "medium shot with visible torso and hands")+"."
    scene_prompt="Create a photorealistic vertical movie frame using the fictional adult actor from reference image 1. Preserve the actor's facial identity and hair, replace the studio background completely, show a real location, natural body pose, appropriate wardrobe and cinematic lighting. No text or watermarks."+direction
    motion_prompt="Live-action continuous cinematic shot of the actor in the supplied scene. Natural body and head movement, expressive eyebrows and eyes, visible accurate mouth articulation. Keep the location and wardrobe consistent. "+direction+" The actor says, <S>"+dialogue.strip()+"<E>.<AUDCAP>Clear natural spoken English dialogue, subtle environmental ambience.<ENDAUDCAP>"
    jid=str(uuid.uuid4());now=time.time()
    with LOCK:
        ATTEMPTS[:]=[t for t in ATTEMPTS if now-t<86400]
        if len(ATTEMPTS)>=3:raise Error(429,"Free founder pilot limit reached for this server")
        if any(j["status"] in ("queued","running") for j in JOBS.values()):raise Error(429,"A clip is already being generated")
        cleanup(now)
        ATTEMPTS.append(now)
        JOBS[jid]={"status":"queued","created":now,"kind":"shot"}
    threading.Thread(target=worker,args=(jid,img,scene_prompt,motion_prompt),daemon=True).start()
    return {"receipt":sign(uid,jid),"status":"queued"}
def job(uid,receipt):
    jid=verify(uid,receipt)
    with LOCK:
        j=JOBS.get(jid)
        if not j:raise Error(404,"Clip expired or server restarted. Start a new clip.")
        result={k:v for k,v in j.items() if k!="created"}
    return result

if ENABLED:
    threading.Thread(target=smoke_check,daemon=True).start()
