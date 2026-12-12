"""Founder-only, personal/noncommercial GPU test provider. No paid fallback."""
import base64, hashlib, hmac, json, os, pathlib, re, shutil, subprocess, tempfile, threading, time, uuid
ROOT=pathlib.Path(__file__).resolve().parent
MODEL="Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
LIMIT=50*1024*1024
LOCK=threading.RLock()
JOBS={}
class Error(Exception):
    def __init__(self,status,message):self.status=status;super().__init__(message)
def username():return os.environ.get("KAGGLE_USERNAME","").strip().lower()
def readiness():
    # Return only non-secret prerequisite booleans to the verified founder.
    return {
        "enabled": os.environ.get("PRIVI_KAGGLE_PERSONAL_ENABLED","").strip()=="1",
        "username_valid": bool(re.fullmatch(r"[a-z0-9_-]{2,40}",username())),
        "token_present": bool((os.environ.get("KAGGLE_API_TOKEN") or os.environ.get("KAGGLE_KEY") or "").strip()),
        "owner_signing_ready": len(os.environ.get("PRIVI_OWNER_TOKEN",""))>=24,
        "cli_installed": bool(shutil.which("kaggle")),
        "ffprobe_installed": bool(shutil.which("ffprobe")),
    }
def available():
    return all(readiness().values())
def key():return os.environ["PRIVI_OWNER_TOKEN"].encode()
def receipt(uid,rid,seconds,mode="silent"):
    suffix=":dialogue" if mode=="dialogue" else ""
    msg=f"{uid}:{rid}:{seconds}{suffix}".encode()
    return f"{rid}.{seconds}."+("d." if mode=="dialogue" else "")+hmac.new(key(),msg,hashlib.sha256).hexdigest()
def identify(uid,value):
    if not isinstance(value,str):raise Error(400,"Invalid test receipt.")
    m=re.fullmatch(r"([0-9a-f]{32})\.(15|240)\.(d\.)?([0-9a-f]{64})",value)
    if not m:raise Error(400,"Invalid test receipt.")
    rid,seconds=m.group(1),int(m.group(2))
    if not hmac.compare_digest(value,receipt(uid,rid,seconds,"dialogue" if m.group(3) else "silent")):raise Error(403,"Invalid test receipt.")
    return rid,seconds
def receipt_mode(value):
    return "dialogue" if value.split(".")[2]=="d" else "silent"
def kernel(uid,rid,mode="silent"):
    tag=hmac.new(key(),uid.encode(),hashlib.sha256).hexdigest()[:10]
    return username()+"/pv-"+tag+"-"+rid+("-d" if mode=="dialogue" else "")
def call(*args,timeout=25):
    # Only Kaggle's own CLI receives its credentials. No shell, no raw output in HTTP.
    env={k:v for k,v in os.environ.items() if k in ("PATH","HOME","LANG","LC_ALL","SSL_CERT_FILE","REQUESTS_CA_BUNDLE","KAGGLE_USERNAME","KAGGLE_KEY","KAGGLE_API_TOKEN")}
    try:
        p=subprocess.run(["kaggle", "kernels",*args],env=env,capture_output=True,text=True,timeout=timeout)
    except (OSError,subprocess.TimeoutExpired):raise Error(503,"Kaggle request unavailable or timed out. Check status before retrying.")
    if p.returncode:
        if re.search(r"\b404\b|not found",p.stderr,re.I):raise Error(404,"Kaggle job not found.")
        if re.search(r"\b429\b|quota",p.stderr,re.I):raise Error(429,"Kaggle quota or rate limit reached.")
        raise Error(503,"Kaggle rejected the request. Check account authorization and quota.")
    return p.stdout
def remote_status(ref):
    result=call("status",ref)
    # Official CLI may print e.g. KernelWorkerStatus.COMPLETE or "complete".
    m=re.search(r"\b(complete|completed|running|queued|pending|error|failed|cancelled|canceled|submitted)\b",result,re.I)
    if not m:raise Error(502,"Unrecognized Kaggle execution status.")
    state=m.group(1).lower()
    return {"complete":"output_ready","completed":"output_ready","error":"failed","canceled":"cancelled","pending":"queued","submitted":"queued"}.get(state,state)
def plan_shots(plan,seconds):
    if seconds not in (15,240) or not isinstance(plan,dict):raise Error(400,"Choose 15 seconds or four minutes.")
    scenes=plan.get("scenes");actors=plan.get("characters")
    if not isinstance(scenes,list) or not 1<=len(scenes)<=48 or not isinstance(actors,list) or not 1<=len(actors)<=8:raise Error(400,"Use 1–48 scenes and 1–8 fictional characters.")
    # A 15-second diagnostic samples three scenes from the current screenplay.
    if seconds==240 and len(scenes)>48:raise Error(400,"Too many scenes for this duration.")
    if any(not isinstance(v,dict) for v in scenes+actors):raise Error(400,"Invalid screenplay.")
    if any(v.get("referenceAttached") for v in scenes+actors):raise Error(400,"Personal GPU test accepts text and fictional characters only; remove uploaded references.")
    def clean(v,n):return v.strip()[:n] if isinstance(v,str) else ""
    result=[]
    for i in range(seconds//5):
        s=scenes[i*len(scenes)//(seconds//5)]
        actor=next((a for a in actors if a.get("name")==s.get("speaker")),actors[0])
        description=", ".join(clean(actor.get(k),160) for k in ("age","face","skin","eyes","hair","build","height","clothes","notes") if clean(actor.get(k),160))
        action=clean(s.get("text"),800)
        if not action:raise Error(400,"Every scene must describe an action.")
        result.append(". ".join(["Photorealistic live action cinematic video, natural body motion and facial expression",description,action,clean(s.get("background"),160),clean(s.get("detail"),300),clean(s.get("shot"),120),["wide establishing shot","medium tracking shot","expressive close-up"][i%3]]))
    return result
def dialogue_shots(plan,seconds):
    # Validate the existing screenplay contract before allocating dialogue.
    plan_shots(plan,seconds)
    if plan.get("lang") not in ("en-IN","en-US","en-GB"):
        raise Error(400,"The personal dialogue pilot currently supports English scripts only.")
    scenes=plan["scenes"];actors=plan["characters"];beats=[]
    for i,s in enumerate(scenes):
        line=s.get("voiceLine","")
        if not isinstance(line,str):raise Error(400,"Invalid dialogue.")
        line=line.strip()
        actor=next((a for a in actors if a.get("name")==s.get("speaker")),None)
        if line and actor is None:raise Error(400,"Assign each spoken line to a fictional character, not Narrator.")
        if line and not re.fullmatch(r"[\x20-\x7e\u2018\u2019\u201c\u201d\u2013\u2014]+",line):raise Error(400,"Use English dialogue for this pilot.")
        words=line.split()
        chunks=[" ".join(words[j:j+9]) for j in range(0,len(words),9)] or [""]
        for chunk in chunks:
            if len(chunk)>125:raise Error(400,"Use shorter spoken words.")
            a=actor or actors[0]
            desc=", ".join(str(a.get(field,""))[:160] for field in ("age","face","skin","eyes","hair","build","clothes","notes"))
            prompt=". ".join(["Photorealistic live-action cinematic video, natural motion",desc,str(s.get("text",""))[:800],str(s.get("background",""))[:160],str(s.get("detail",""))[:300],
                "One visible adult fictional speaker, medium close-up, face and mouth continuously visible, natural facial expression, no cuts or other faces" if chunk else "Natural action, cinematic camera movement, no dialogue"])
            # Voice assignment is stable by cast position; the pilot does not clone voices.
            voice=["am_michael","af_heart","am_adam","af_bella"][actors.index(a)%4]
            beats.append({"prompt":prompt,"line":chunk,"voice":voice})
    slots=seconds//5
    if seconds==15:
        # Test speaking shots first; keep original order among selected shots.
        beats=[b for b in beats if b["line"]][:slots]
    if not any(b["line"] for b in beats):raise Error(400,"Add at least one spoken line to the screenplay.")
    if len(beats)>slots:raise Error(400,"Dialogue exceeds available five-second shots. Shorten or split the movie.")
    # Preserve every line in the full film. Extra slots are moving reaction/action coverage, not repeated speech.
    out=[]
    for i,b in enumerate(beats):
        out.append(b)
        for _ in range((i+1)*(slots-len(beats))//len(beats)-i*(slots-len(beats))//len(beats)):
            out.append({"prompt":b["prompt"]+". Silent reaction or action coverage, mouth closed.","line":"","voice":b["voice"]})
    return out
def package(folder,ref,rid,seconds,prompts,mode="silent",shots=None):
    meta={"id":ref,"title":ref.split("/")[1],"code_file":"render.py","language":"python","kernel_type":"script","is_private":True,"enable_gpu":True,"enable_internet":True,"dataset_sources":[],"competition_sources":[],"kernel_sources":[]}
    (folder/"kernel-metadata.json").write_text(json.dumps(meta),encoding="utf-8")
    script=(ROOT/"tools"/"kaggle_personal_render.py").read_text(encoding="utf-8")
    # JSON is represented as a Python string literal; screenplay cannot become executable code.
    payload=json.dumps({"id":rid,"seconds":seconds,"prompts":prompts,"mode":mode,"shots":shots or []},ensure_ascii=True)
    (folder/"render.py").write_text("import json\nPLAN=json.loads("+repr(payload)+")\n"+script,encoding="utf-8")
def submit(uid,body):
    if not available():raise Error(503,"Personal GPU test not configured.")
    if body.get("personal_consent") is not True:raise Error(400,"Confirm personal, noncommercial testing and transfer to a private Kaggle notebook.")
    seconds=body.get("seconds")
    if type(seconds) is not int:raise Error(400,"Invalid duration.")
    try:rid=uuid.UUID(body.get("request_id","")).hex
    except (ValueError,TypeError,AttributeError):raise Error(400,"Invalid request ID.")
    mode=body.get("mode","silent")
    if mode not in ("silent","dialogue"):raise Error(400,"Invalid rendering mode.")
    prompts=plan_shots(body.get("plan"),seconds)
    shots=dialogue_shots(body.get("plan"),seconds) if mode=="dialogue" else None
    if shots:prompts=[b["prompt"] for b in shots]
    ref=kernel(uid,rid,mode);r=receipt(uid,rid,seconds,mode)
    with LOCK:
        if rid in JOBS:
            if JOBS[rid]["receipt"]!=r:raise Error(409,"Request ID already used for a different duration.")
            if JOBS[rid]["status"]!="not_found":return {"receipt":r,"status":JOBS[rid]["status"]}
            del JOBS[rid]
        if any(j["status"] in ("submitting","queued","running","fetching","unknown") for j in JOBS.values()):
            raise Error(409,"A personal GPU test is already active. Refresh its status first.")
        JOBS[rid]={"status":"submitting","receipt":r,"time":time.time()}
    def worker():
        try:
            try:state=remote_status(ref)
            except Error as exc:
                if exc.status!=404:raise
                with tempfile.TemporaryDirectory(prefix="privi-kernel-") as d:
                    package(pathlib.Path(d),ref,rid,seconds,prompts,mode,shots)
                    call("push","-p",d,timeout=90)
                state="queued"
            with LOCK:JOBS[rid]["status"]=state
        except Error as exc:
            with LOCK:JOBS[rid].update(status="unknown",message=str(exc))
        except Exception:
            with LOCK:JOBS[rid].update(status="unknown",message="Test submission could not be confirmed.")
    threading.Thread(target=worker,daemon=True).start()
    return {"receipt":r,"status":"submitting"}
def probe(path,seconds,mode="silent"):
    if not path.is_file() or not 0<path.stat().st_size<=LIMIT:raise Error(502,"Missing or oversized MP4.")
    try:
        p=subprocess.run(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)],capture_output=True,text=True,check=True,timeout=12)
        obj=json.loads(p.stdout)
        video=next(s for s in obj["streams"] if s["codec_type"]=="video")
        if abs(float(obj["format"]["duration"])-seconds)>0.25 or video["codec_name"]!="h264" or (video["width"],video["height"])!=(288,512):raise ValueError()
        audio=next((s for s in obj["streams"] if s["codec_type"]=="audio"),None)
        if mode=="dialogue" and (not audio or audio["codec_name"]!="aac"):raise ValueError()
        if mode=="silent" and audio:raise ValueError()
    except (OSError,ValueError,KeyError,StopIteration,subprocess.SubprocessError):raise Error(502,"Generated MP4 did not pass duration or video-format validation.")
def result_path(rid,mode="silent"):return pathlib.Path(tempfile.gettempdir())/("privi-personal-"+rid+("-d" if mode=="dialogue" else ""))/"movie.mp4"
def fetch_output(uid,rid,seconds,mode="silent"):
    dest=result_path(rid,mode)
    try:
        with tempfile.TemporaryDirectory(prefix="privi-output-") as d:
            call("output",kernel(uid,rid,mode),"-p",d,"--file-pattern",r"^(movie\.mp4|manifest\.json)$",timeout=180)
            root=pathlib.Path(d)
            m=json.loads((root/"manifest.json").read_text())
            expected={"id":rid,"seconds":seconds,"shots":seconds//5,"audio":mode=="dialogue"}
            if mode=="dialogue":
                spoken=m.get("speaking_shots")
                if type(spoken) is not int or not 1<=spoken<=seconds//5 or m.get("lip_sync_engine")!="wav2lip":raise Error(502,"Missing speaking-shot manifest.")
                expected.update(speaking_shots=spoken,lip_sync_engine="wav2lip")
            if m!=expected:raise Error(502,"Result manifest does not match this test.")
            probe(root/"movie.mp4",seconds,mode)
            dest.parent.mkdir(mode=0o700,exist_ok=True)
            # Keep only the latest validated local test; older private results remain on Kaggle.
            for old in dest.parent.parent.glob("privi-personal-*/movie.mp4"):
                if old!=dest and re.fullmatch(r"privi-personal-[0-9a-f]{32}(?:-d)?",old.parent.name):old.unlink(missing_ok=True)
            shutil.copyfile(root/"movie.mp4",dest.with_suffix(".part"))
            os.chmod(dest.with_suffix(".part"),0o600)
            dest.with_suffix(".part").replace(dest)
        with LOCK:JOBS[rid].update(status="completed",message="")
    except Exception:
        with LOCK:JOBS[rid].update(status="output_ready",message="Output retrieval or validation failed; refresh to retry.")
def status(uid,value):
    if not available():raise Error(503,"Personal GPU test not configured.")
    rid,seconds=identify(uid,value)
    mode=receipt_mode(value)
    with LOCK:
        j=JOBS.setdefault(rid,{"status":"unknown","time":time.time(),"receipt":value})
        if j["receipt"]!=value:raise Error(409,"Receipt does not match the active GPU job.")
        state=j["status"]
        if state=="submitting" or state=="fetching":return {"status":state,"shots_total":seconds//5,"shots_done":None}
        if state=="completed" and result_path(rid,mode).is_file():return {"status":"completed","shots_total":seconds//5,"shots_done":seconds//5,"audio":mode=="dialogue"}
    try:state=remote_status(kernel(uid,rid,mode))
    except Error as exc:
        if exc.status!=404:raise
        with LOCK:JOBS[rid]["status"]="not_found"
        return {"status":"not_found","shots_total":seconds//5,"shots_done":None}
    with LOCK:
        if JOBS[rid]["status"]=="fetching":state="fetching"
        elif state=="output_ready":
            JOBS[rid]["status"]="fetching";state="fetching"
            threading.Thread(target=fetch_output,args=(uid,rid,seconds,mode),daemon=True).start()
        else:JOBS[rid]["status"]=state
    return {"status":state,"shots_total":seconds//5,"shots_done":None,"audio":mode=="dialogue"}
def media(uid,value):
    if not available():raise Error(503,"Personal GPU test not configured.")
    rid,seconds=identify(uid,value)
    path=result_path(rid,receipt_mode(value))
    if not path.is_file():raise Error(409,"Refresh the test status to retrieve the result.")
    # The cached file was validated before atomic publication; avoid repeating ffprobe for each range request.
    if not 0<path.stat().st_size<=LIMIT:raise Error(502,"Invalid cached media size.")
    return path
